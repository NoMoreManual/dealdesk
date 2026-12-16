"""Page implementations: dashboard, browse, create, customers, settings."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pandas as pd
import streamlit as st

from invoicer import ui
from invoicer.analytics import (
    OVERDUE,
    build_dashboard_bundle,
    customer_overview,
    demo_frame,
    with_effective_status,
)
from invoicer.einvoice import render, validate
from invoicer.models import (
    COUNTRIES,
    FORMATS,
    STATUSES,
    UNITS,
    VAT_OPTIONS,
    BusinessProfile,
    Invoice,
    LineItem,
    Party,
    compute_totals,
    fmt_money,
    now_iso,
)
from invoicer.storage import Storage

ITEM_COLUMNS = ["Beschreibung", "Menge", "Einheit", "Einzelpreis (netto)", "USt"]
TERM_DAYS = [0, 7, 14, 21, 30, 45, 60]
BUYER_KEYS = {
    "name": "b_name", "street": "b_street", "postcode": "b_postcode",
    "city": "b_city", "country": "b_country", "email": "b_email",
    "vat_id": "b_vat", "buyer_reference": "b_ref",
}  # fmt: skip
UNIT_BY_CODE = {code: label for label, code in UNITS.items()}
VAT_BY_RATE = {float(rate): label for label, rate in VAT_OPTIONS.items()}
DOT = {"Entwurf": "⚪", "Versendet": "🟣", "Bezahlt": "🟢", "Storniert": "⚫", OVERDUE: "🔴"}

# (label shown to the user, text that identifies the matching message of einvoice.validate)
CHECKS_ALL = [
    ("Absender: Name und Adresse", "Absender: Name"),
    ("USt-IdNr. oder Steuernummer", "USt-IdNr. oder Steuernummer"),
    ("IBAN hinterlegt", "IBAN fehlt"),
    ("Kunde: Name und Adresse", "Kunde: Name"),
    ("Mindestens eine Leistung", "Leistungsposition"),
]  # fmt: skip
CHECKS_XR = [
    ("XRechnung: Leitweg-ID", "Leitweg-ID"),
    ("XRechnung: Ansprechperson, Telefon, E-Mail", "Ansprechperson"),
]  # fmt: skip


def navigate(page: str, flash: str = "") -> None:
    """Switch the sidebar page on the next run.

    Parameters
    ----------
    page : str
        Page label.
    flash : str, optional
        Toast message shown after the switch.
    """
    st.session_state["nav_request"] = page
    if flash:
        st.session_state["flash"] = flash
    st.rerun()


def _counts(frame: pd.DataFrame) -> dict[str, int]:
    """Number of invoices per effective status."""
    if frame.empty:
        return {}
    return with_effective_status(frame, date.today())["state"].value_counts().to_dict()


# --------------------------------------------------------------------------- dashboard
def dashboard(storage: Storage, _profile: BusinessProfile) -> None:
    """Render the dashboard page.

    Parameters
    ----------
    storage : Storage
        Data backend.
    _profile : BusinessProfile
        Unused; kept for a uniform page signature.
    """
    frame = storage.load_index()
    counts = _counts(frame)
    ui.hero(
        "Dashboard",
        "Umsatz, offene Posten, Trends und dein NoMoreManual-Effekt auf einen Blick.",
        "dashboard",
        chips=[
            (str(len(frame)), "Rechnungen"),
            (str(counts.get("Versendet", 0) + counts.get(OVERDUE, 0)), "offen"),
            (str(counts.get(OVERDUE, 0)), "überfällig"),
        ],
    )
    left, right = st.columns([5, 1.7], vertical_alignment="center")
    left.caption("Zeitraum und Ansichten lassen sich direkt im Dashboard umschalten.")
    demo = right.toggle("Demo-Daten anzeigen", value=False, help="Wird nicht gespeichert.")
    ui.render_dashboard(build_dashboard_bundle(demo_frame() if demo else frame))


# --------------------------------------------------------------------------- browse
def browse(storage: Storage, _profile: BusinessProfile) -> None:
    """Render the searchable invoice list with preview and actions.

    Parameters
    ----------
    storage : Storage
        Data backend.
    _profile : BusinessProfile
        Unused; kept for a uniform page signature.
    """
    frame = storage.load_index()
    counts = _counts(frame)
    ui.hero(
        "Rechnungen",
        "Suchen, filtern, ansehen, herunterladen und den Status ändern.",
        "list",
        chips=[(str(len(frame)), "gesamt"), (str(counts.get("Bezahlt", 0)), "bezahlt"), (str(counts.get(OVERDUE, 0)), "überfällig")],
    )
    if frame.empty:
        ui.empty_state("Noch keine Rechnungen", "Erstelle die erste unter „Rechnung erstellen“ – NoMoreManual erledigt den Rest.")
        return
    frame = with_effective_status(frame, date.today())
    with st.container(key="card_filters"):
        c1, c2, c3 = st.columns([2, 3.2, 2], vertical_alignment="bottom")
        query = c1.text_input("Suche", placeholder="Nummer oder Kunde")
        states = c2.pills("Status", [*STATUSES, OVERDUE], selection_mode="multi", default=[]) or []
        issued = pd.to_datetime(frame["issue_date"]).dt.date
        span = c3.date_input("Zeitraum", value=(issued.min(), max(issued.max(), date.today())))
    mask = pd.Series(True, index=frame.index)
    if query:
        hay = frame["number"].astype(str) + " " + frame["buyer"].astype(str)
        mask &= hay.str.contains(query, case=False, regex=False)
    if states:
        mask &= frame["state"].isin(states)
    if isinstance(span, tuple) and len(span) == 2:
        mask &= (issued >= span[0]) & (issued <= span[1])
    view = frame[mask].sort_values("issue_date", ascending=False).reset_index(drop=True)

    open_gross = float(view.loc[view["state"].isin(["Versendet", OVERDUE]), "gross"].sum())
    ui.strip([
        ("Treffer", f"{len(view)} von {len(frame)}"),
        ("Netto", fmt_money(float(view["net"].sum()))),
        ("Brutto", fmt_money(float(view["gross"].sum()))),
        ("Davon offen", fmt_money(open_gross)),
    ])  # fmt: skip

    shown = view[["number", "issue_date", "buyer", "net", "gross", "state", "due_date"]].copy()
    shown["state"] = [f"{DOT.get(s, '•')} {s}" for s in shown["state"]]
    event = st.dataframe(
        shown, hide_index=True, width="stretch", on_select="rerun",
        selection_mode="single-row", key="browse_table",
        column_config={
            "number": "Nummer", "issue_date": "Datum", "buyer": "Kunde",
            "net": st.column_config.NumberColumn("Netto", format="%.2f €"),
            "gross": st.column_config.NumberColumn("Brutto", format="%.2f €"),
            "state": "Status", "due_date": "Fällig am",
        },
    )  # fmt: skip
    st.download_button(
        "CSV der Auswahl exportieren", view.drop(columns=["state"]).to_csv(index=False).encode(),
        "rechnungen.csv", "text/csv", icon=":material/download:",
    )  # fmt: skip

    rows = event.selection.rows
    number = view.loc[rows[0], "number"] if rows else st.session_state.get("browse_focus")
    if not number:
        st.caption("Zeile anklicken, um die Vorschau zu öffnen.")
        return
    invoice = storage.load_invoice(str(number))
    if invoice is None:
        return
    state = frame.loc[frame["number"] == number, "state"]
    left, right = st.columns([3, 1.35], gap="large")
    with left, st.container(key="paper"):
        ui.render_preview(invoice)
    with right:
        _actions(storage, invoice, str(state.iloc[0]) if len(state) else invoice.status)


def _actions(storage: Storage, invoice: Invoice, state: str) -> None:
    """Render the summary, status, download, edit and delete controls of an invoice."""
    with st.container(key="card_detail"):
        st.html(ui.invoice_header_html(invoice, state))
        status = st.selectbox(
            "Status ändern", STATUSES, index=STATUSES.index(invoice.status), key=f"st_{invoice.number}"
        )
        if status != invoice.status and st.button("Status speichern", type="primary", width="stretch"):
            storage.set_status(invoice.number, status)
            navigate("Browse", f"Status von {invoice.number}: {status}")
        pdf, xml = storage.load_files(invoice.number)
        d1, d2 = st.columns(2)
        if pdf:
            d1.download_button("PDF", pdf, f"{invoice.number}.pdf", "application/pdf", width="stretch", icon=":material/picture_as_pdf:")
        if xml:
            d2.download_button("XML", xml, f"{invoice.number}.xml", "application/xml", width="stretch", icon=":material/code:")
        e1, e2 = st.columns(2)
        if e1.button("Bearbeiten", width="stretch", icon=":material/edit:"):
            st.session_state["edit_number"] = invoice.number
            navigate("Rechnung erstellen")
        with e2.popover("Löschen", icon=":material/delete:", width="stretch"):
            st.warning("Die Rechnung wird endgültig entfernt.")
            if st.button("Ja, löschen", key=f"del_{invoice.number}", type="primary"):
                storage.delete_invoice(invoice.number)
                st.session_state.pop("browse_focus", None)
                navigate("Browse", f"{invoice.number} gelöscht")


# --------------------------------------------------------------------------- create
def _blank_items() -> pd.DataFrame:
    """Return a one-row item table for new invoices."""
    return pd.DataFrame(
        [{"Beschreibung": "", "Menge": 1.0, "Einheit": "Stunde",
          "Einzelpreis (netto)": 0.0, "USt": "19 %"}],
        columns=ITEM_COLUMNS,
    )  # fmt: skip


def _init_form(existing: Invoice | None, profile: BusinessProfile) -> None:
    """Fill the form widgets once per edited invoice."""
    tag = existing.number if existing else "new"
    if st.session_state.get("form_tag") == tag:
        return
    ss = st.session_state
    ss["form_tag"] = tag
    ss["form_nonce"] = ss.get("form_nonce", 0) + 1
    today = date.today()
    inv = existing
    ss["f_issue"] = inv.issue_date if inv else today
    ss["f_service"] = inv.service_date if inv else today
    days = (inv.due_date - inv.issue_date).days if inv else profile.payment_days
    ss["f_days"] = days if days in TERM_DAYS else profile.payment_days
    ss["f_format"] = inv.format if inv else "zugferd"
    ss["f_order"] = inv.order_reference if inv else ""
    ss["f_notes"] = inv.notes if inv else ""
    ss["f_customer"] = "➕ Neuer Kunde"
    ss["f_save_customer"] = False
    buyer = inv.buyer if inv else Party()
    for attr, key in BUYER_KEYS.items():
        ss[key] = getattr(buyer, attr)
    if inv:
        ss["items_df"] = pd.DataFrame(
            [{"Beschreibung": i.description, "Menge": i.quantity,
              "Einheit": UNIT_BY_CODE.get(i.unit, "Stück"),
              "Einzelpreis (netto)": i.unit_price,
              "USt": VAT_BY_RATE.get(i.vat_rate, "19 %")} for i in inv.items],
            columns=ITEM_COLUMNS,
        )  # fmt: skip
    else:
        ss["items_df"] = _blank_items()


def _apply_customer(customers: dict[str, dict[str, Any]]) -> None:
    """Copy the chosen saved customer into the buyer fields."""
    data = customers.get(st.session_state["f_customer"])
    if data is None:
        return
    for attr, key in BUYER_KEYS.items():
        st.session_state[key] = data.get(attr, "")


def _items_from(frame: pd.DataFrame) -> list[LineItem]:
    """Convert the editor table into line items, skipping empty rows."""
    items = []
    for row in frame.itertuples(index=False):
        text = str(row[0] or "").strip()
        if not text or pd.isna(row[1]) or pd.isna(row[3]):
            continue
        items.append(LineItem(
            description=text, quantity=float(row[1]), unit=UNITS.get(row[2], "C62"),
            unit_price=float(row[3]), vat_rate=float(VAT_OPTIONS.get(row[4], 19)),
        ))  # fmt: skip
    return items


def _readiness(problems: list[str], fmt: str) -> tuple[int, list[tuple[str, bool]]]:
    """Turn the messages of :func:`validate` into a percentage and a checklist."""
    checks = CHECKS_ALL + (CHECKS_XR if fmt == "xrechnung" else [])
    rows = [(label, not any(key in p for p in problems)) for label, key in checks]
    known = [key for _, key in checks]
    rows += [(p.rstrip("."), False) for p in problems if not any(k in p for k in known)]
    ok = sum(1 for _, good in rows if good)
    return round(ok / len(rows) * 100), rows


def create(storage: Storage, profile: BusinessProfile) -> None:
    """Render the create / edit invoice form.

    Parameters
    ----------
    storage : Storage
        Data backend.
    profile : BusinessProfile
        Own business data and defaults.
    """
    edit_no = st.session_state.get("edit_number")
    existing = storage.load_invoice(edit_no) if edit_no else None
    ui.hero(
        f"Rechnung {existing.number} bearbeiten" if existing else "Rechnung erstellen",
        "Alle Angaben landen strukturiert im CSV-Index – und sind sofort im Dashboard ausgewertet.",
        "edit",
        chips=[("ZUGFeRD", "PDF + XML"), ("XRechnung", "XML"), ("live", "Prüfung")],
    )
    _init_form(existing, profile)
    ss = st.session_state
    customers = {c["name"]: c for c in storage.load_customers()}
    left, right = st.columns([2.25, 1], gap="large")

    with left:
        with st.container(key="card_customer"):
            st.html('<div class="card-title">Kunde</div>')
            st.selectbox(
                "Gespeicherter Kunde", ["➕ Neuer Kunde", *customers], key="f_customer",
                on_change=_apply_customer, args=(customers,),
            )  # fmt: skip
            a, b = st.columns(2)
            a.text_input("Firma / Name", key="b_name")
            b.text_input("E-Mail", key="b_email")
            a.text_input("Straße und Hausnummer", key="b_street")
            c1, c2 = b.columns([1, 2])
            c1.text_input("PLZ", key="b_postcode")
            c2.text_input("Ort", key="b_city")
            a.selectbox("Land", list(COUNTRIES), format_func=lambda k: COUNTRIES[k], key="b_country")
            b.text_input("USt-IdNr. (optional)", key="b_vat")
            a.text_input("Leitweg-ID / Käuferreferenz", key="b_ref", help="Pflicht bei XRechnung.")
            b.checkbox("Kunde für später speichern", key="f_save_customer")
        with st.container(key="card_data"):
            st.html('<div class="card-title">Rechnungsdaten</div>')
            d1, d2, d3, d4 = st.columns(4)
            issue = d1.date_input("Rechnungsdatum", key="f_issue")
            d2.date_input("Leistungsdatum", key="f_service")
            d3.selectbox("Zahlungsziel (Tage)", TERM_DAYS, key="f_days")
            d4.selectbox("Format", list(FORMATS), format_func=FORMATS.get, key="f_format")
            st.text_input("Bestellnummer (optional)", key="f_order")
        with st.container(key="card_items"):
            st.html('<div class="card-title">Leistungen</div>')
            edited = st.data_editor(
                ss["items_df"], key=f"items_{ss['form_nonce']}", num_rows="dynamic",
                hide_index=True, width="stretch",
                column_config={
                    "Beschreibung": st.column_config.TextColumn(required=True, width="medium"),
                    "Menge": st.column_config.NumberColumn(step=0.25, format="%.2f", required=True),
                    "Einheit": st.column_config.SelectboxColumn(options=list(UNITS), required=True),
                    "Einzelpreis (netto)": st.column_config.NumberColumn(format="%.2f €", required=True),
                    "USt": st.column_config.SelectboxColumn(options=list(VAT_OPTIONS), required=True),
                },
            )  # fmt: skip
            st.text_area("Hinweise auf der Rechnung (optional)", key="f_notes", height=80)

    items = _items_from(edited)
    totals = compute_totals(items)
    buyer = Party(**{attr: ss[key] for attr, key in BUYER_KEYS.items()})
    number = existing.number if existing else storage.next_number(profile.invoice_prefix, issue.year)
    invoice = Invoice(
        number=number, issue_date=issue, service_date=ss["f_service"],
        due_date=issue + timedelta(days=ss["f_days"]), seller=profile.seller,
        buyer=buyer, items=items, iban=profile.iban, bic=profile.bic,
        bank_name=profile.bank_name, exemption_note=profile.exemption_note,
        notes=ss["f_notes"], order_reference=ss["f_order"], format=ss["f_format"],
        status=existing.status if existing else "Entwurf",
        created_at=existing.created_at if existing else now_iso(),
    )  # fmt: skip
    problems = validate(invoice)
    percent, rows = _readiness(problems, invoice.format)

    with right, st.container(key="side"):
        with st.container(key="card_ready"):
            title = "Alles bereit zum Speichern" if not problems else "Fast geschafft"
            text = f"Nächste Nummer: {number}" if not existing else "Änderungen werden neu gerendert"
            st.html(ui.ring_html(percent, title, text) + ui.checks_html(rows))
        with st.container(key="card_totals"):
            st.html('<div class="card-title">Summe</div>' + ui.totals_html(fmt_money(totals.net), fmt_money(totals.tax), fmt_money(totals.gross)))
            saved = st.button("Rechnung speichern", type="primary", width="stretch", icon=":material/bolt:")
            st.toggle("Live-Vorschau anzeigen", key="f_live")

    if ss.get("f_live"):
        with st.container(key="paper"):
            ui.render_preview(invoice)
    if not saved:
        return
    if problems:
        for text in problems:
            st.error(text)
        return
    out = render(invoice)
    storage.save_invoice(invoice, out.pdf, out.xml)
    if ss["f_save_customer"] and buyer.name:
        saved_customers = {**customers, buyer.name: {**buyer.__dict__}}
        storage.save_customers(list(saved_customers.values()))
    for key in ("edit_number", "form_tag", "f_live"):
        ss.pop(key, None)
    ss["browse_focus"] = number
    navigate("Browse", f"Rechnung {number} gespeichert – automatisch erstellt mit NoMoreManual")


# --------------------------------------------------------------------------- customers
def customers_page(storage: Storage, _profile: BusinessProfile) -> None:
    """Render the customer cards and the editable customer table.

    Parameters
    ----------
    storage : Storage
        Data backend.
    _profile : BusinessProfile
        Unused; kept for a uniform page signature.
    """
    cols = list(BUYER_KEYS)
    saved = storage.load_customers()
    frame = pd.DataFrame(saved, columns=cols)
    overview = customer_overview(storage.load_index())
    known = set(overview["buyer"])
    extra = pd.DataFrame(
        [{"buyer": c["name"], "revenue": 0.0, "invoices": 0, "open": 0.0, "last": ""} for c in saved if c["name"] not in known],
        columns=overview.columns,
    )
    cards = pd.concat([overview, extra], ignore_index=True) if len(extra) else overview
    total = float(overview["revenue"].sum()) if len(overview) else 0.0
    ui.hero(
        "Kunden",
        "Stammdaten für das Dropdown beim Erstellen – und wer wirklich Umsatz bringt.",
        "users",
        chips=[(str(len(cards)), "Kunden"), (fmt_money(total), "Umsatz netto")],
    )
    if len(cards):
        top = float(overview["revenue"].iloc[0]) if len(overview) else 0.0
        ui.strip([
            ("Kunden", str(len(cards))),
            ("Top-Kunde", f"{overview['buyer'].iloc[0]}" if len(overview) else "–"),
            ("Anteil Top-Kunde", f"{top / total * 100:.0f} %" if total else "–"),
            ("Ø Umsatz je Kunde", fmt_money(total / max(1, len(overview)))),
        ])  # fmt: skip
        st.html(ui.customer_cards_html(cards.head(24)))
    else:
        ui.empty_state("Noch keine Kunden", "Speichere einen Kunden beim Erstellen einer Rechnung oder trage unten Stammdaten ein.", "👥")
    with st.container(key="card_edit"):
        st.html('<div class="card-title">Stammdaten bearbeiten</div>')
        edited = st.data_editor(
            frame, num_rows="dynamic", hide_index=True, width="stretch",
            column_config={"country": st.column_config.SelectboxColumn(
                "country", options=list(COUNTRIES), default="DE")},
        )  # fmt: skip
        if st.button("Kunden speichern", type="primary", icon=":material/save:"):
            clean = edited.fillna("").to_dict("records")
            storage.save_customers([c for c in clean if c["name"]])
            navigate("Kunden", "Kunden gespeichert")


# --------------------------------------------------------------------------- settings
def settings_page(storage: Storage, profile: BusinessProfile) -> None:
    """Render the business settings form.

    Parameters
    ----------
    storage : Storage
        Data backend.
    profile : BusinessProfile
        Current settings to edit.
    """
    s = profile.seller
    required = [s.name, s.street, s.postcode, s.city, s.vat_id or s.tax_number, profile.iban, s.email, s.phone, s.contact_person]
    percent = round(sum(1 for r in required if r) / len(required) * 100)
    ui.hero(
        "Einstellungen",
        "Deine Absenderdaten, Bankverbindung und Nummernkreis – einmal pflegen, überall automatisch.",
        "settings",
        chips=[(storage.backend, "Speicher"), (f"{percent} %", "vollständig")],
    )
    left, right = st.columns([2.25, 1], gap="large")
    with left, st.container(key="card_profile"), st.form("profile", border=False):
        st.html('<div class="card-title">Absender &amp; Bank</div>')
        a, b = st.columns(2)
        s.name = a.text_input("Name / Firma", s.name)
        s.contact_person = b.text_input("Ansprechperson", s.contact_person)
        s.street = a.text_input("Straße und Hausnummer", s.street)
        s.postcode = b.text_input("PLZ", s.postcode)
        s.city = a.text_input("Ort", s.city)
        s.email = b.text_input("E-Mail", s.email)
        s.phone = a.text_input("Telefon", s.phone)
        s.vat_id = b.text_input("USt-IdNr.", s.vat_id)
        s.tax_number = a.text_input("Steuernummer", s.tax_number)
        profile.bank_name = b.text_input("Bank", profile.bank_name)
        profile.iban = a.text_input("IBAN", profile.iban)
        profile.bic = b.text_input("BIC", profile.bic)
        profile.invoice_prefix = a.text_input("Nummernkreis-Präfix", profile.invoice_prefix)
        profile.payment_days = int(b.selectbox(
            "Standard-Zahlungsziel (Tage)", TERM_DAYS, TERM_DAYS.index(profile.payment_days)
            if profile.payment_days in TERM_DAYS else 2))  # fmt: skip
        profile.exemption_note = st.text_input("Hinweis bei 0 % USt", profile.exemption_note)
        saved = st.form_submit_button("Einstellungen speichern", type="primary", icon=":material/save:")
    with right, st.container(key="side"), st.container(key="card_status"):
        nxt = storage.next_number(profile.invoice_prefix, date.today().year)
        st.html(
            ui.ring_html(percent, "Profil vollständig" if percent == 100 else "Profil ergänzen", "Pflichtangaben für XRechnung")
            + f'<ul class="checks"><li style="--i:0"><i>#</i>Nächste Rechnung: {nxt}</li>'
            + f'<li style="--i:1"><i>€</i>Zahlungsziel: {profile.payment_days} Tage</li>'
            + f'<li style="--i:2"><i>☁</i>Speicher: {storage.backend}</li></ul>'
        )
    if saved:
        storage.save_profile(profile)
        navigate("Einstellungen", "Einstellungen gespeichert")
