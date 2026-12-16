"""Validation and rendering of quotes and contracts as PDF (reportlab) and Word (python-docx)."""

from __future__ import annotations

import io
from dataclasses import dataclass
from xml.sax.saxutils import escape

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from dealdesk.models import (
    BILLING,
    BILLING_UNIT,
    COUNTRIES,
    Contract,
    Party,
    Quote,
    fmt_date,
    fmt_money,
)
from dealdesk.templates import NDA, fill

INK = colors.HexColor("#0b1b3a")
MUTED = colors.HexColor("#5b6280")
RULE = colors.HexColor("#d9dcea")
ACCENT = colors.HexColor("#4f46e5")
HEX_INK, HEX_MUTED, HEX_RULE, HEX_HEAD = "0B1B3A", "5B6280", "D9DCEA", "0B1B3A"


# --------------------------------------------------------------------------- validation
def validate_quote(quote: Quote) -> list[str]:
    """Check mandatory content before a quote is rendered.

    Returns
    -------
    list of str
        Human-readable problems; empty if the quote is complete.
    """
    problems: list[str] = []
    if not quote.seller.address_ok:
        problems.append("Absender: Name und vollständige Adresse fehlen (Einstellungen).")
    if not (quote.seller.email or quote.seller.phone):
        problems.append("Absender: Kontakt (E-Mail oder Telefon) fehlt (Einstellungen).")
    if not quote.buyer.address_ok:
        problems.append("Kunde: Name und vollständige Adresse fehlen.")
    if not quote.subject.strip():
        problems.append("Betreff fehlt.")
    if not [i for i in quote.items if not i.optional]:
        problems.append("Mindestens eine Position (nicht optional) ist erforderlich.")
    return problems


def validate_contract(contract: Contract, needs_items: bool = True) -> list[str]:
    """Check mandatory content before a contract is rendered."""
    problems: list[str] = []
    if not contract.seller.address_ok:
        problems.append("Absender: Name und vollständige Adresse fehlen (Einstellungen).")
    if not contract.buyer.address_ok:
        problems.append("Kunde: Name und vollständige Adresse fehlen.")
    if not contract.title.strip():
        problems.append("Titel fehlt.")
    if needs_items and not contract.items:
        problems.append("Leistungen: Mindestens eine Position ist erforderlich.")
    if not contract.clauses and not contract.extra.strip():
        problems.append("Klauseln: Mindestens eine Klausel oder Zusatzvereinbarung wählen.")
    return problems


# --------------------------------------------------------------------------- shared text helpers
def greeting(buyer: Party) -> str:
    """Return the salutation line of a quote."""
    return f"Guten Tag {buyer.contact_person}," if buyer.contact_person else "Sehr geehrte Damen und Herren,"


def address_lines(p: Party) -> list[str]:
    """Return the postal address of a party as lines."""
    lines = [p.name, p.street, f"{p.postcode} {p.city}".strip()]
    if p.country and p.country != "DE":
        lines.append(COUNTRIES.get(p.country, p.country))
    return [x for x in lines if x.strip()]


def sender_line(p: Party) -> str:
    """Return the one-line sender address above the recipient."""
    return " · ".join(x for x in (p.name, p.street, f"{p.postcode} {p.city}".strip()) if x.strip())


def footer_lines(seller: Party, iban: str = "", bic: str = "", bank: str = "") -> tuple[str, str]:
    """Return the two footer lines (company + ids, bank)."""
    ids = " · ".join(
        x for x in (
            f"USt-IdNr. {seller.vat_id}" if seller.vat_id else "",
            f"Steuernr. {seller.tax_number}" if seller.tax_number else "",
            seller.email, seller.phone,
        ) if x
    )  # fmt: skip
    first = f"{seller.name} · {ids}" if ids else seller.name
    second = " · ".join(x for x in (bank, f"IBAN {iban}" if iban else "", f"BIC {bic}" if bic else "") if x)
    return first, second


def item_rows(items: list, cur: str) -> list[list[str]]:
    """Return table rows ``[pos, text, qty, unit price, VAT, net]`` for the positions."""
    rows = []
    for pos, it in enumerate(items, start=1):
        text = it.description + ("\n(Optional, nicht in der Summe enthalten)" if it.optional else "")
        rows.append([
            str(pos), text, f"{it.quantity:g} {it.unit}", fmt_money(it.unit_price, cur),
            f"{it.vat_rate:g} %", fmt_money(it.net, cur),
        ])  # fmt: skip
    return rows


ITEM_HEAD = ["Pos.", "Beschreibung", "Menge", "Einzelpreis", "USt", "Netto"]


def quote_sum_rows(q: Quote) -> list[list[str]]:
    """Return the summary rows (net, discount, VAT, gross) of a quote."""
    t, cur = q.totals, q.currency
    rows: list[list[str]] = []
    if t.discount:
        rows.append(["Zwischensumme", fmt_money(t.subtotal, cur)])
        rows.append([f"Rabatt {q.discount_pct:g} %", "− " + fmt_money(t.discount, cur)])
    rows.append(["Nettobetrag", fmt_money(t.net, cur)])
    for rate, (basis, tax) in t.vat_groups.items():
        rows.append([f"USt {rate:g} % auf {fmt_money(basis, cur)}", fmt_money(tax, cur)])
    rows.append(["Gesamtbetrag", fmt_money(t.gross, cur)])
    return rows


@dataclass
class Section:
    """One numbered section (§) of a contract."""

    heading: str
    paras: list[str]
    table: tuple[list[str], list[list[str]]] | None = None


def roles(c: Contract) -> tuple[str, str]:
    """Return the names of the two parties (seller, buyer) for the contract type."""
    return ("Partei 1", "Partei 2") if c.type == NDA else ("Auftragnehmer", "Auftraggeber")


def term_text(c: Contract) -> list[str]:
    """Build the paragraphs for term, renewal and termination."""
    start = fmt_date(c.start_date)
    if c.term_months <= 0:
        paras = [f"Der Vertrag beginnt am {start} und läuft auf unbestimmte Zeit. Er kann von jeder "
                 f"Partei mit einer Frist von {c.notice_days} Tagen in Textform gekündigt werden."]  # fmt: skip
    else:
        paras = [f"Der Vertrag beginnt am {start} und hat eine feste Laufzeit von {c.term_months} "
                 f"Monaten (bis einschließlich {fmt_date(c.end_date)})."]  # fmt: skip
        if c.auto_renew and c.renew_months > 0:
            paras.append(
                f"Er verlängert sich jeweils um {c.renew_months} Monate, wenn er nicht mit einer "
                f"Frist von {c.notice_days} Tagen vor Ablauf der jeweiligen Laufzeit in Textform "
                "gekündigt wird."
            )
        else:
            paras.append("Er endet mit Ablauf der Laufzeit, ohne dass es einer Kündigung bedarf.")
    paras.append("Das Recht zur außerordentlichen Kündigung aus wichtigem Grund bleibt unberührt.")
    return paras


def fee_text(c: Contract) -> list[str]:
    """Build the paragraphs of the fee section."""
    t, cur = c.totals, c.currency
    amounts = f"{fmt_money(t.net, cur)} netto (zzgl. USt. {fmt_money(t.tax, cur)}; brutto {fmt_money(t.gross, cur)})"
    if BILLING.get(c.billing, 0) == 0:
        return [f"Für die vereinbarten Leistungen wird eine einmalige Vergütung von {amounts} vereinbart."]
    unit = BILLING_UNIT.get(c.billing, "Zeitraum")
    return [
        f"Die Vergütung beträgt {amounts} je {unit}.",
        f"Die Abrechnung erfolgt {c.billing.lower()}.",
    ]


def contract_sections(c: Contract) -> list[Section]:
    """Return all numbered sections of a contract in reading order."""
    sections: list[Section] = []
    seller_role = roles(c)[0]
    if c.items:
        paras = [f"Der {seller_role} erbringt für den Vertragspartner die nachfolgend aufgeführten Leistungen."]
        if c.type == NDA:
            paras = ["Folgende Leistungen sind Gegenstand dieser Vereinbarung."]
        if c.quote_number:
            paras.append(f"Grundlage ist das Angebot {c.quote_number}.")
        sections.append(Section("Vertragsgegenstand und Leistungen", paras,
                                (ITEM_HEAD, item_rows(c.items, c.currency))))
        sections.append(Section("Vergütung", fee_text(c)))
    sections.append(Section("Laufzeit und Kündigung", term_text(c)))
    for clause in c.clauses:
        text = fill(clause.get("text", ""), c.payment_days, c.jurisdiction)
        sections.append(Section(clause.get("title", ""), [p for p in text.split("\n") if p.strip()]))
    if c.extra.strip():
        sections.append(Section("Besondere Vereinbarungen", [p for p in c.extra.split("\n") if p.strip()]))
    return sections


# --------------------------------------------------------------------------- PDF
def _styles() -> dict[str, ParagraphStyle]:
    sheet = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=sheet["Normal"], fontSize=9.5, leading=13.5)
    return {
        "body": body,
        "small": ParagraphStyle("small", parent=body, fontSize=8, textColor=MUTED),
        "right": ParagraphStyle("right", parent=body, alignment=2),
        "title": ParagraphStyle("title", parent=body, fontName="Helvetica-Bold", fontSize=20, leading=24, textColor=INK),
        "sub": ParagraphStyle("sub", parent=body, fontName="Helvetica-Bold", fontSize=11.5, leading=15, textColor=ACCENT),
        "head": ParagraphStyle("head", parent=body, fontName="Helvetica-Bold", textColor=colors.white),
        "h2": ParagraphStyle("h2", parent=body, fontName="Helvetica-Bold", fontSize=11, leading=15, textColor=INK, spaceBefore=8, spaceAfter=3),
        "center": ParagraphStyle("center", parent=body, alignment=1),
    }  # fmt: skip


def _p(text: str, style: ParagraphStyle) -> Paragraph:
    """Create an escaped paragraph, keeping line breaks."""
    return Paragraph(escape(text).replace("\n", "<br/>"), style)


def _make_footer(first: str, second: str):
    def footer(canvas, doc) -> None:  # noqa: ANN001
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(20 * mm, 14 * mm, first[:150])
        canvas.drawString(20 * mm, 10 * mm, second[:150])
        canvas.drawRightString(190 * mm, 10 * mm, f"Seite {canvas.getPageNumber()}")
        canvas.restoreState()

    return footer


def _build(story: list, title: str, author: str, first: str, second: str) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm,
        bottomMargin=24 * mm, title=title, author=author,
    )  # fmt: skip
    footer = _make_footer(first, second)
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def _item_table(rows: list[list[str]], st: dict[str, ParagraphStyle]) -> Table:
    data = [[_p(h, st["head"]) for h in ITEM_HEAD]]
    for r in rows:
        data.append([_p(r[0], st["body"]), _p(r[1], st["body"]), _p(r[2], st["body"]),
                     _p(r[3], st["right"]), _p(r[4], st["right"]), _p(r[5], st["right"])])  # fmt: skip
    table = Table(data, colWidths=[12 * mm, 64 * mm, 26 * mm, 28 * mm, 14 * mm, 26 * mm], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), INK), ("LINEBELOW", (0, 1), (-1, -1), 0.4, RULE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))  # fmt: skip
    return table


def _sum_table(rows: list[list[str]]) -> Table:
    table = Table(rows, colWidths=[110 * mm, 60 * mm], hAlign="RIGHT")
    table.setStyle(TableStyle([
        ("ALIGN", (1, 0), (1, -1), "RIGHT"), ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, -1), (-1, -1), 11), ("LINEABOVE", (0, -1), (-1, -1), 0.8, INK),
        ("FONTSIZE", (0, 0), (-1, -2), 9),
    ]))  # fmt: skip
    return table


def _sign_table(left: tuple[str, str], right: tuple[str, str], st: dict[str, ParagraphStyle]) -> Table:
    """Two signature fields with a line, a caption and the role."""
    cells = [[_p("\n\n", st["body"]), "", _p("\n\n", st["body"])],
             [_p(f"Ort, Datum\n{left[0]}\n{left[1]}", st["small"]), "", _p(f"Ort, Datum\n{right[0]}\n{right[1]}", st["small"])]]  # fmt: skip
    table = Table(cells, colWidths=[78 * mm, 14 * mm, 78 * mm])
    table.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (0, 0), 0.8, INK), ("LINEBELOW", (2, 0), (2, 0), 0.8, INK),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 1), (-1, 1), 4),
    ]))  # fmt: skip
    return table


def quote_pdf(q: Quote) -> bytes:
    """Draw the human-readable quote PDF."""
    st = _styles()
    s, b = q.seller, q.buyer
    story: list = [
        _p(sender_line(s), st["small"]), Spacer(1, 6 * mm),
        _p("\n".join(address_lines(b)), st["body"]), Spacer(1, 12 * mm),
        _p(f"Angebot {q.number}", st["title"]), Spacer(1, 2 * mm),
        _p(q.subject, st["sub"]), Spacer(1, 4 * mm),
    ]  # fmt: skip
    meta = [["Angebotsdatum", fmt_date(q.issue_date), "Gültig bis", fmt_date(q.valid_until)],
            ["Ansprechperson", s.contact_person or s.name, "Kontakt", s.email or s.phone or "–"]]  # fmt: skip
    mt = Table(meta, colWidths=[30 * mm, 50 * mm, 26 * mm, 50 * mm])
    mt.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 9), ("TEXTCOLOR", (0, 0), (0, -1), MUTED),
        ("TEXTCOLOR", (2, 0), (2, -1), MUTED), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))  # fmt: skip
    story += [mt, Spacer(1, 7 * mm), _p(greeting(b), st["body"]), Spacer(1, 2 * mm)]
    if q.intro.strip():
        story += [_p(q.intro, st["body"]), Spacer(1, 5 * mm)]
    story += [_item_table(item_rows(q.items, q.currency), st), Spacer(1, 5 * mm), _sum_table(quote_sum_rows(q))]
    if q.optional_net:
        story += [Spacer(1, 2 * mm), _p(
            f"Optionale Positionen (nicht in der Summe enthalten): {fmt_money(q.optional_net, q.currency)} netto.",
            st["small"])]  # fmt: skip
    story.append(Spacer(1, 6 * mm))
    for label, text in (("Zahlungsbedingungen", q.payment_terms), ("Lieferung / Leistungszeitraum", q.delivery)):
        if text.strip():
            story += [_p(f"{label}: {text}", st["body"]), Spacer(1, 2 * mm)]
    if q.closing.strip():
        story += [Spacer(1, 2 * mm), _p(q.closing, st["body"])]
    story += [Spacer(1, 5 * mm), _p(f"Mit freundlichen Grüßen\n\n{s.contact_person or s.name}", st["body"]), Spacer(1, 10 * mm)]
    story.append(KeepTogether([
        _p("Angebot angenommen", st["h2"]),
        _sign_table((b.name, "Auftraggeber"), (s.name, "Auftragnehmer"), st),
    ]))  # fmt: skip
    return _build(story, f"Angebot {q.number}", s.name, *footer_lines(s, q.iban, q.bic, q.bank_name))


def contract_pdf(c: Contract) -> bytes:
    """Draw the human-readable contract PDF."""
    st = _styles()
    s, b = c.seller, c.buyer
    r_s, r_b = roles(c)
    story: list = [
        _p(c.title or "Vertrag", st["title"]), Spacer(1, 1 * mm),
        _p(f"Vertragsnummer {c.number}" + (f" · Angebot {c.quote_number}" if c.quote_number else ""), st["small"]),
        Spacer(1, 7 * mm), _p("zwischen", st["small"]), Spacer(1, 1 * mm),
        _p("\n".join(address_lines(s)), st["body"]), _p(f"– nachfolgend „{r_s}“ –", st["small"]),
        Spacer(1, 3 * mm), _p("und", st["small"]), Spacer(1, 1 * mm),
        _p("\n".join(address_lines(b)), st["body"]), _p(f"– nachfolgend „{r_b}“ –", st["small"]),
        Spacer(1, 6 * mm),
    ]  # fmt: skip
    if c.preamble.strip():
        story += [_p("Präambel", st["h2"]), _p(c.preamble, st["body"]), Spacer(1, 2 * mm)]
    for n, sec in enumerate(contract_sections(c), start=1):
        block: list = [_p(f"§ {n} {sec.heading}", st["h2"])]
        block += [Spacer(1, 1 * mm)] + [x for para in sec.paras for x in (_p(para, st["body"]), Spacer(1, 1.5 * mm))]
        if sec.table:
            block += [_item_table(sec.table[1], st), Spacer(1, 2 * mm)]
        story += block
    story += [Spacer(1, 12 * mm), KeepTogether([_sign_table((s.name, r_s), (b.name, r_b), st)])]
    return _build(story, f"{c.title} {c.number}", s.name, *footer_lines(s))


# --------------------------------------------------------------------------- DOCX
def _shade(cell, hex_fill: str) -> None:  # noqa: ANN001
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tc_pr.append(shd)


def _border(cell, bottom: str = HEX_RULE, size: int = 4) -> None:  # noqa: ANN001
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    edge = OxmlElement("w:bottom")
    edge.set(qn("w:val"), "single")
    edge.set(qn("w:sz"), str(size))
    edge.set(qn("w:color"), bottom)
    borders.append(edge)
    tc_pr.append(borders)


def _text(par, text: str, size: float = 10, bold: bool = False, color: str | None = None) -> None:  # noqa: ANN001
    """Append text (``\\n`` becomes a line break) to a paragraph."""
    for i, line in enumerate(text.split("\n")):
        run = par.add_run(line)
        run.font.size = Pt(size)
        run.bold = bold
        if color:
            run.font.color.rgb = RGBColor.from_string(color)
        if i < len(text.split("\n")) - 1:
            run.add_break()


def _para(doc, text: str = "", size: float = 10, bold: bool = False, color: str | None = None,  # noqa: ANN001
          align=None, after: float = 4, before: float = 0):  # noqa: ANN001
    par = doc.add_paragraph()
    par.paragraph_format.space_after = Pt(after)
    par.paragraph_format.space_before = Pt(before)
    if align is not None:
        par.alignment = align
    _text(par, text, size, bold, color)
    return par


def _add_field(par, instr: str) -> None:  # noqa: ANN001
    run = par.add_run()
    run.font.size = Pt(7.5)
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    code = OxmlElement("w:instrText")
    code.set(qn("xml:space"), "preserve")
    code.text = instr
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.append(begin)
    run._r.append(code)
    run._r.append(end)


def _new_doc(title: str, author: str, first: str, second: str) -> Document:
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    sec.left_margin = sec.right_margin = Mm(20)
    sec.top_margin, sec.bottom_margin = Mm(18), Mm(22)
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10)
    doc.core_properties.title, doc.core_properties.author = title, author
    fp = sec.footer.paragraphs[0]
    _text(fp, first, 7.5, color=HEX_MUTED)
    fp2 = sec.footer.add_paragraph()
    _text(fp2, second + ("   ·   Seite " if second else "Seite "), 7.5, color=HEX_MUTED)
    _add_field(fp2, "PAGE")
    return doc


def _docx_table(doc, widths: list[float], header: list[str] | None, rows: list[list[str]],  # noqa: ANN001
                right_cols: tuple[int, ...] = ()) -> None:
    table = doc.add_table(rows=0, cols=len(widths))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    for i, w in enumerate(widths):  # LibreOffice/Word read the grid, not only the cell widths
        table.columns[i].width = Mm(w)

    def add(cells: list[str], head: bool = False, bold: bool = False) -> None:
        row = table.add_row()
        for i, (cell, value) in enumerate(zip(row.cells, cells)):
            cell.width = Mm(widths[i])
            par = cell.paragraphs[0]
            par.paragraph_format.space_after = Pt(2)
            par.paragraph_format.space_before = Pt(2)
            if i in right_cols:
                par.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            _text(par, value, 9.5, bold=head or bold, color="FFFFFF" if head else None)
            if head:
                _shade(cell, HEX_HEAD)
            else:
                _border(cell)

    if header:
        add(header, head=True)
    for r in rows:
        add(r)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def _docx_sum(doc, rows: list[list[str]]) -> None:  # noqa: ANN001
    table = doc.add_table(rows=0, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.RIGHT
    table.autofit = False
    table.columns[0].width, table.columns[1].width = Mm(95), Mm(40)
    for n, (label, value) in enumerate(rows):
        last = n == len(rows) - 1
        cells = table.add_row().cells
        for i, (cell, text) in enumerate(zip(cells, (label, value))):
            cell.width = Mm(95 if i == 0 else 40)
            par = cell.paragraphs[0]
            par.paragraph_format.space_after = Pt(1)
            if i == 1:
                par.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            _text(par, text, 11 if last else 9.5, bold=last)
            if last:
                _border(cell, HEX_INK, 8)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def _docx_sign(doc, left: tuple[str, str], right: tuple[str, str]) -> None:  # noqa: ANN001
    table = doc.add_table(rows=2, cols=3)
    table.autofit = False
    widths = (78, 14, 78)
    for i, w in enumerate(widths):
        table.columns[i].width = Mm(w)
    for row in table.rows:
        for i, cell in enumerate(row.cells):
            cell.width = Mm(widths[i])
    for i, (name, role) in ((0, left), (2, right)):
        top, cap = table.rows[0].cells[i], table.rows[1].cells[i]
        top.paragraphs[0].paragraph_format.space_before = Pt(26)
        _border(top, HEX_INK, 6)
        _text(cap.paragraphs[0], f"Ort, Datum\n{name}\n{role}", 8, color=HEX_MUTED)
    doc.add_paragraph()


def _to_bytes(doc: Document) -> bytes:
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def quote_docx(q: Quote) -> bytes:
    """Create an editable Word version of the quote."""
    s, b = q.seller, q.buyer
    doc = _new_doc(f"Angebot {q.number}", s.name, *footer_lines(s, q.iban, q.bic, q.bank_name))
    _para(doc, sender_line(s), 8, color=HEX_MUTED, after=10)
    _para(doc, "\n".join(address_lines(b)), after=26)
    _para(doc, f"Angebot {q.number}", 22, bold=True, color=HEX_INK, after=2)
    _para(doc, q.subject, 12, bold=True, color="4F46E5", after=8)
    _docx_table(doc, [32, 48, 26, 54], None, [
        ["Angebotsdatum", fmt_date(q.issue_date), "Gültig bis", fmt_date(q.valid_until)],
        ["Ansprechperson", s.contact_person or s.name, "Kontakt", s.email or s.phone or "–"],
    ])  # fmt: skip
    _para(doc, greeting(b), after=4, before=6)
    if q.intro.strip():
        _para(doc, q.intro, after=8)
    _docx_table(doc, [12, 62, 26, 28, 14, 28], ITEM_HEAD, item_rows(q.items, q.currency), right_cols=(3, 4, 5))
    _docx_sum(doc, quote_sum_rows(q))
    if q.optional_net:
        _para(doc, f"Optionale Positionen (nicht in der Summe enthalten): {fmt_money(q.optional_net, q.currency)} netto.",
              8.5, color=HEX_MUTED, after=8)  # fmt: skip
    for label, text in (("Zahlungsbedingungen", q.payment_terms), ("Lieferung / Leistungszeitraum", q.delivery)):
        if text.strip():
            _para(doc, f"{label}: {text}", after=3)
    if q.closing.strip():
        _para(doc, q.closing, before=6)
    _para(doc, f"Mit freundlichen Grüßen\n\n{s.contact_person or s.name}", before=8, after=18)
    _para(doc, "Angebot angenommen", 11, bold=True, color=HEX_INK, after=0)
    _docx_sign(doc, (b.name, "Auftraggeber"), (s.name, "Auftragnehmer"))
    return _to_bytes(doc)


def contract_docx(c: Contract) -> bytes:
    """Create an editable Word version of the contract."""
    s, b = c.seller, c.buyer
    r_s, r_b = roles(c)
    doc = _new_doc(f"{c.title} {c.number}", s.name, *footer_lines(s))
    _para(doc, c.title or "Vertrag", 22, bold=True, color=HEX_INK, after=2)
    _para(doc, f"Vertragsnummer {c.number}" + (f" · Angebot {c.quote_number}" if c.quote_number else ""),
          8.5, color=HEX_MUTED, after=14)  # fmt: skip
    _para(doc, "zwischen", 8.5, color=HEX_MUTED, after=1)
    _para(doc, "\n".join(address_lines(s)), after=1)
    _para(doc, f"– nachfolgend „{r_s}“ –", 8.5, color=HEX_MUTED, after=8)
    _para(doc, "und", 8.5, color=HEX_MUTED, after=1)
    _para(doc, "\n".join(address_lines(b)), after=1)
    _para(doc, f"– nachfolgend „{r_b}“ –", 8.5, color=HEX_MUTED, after=10)
    if c.preamble.strip():
        _para(doc, "Präambel", 11, bold=True, color=HEX_INK, after=2, before=4)
        _para(doc, c.preamble, after=6)
    for n, sec in enumerate(contract_sections(c), start=1):
        _para(doc, f"§ {n} {sec.heading}", 11, bold=True, color=HEX_INK, after=2, before=8)
        for para in sec.paras:
            _para(doc, para, after=3)
        if sec.table:
            _docx_table(doc, [12, 62, 26, 28, 14, 28], sec.table[0], sec.table[1], right_cols=(3, 4, 5))
    _para(doc, "", after=16)
    _docx_sign(doc, (s.name, r_s), (b.name, r_b))
    return _to_bytes(doc)
