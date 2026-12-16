"""Rendering of ZUGFeRD / XRechnung documents (CII XML and PDF)."""

from __future__ import annotations

import io
from dataclasses import dataclass
from decimal import Decimal
from xml.sax.saxutils import escape

from drafthorse.models.accounting import ApplicableTradeTax
from drafthorse.models.document import Document
from drafthorse.models.note import IncludedNote
from drafthorse.models.party import TaxRegistration
from drafthorse.models.payment import PaymentMeans, PaymentTerms
from drafthorse.models.tradelines import LineItem as XmlLineItem
from drafthorse.pdf import attach_xml
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from invoicer.models import (
    COUNTRIES,
    UNITS,
    Invoice,
    fmt_date,
    fmt_money,
    quantize,
    to_decimal,
)

GUIDELINES = {
    "zugferd": "urn:cen.eu:en16931:2017",
    "xrechnung": ("urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0"),
}
INK = colors.HexColor("#0b1020")
MUTED = colors.HexColor("#5b6280")
RULE = colors.HexColor("#d9dcea")


@dataclass(frozen=True)
class Rendered:
    """Result of rendering an invoice.

    Attributes
    ----------
    pdf : bytes
        Visual PDF; contains the XML as attachment for ZUGFeRD.
    xml : bytes
        Cross Industry Invoice XML.
    """

    pdf: bytes
    xml: bytes


def validate(invoice: Invoice) -> list[str]:
    """Check mandatory business terms before rendering.

    Parameters
    ----------
    invoice : Invoice
        Invoice to check.

    Returns
    -------
    list of str
        Human-readable problems; empty if the invoice is complete.
    """
    problems: list[str] = []
    seller, buyer = invoice.seller, invoice.buyer
    if not (seller.name and seller.street and seller.postcode and seller.city):
        problems.append("Absender: Name und vollständige Adresse fehlen (Einstellungen).")
    if not (seller.vat_id or seller.tax_number):
        problems.append("Absender: USt-IdNr. oder Steuernummer fehlt (Einstellungen).")
    if not invoice.iban:
        problems.append("Bankverbindung: IBAN fehlt (Einstellungen).")
    if not (buyer.name and buyer.street and buyer.postcode and buyer.city):
        problems.append("Kunde: Name und vollständige Adresse fehlen.")
    if not invoice.items:
        problems.append("Mindestens eine Leistungsposition ist erforderlich.")
    if invoice.format == "xrechnung":
        if not buyer.buyer_reference:
            problems.append("XRechnung: Leitweg-ID / Käuferreferenz fehlt.")
        if not (seller.contact_person and seller.phone and seller.email):
            problems.append("XRechnung: Ansprechperson, Telefon und E-Mail fehlen.")
    return problems


def _fill_party(target: object, party: object, with_contact: bool) -> None:
    """Copy address, tax ids and contact data into a drafthorse party."""
    target.name = party.name
    addr = target.address
    addr.country_id = party.country
    addr.postcode = party.postcode
    addr.city_name = party.city
    addr.line_one = party.street
    if with_contact:
        target.contact.person_name = party.contact_person or party.name
        if party.phone:
            target.contact.telephone.number = party.phone
        if party.email:
            target.contact.email.address = party.email
    if party.email:
        try:
            target.electronic_address.uri_ID = ("EM", party.email)
        except AttributeError:
            pass


def build_xml(invoice: Invoice) -> bytes:
    """Create CII XML (EN 16931) for an invoice.

    Parameters
    ----------
    invoice : Invoice
        Invoice to convert. The ``format`` decides the guideline id.

    Returns
    -------
    bytes
        Serialised XML document.
    """
    totals = invoice.totals
    cur = invoice.currency
    doc = Document()
    doc.context.guideline_parameter.id = GUIDELINES[invoice.format]
    doc.header.id = invoice.number
    doc.header.type_code = "380"
    doc.header.issue_date_time = invoice.issue_date
    if invoice.notes:
        doc.header.notes.add(IncludedNote(content=invoice.notes))
    agreement = doc.trade.agreement
    _fill_party(agreement.seller, invoice.seller, with_contact=True)
    if invoice.seller.vat_id:
        agreement.seller.tax_registrations.add(TaxRegistration(id=("VA", invoice.seller.vat_id)))
    if invoice.seller.tax_number:
        agreement.seller.tax_registrations.add(
            TaxRegistration(id=("FC", invoice.seller.tax_number))
        )
    _fill_party(agreement.buyer, invoice.buyer, with_contact=False)
    if invoice.buyer.vat_id:
        agreement.buyer.tax_registrations.add(TaxRegistration(id=("VA", invoice.buyer.vat_id)))
    agreement.buyer_reference = invoice.buyer.buyer_reference or invoice.number
    if invoice.order_reference:
        agreement.buyer_order.issuer_assigned_id = invoice.order_reference
    doc.trade.delivery.event.occurrence = invoice.service_date

    for pos, item in enumerate(invoice.items, start=1):
        line = XmlLineItem()
        line.document.line_id = str(pos)
        line.product.name = item.description
        price = to_decimal(item.unit_price)
        qty = to_decimal(item.quantity)
        line.agreement.gross.amount = price
        line.agreement.gross.basis_quantity = (Decimal("1"), item.unit)
        line.agreement.net.amount = price
        line.agreement.net.basis_quantity = (Decimal("1"), item.unit)
        line.delivery.billed_quantity = (qty, item.unit)
        line.settlement.trade_tax.type_code = "VAT"
        line.settlement.trade_tax.category_code = "S" if item.vat_rate else "E"
        line.settlement.trade_tax.rate_applicable_percent = to_decimal(item.vat_rate)
        line.settlement.monetary_summation.total_amount = item.net
        doc.trade.items.add(line)

    settle = doc.trade.settlement
    settle.currency_code = cur
    means = PaymentMeans()
    if invoice.iban:
        means.type_code = "58"
        means.payee_account.iban = invoice.iban.replace(" ", "")
        if invoice.bic:
            means.payee_institution.bic = invoice.bic
    else:
        means.type_code = "ZZZ"
    settle.payment_means.add(means)
    for rate, (basis, tax) in totals.vat_groups.items():
        entry = ApplicableTradeTax()
        entry.calculated_amount = tax
        entry.basis_amount = basis
        entry.type_code = "VAT"
        entry.category_code = "S" if rate else "E"
        entry.rate_applicable_percent = rate
        if not rate:
            entry.exemption_reason = invoice.exemption_note or "Steuerfrei"
        settle.trade_tax.add(entry)
    terms = PaymentTerms()
    terms.description = f"Zahlbar bis {fmt_date(invoice.due_date)} ohne Abzug."
    terms.due = invoice.due_date
    settle.terms.add(terms)
    summ = settle.monetary_summation
    summ.line_total = totals.net
    summ.charge_total = Decimal("0.00")
    summ.allowance_total = Decimal("0.00")
    summ.tax_basis_total = totals.net
    summ.tax_total = (totals.tax, cur)
    summ.grand_total = (totals.gross, cur)
    summ.due_amount = totals.gross
    return doc.serialize(schema="FACTUR-X_EN16931")


def _p(text: str, style: ParagraphStyle) -> Paragraph:
    """Create an escaped paragraph, keeping line breaks."""
    return Paragraph(escape(text).replace("\n", "<br/>"), style)


def build_pdf(invoice: Invoice) -> bytes:
    """Draw the human-readable invoice PDF.

    Parameters
    ----------
    invoice : Invoice
        Invoice to draw.

    Returns
    -------
    bytes
        PDF document.
    """
    sheet = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=sheet["Normal"], fontSize=9.5, leading=13)
    small = ParagraphStyle("small", parent=body, fontSize=8, textColor=MUTED)
    right = ParagraphStyle("right", parent=body, alignment=2)
    title = ParagraphStyle("title", parent=body, fontName="Helvetica-Bold", fontSize=20, leading=24)
    head = ParagraphStyle("head", parent=body, fontName="Helvetica-Bold", textColor=colors.white)
    seller, buyer, totals = invoice.seller, invoice.buyer, invoice.totals
    cur = invoice.currency

    def footer(canvas: object, _doc: object) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        ids = " · ".join(
            x for x in (
                f"USt-IdNr. {seller.vat_id}" if seller.vat_id else "",
                f"Steuernr. {seller.tax_number}" if seller.tax_number else "",
            ) if x
        )  # fmt: skip
        bank = " · ".join(
            x for x in (invoice.bank_name, f"IBAN {invoice.iban}",
                        f"BIC {invoice.bic}" if invoice.bic else "") if x
        )  # fmt: skip
        canvas.drawString(20 * mm, 14 * mm, f"{seller.name} · {ids}")
        canvas.drawString(20 * mm, 10 * mm, bank)
        canvas.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
        topMargin=18 * mm, bottomMargin=24 * mm,
        title=f"Rechnung {invoice.number}", author=seller.name,
    )  # fmt: skip
    country = COUNTRIES.get(buyer.country, buyer.country)
    story: list = [
        _p(f"{seller.name} · {seller.street} · {seller.postcode} {seller.city}", small),
        Spacer(1, 6 * mm),
        _p(f"{buyer.name}\n{buyer.street}\n{buyer.postcode} {buyer.city}\n{country}", body),
        Spacer(1, 12 * mm),
        _p(f"Rechnung {invoice.number}", title),
        Spacer(1, 4 * mm),
    ]
    meta = [
        ["Rechnungsdatum", fmt_date(invoice.issue_date),
         "Leistungsdatum", fmt_date(invoice.service_date)],
        ["Fällig am", fmt_date(invoice.due_date),
         "Bestellnummer", invoice.order_reference or "–"],
    ]  # fmt: skip
    meta_table = Table(meta, colWidths=[32 * mm, 38 * mm, 32 * mm, 38 * mm])
    meta_table.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("TEXTCOLOR", (0, 0), (0, -1), MUTED),
        ("TEXTCOLOR", (2, 0), (2, -1), MUTED),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))  # fmt: skip
    story += [meta_table, Spacer(1, 8 * mm)]

    rows = [[_p(h, head) for h in ("N", "Beschreibung", "Menge", "Einzelpreis", "USt", "Netto")]]
    unit_names = {code: name for name, code in UNITS.items()}
    for pos, item in enumerate(invoice.items, start=1):
        rows.append([
            _p(str(pos), body),
            _p(item.description, body),
            _p(f"{item.quantity:g} {unit_names.get(item.unit, item.unit)}", body),
            _p(fmt_money(item.unit_price, cur), right),
            _p(f"{item.vat_rate:g} %", right),
            _p(fmt_money(item.net, cur), right),
        ])  # fmt: skip
    table = Table(
        rows, colWidths=[10 * mm, 66 * mm, 26 * mm, 28 * mm, 14 * mm, 26 * mm],
        repeatRows=1,
    )  # fmt: skip
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), INK),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, RULE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))  # fmt: skip
    story += [table, Spacer(1, 5 * mm)]

    sums = [["Nettobetrag", fmt_money(totals.net, cur)]]
    for rate, (basis, tax) in totals.vat_groups.items():
        sums.append([f"USt {rate:g} % auf {fmt_money(basis, cur)}", fmt_money(tax, cur)])
    sums.append(["Gesamtbetrag", fmt_money(totals.gross, cur)])
    sum_table = Table(sums, colWidths=[110 * mm, 60 * mm], hAlign="RIGHT")
    sum_table.setStyle(TableStyle([
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, -1), (-1, -1), 11),
        ("LINEABOVE", (0, -1), (-1, -1), 0.8, INK),
        ("FONTSIZE", (0, 0), (-1, -2), 9),
    ]))  # fmt: skip
    story += [sum_table, Spacer(1, 8 * mm)]
    story.append(_p(f"Bitte überweisen Sie den Betrag bis {fmt_date(invoice.due_date)} "
                    f"unter Angabe der Rechnungsnummer {invoice.number}.", body))  # fmt: skip
    if any(not i.vat_rate for i in invoice.items) and invoice.exemption_note:
        story += [Spacer(1, 3 * mm), _p(invoice.exemption_note, body)]
    if invoice.notes:
        story += [Spacer(1, 3 * mm), _p(invoice.notes, body)]
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def render(invoice: Invoice) -> Rendered:
    """Render PDF and XML for an invoice.

    Parameters
    ----------
    invoice : Invoice
        Invoice to render. ZUGFeRD embeds the XML into the PDF; XRechnung
        keeps the PDF as a plain visual copy next to the XML.

    Returns
    -------
    Rendered
        PDF and XML bytes.
    """
    xml = build_xml(invoice)
    pdf = build_pdf(invoice)
    if invoice.format == "zugferd":
        pdf = attach_xml(pdf, xml, level="EN 16931")
    return Rendered(pdf=pdf, xml=xml)


__all__ = ["Rendered", "build_pdf", "build_xml", "quantize", "render", "validate"]
