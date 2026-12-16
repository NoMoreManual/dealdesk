"""Page implementations: dashboard, pipeline, quotes, contracts, customers, text blocks, settings."""

from __future__ import annotations

from dataclasses import asdict
from datetime import date, timedelta
from typing import Any

import pandas as pd
import streamlit as st

from dealdesk import ui
from dealdesk.analytics import (
    build_dashboard_bundle,
    build_pipeline_bundle,
    contract_frame,
    counts,
    customer_overview,
    demo_frames,
    quote_state,
)
from dealdesk.documents import (
    contract_docx,
    contract_pdf,
    quote_docx,
    quote_pdf,
    validate_contract,
    validate_quote,
)
from dealdesk.models import (
    BILLING,
    CONTRACT_STATUSES,
    COUNTRIES,
    EXPIRED,
    EXPIRING,
    QUOTE_STATUSES,
    UNITS,
    VAT_OPTIONS,
    BusinessProfile,
    Contract,
    LineItem,
    Party,
    Quote,
    add_months,
    compute_totals,
    fmt_date,
    fmt_money,
    now_iso,
)
from dealdesk.storage import Storage
from dealdesk.templates import (
    BLOCK_CATEGORIES,
    CAT_CLAUSE,
    CAT_CLOSING,
    CAT_INTRO,
    CONTRACT_TEMPLATES,
    DEFAULT_BLOCKS,
)

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
ITEM_COLS_Q = ["Beschreibung", "Menge", "Einheit", "Einzelpreis (netto)", "USt", "Optional"]
ITEM_COLS_C = ITEM_COLS_Q[:5]
PAY_DAYS = [0, 7, 14, 21, 30, 45, 60]
VALID_DAYS = [7, 14, 21, 30, 45, 60, 90]
TERMS = {0: "Unbefristet", 3: "3 Monate", 6: "6 Monate", 12: "12 Monate", 24: "24 Monate",
         36: "36 Monate", 48: "48 Monate", 60: "60 Monate"}  # fmt: skip
NOTICE_DAYS = [14, 30, 60, 90, 180]
RENEW_MONTHS = [1, 3, 6, 12]
NEW_CUSTOMER = "➕ Neuer Kunde"
DOT = {"Entwurf": "⚪", "Versendet": "🟣", "Angenommen": "🟢", "Abgelehnt": "🔴", EXPIRED: "🟠",
       "Unterschrift offen": "🟣", "Aktiv": "🟢", EXPIRING: "🟠", "Gekündigt": "🔴", "Beendet": "⚫"}  # fmt: skip
VAT_BY_RATE = {float(rate): label for label, rate in VAT_OPTIONS.items()}
BUYER_ATTRS = {"name": "name", "street": "street", "postcode": "zip", "city": "city",
               "country": "country", "email": "mail", "contact_person": "contact", "vat_id": "vat"}  # fmt: skip

CHECKS_Q = [
    ("Absender: Name und Adresse", "Absender: Name"), ("Absender: Kontakt", "Kontakt"),
    ("Kunde: Name und Adresse", "Kunde: Name"), ("Betreff", "Betreff"),
    ("Mindestens eine Position", "Position"),
]  # fmt: skip
CHECKS_C = [
    ("Absender: Name und Adresse", "Absender: Name"), ("Kunde: Name und Adresse", "Kunde: Name"),
    ("Titel", "Titel"), ("Leistungen", "Leistungen"), ("Klauseln", "Klauseln"),
]  # fmt: skip


def navigate(page: str, flash: str = "") -> None:
    """Switch the sidebar page on the next run (optionally with a toast message)."""
    st.session_state["nav_request"] = page
    if flash:
        st.session_state["flash"] = flash
    st.rerun()


def _opts(base: list[int], current: int) -> list[int]:
    """Options of a selectbox, extended by the stored value if it is not a standard choice."""
    return sorted({*base, int(current)})


def _bkeys(prefix: str) -> dict[str, str]:
    """Session keys of the buyer widgets of a form."""
    return {attr: f"{prefix}_b_{name}" for attr, name in BUYER_ATTRS.items()}


def _readiness(problems: list[str], checks: list[tuple[str, str]]) -> tuple[int, list[tuple[str, bool]]]:
    """Turn validation messages into a percentage and a checklist."""
    rows = [(label, not any(key in p for p in problems)) for label, key in checks]
    known = [key for _, key in checks]
    rows += [(p.rstrip("."), False) for p in problems if not any(k in p for k in known)]
    ok = sum(1 for _, good in rows if good)
    return round(ok / len(rows) * 100), rows


def _blank_items(optional: bool) -> pd.DataFrame:
    row = {"Beschreibung": "", "Menge": 1.0, "Einheit": "Stunde", "Einzelpreis (netto)": 0.0, "USt": "19 %"}
    if optional:
        row["Optional"] = False
    return pd.DataFrame([row], columns=ITEM_COLS_Q if optional else ITEM_COLS_C)


def _items_df(items: list[LineItem], optional: bool) -> pd.DataFrame:
    if not items:
        return _blank_items(optional)
    rows = []
    for i in items:
        row = {"Beschreibung": i.description, "Menge": i.quantity, "Einheit": i.unit if i.unit in UNITS else "Stück",
               "Einzelpreis (netto)": i.unit_price, "USt": VAT_BY_RATE.get(i.vat_rate, "19 %")}  # fmt: skip
        if optional:
            row["Optional"] = bool(i.optional)
        rows.append(row)
    return pd.DataFrame(rows, columns=ITEM_COLS_Q if optional else ITEM_COLS_C)


def _items_from(frame: pd.DataFrame, optional: bool) -> list[LineItem]:
    """Convert the editor table into line items, skipping empty rows."""
    items = []
    for row in frame.itertuples(index=False):
        text = str(row[0] or "").strip()
        if not text or pd.isna(row[1]) or pd.isna(row[3]):
            continue
        items.append(LineItem(
            description=text, quantity=float(row[1]), unit=str(row[2] or "Stück"), unit_price=float(row[3]),
            vat_rate=float(VAT_OPTIONS.get(row[4], 19)),
            optional=bool(optional and len(row) > 5 and not pd.isna(row[5]) and row[5]),
        ))  # fmt: skip
    return items


def _item_columns(optional: bool) -> dict[str, Any]:
    cols: dict[str, Any] = {
        "Beschreibung": st.column_config.TextColumn(required=True, width="medium"),
        "Menge": st.column_config.NumberColumn(step=0.25, format="%.2f", required=True),
        "Einheit": st.column_config.SelectboxColumn(options=UNITS, required=True),
        "Einzelpreis (netto)": st.column_config.NumberColumn(format="%.2f €", required=True),
        "USt": st.column_config.SelectboxColumn(options=list(VAT_OPTIONS), required=True),
    }
    if optional:
        cols["Optional"] = st.column_config.CheckboxColumn(help="Wird angezeigt, aber nicht in die Summe gerechnet.")
    return cols


def _apply_customer(prefix: str, customers: dict[str, dict[str, Any]]) -> None:
    """Copy the chosen saved customer into the buyer fields of a form."""
    data = customers.get(st.session_state[f"{prefix}_customer"])
    if data is None:
        return
    for attr, key in _bkeys(prefix).items():
        st.session_state[key] = data.get(attr, "")


def _customer_card(prefix: str, customers: dict[str, dict[str, Any]], card_key: str) -> None:
    """Render the customer card shared by the quote and the contract form."""
    keys = _bkeys(prefix)
    with st.container(key=card_key):
        st.html('<div class="card-title">Kunde</div>')
        st.selectbox("Gespeicherter Kunde", [NEW_CUSTOMER, *customers], key=f"{prefix}_customer",
                     on_change=_apply_customer, args=(prefix, customers))  # fmt: skip
        a, b = st.columns(2)
        a.text_input("Firma / Name", key=keys["name"])
        b.text_input("E-Mail", key=keys["email"])
        a.text_input("Straße und Hausnummer", key=keys["street"])
        c1, c2 = b.columns([1, 2])
        c1.text_input("PLZ", key=keys["postcode"])
        c2.text_input("Ort", key=keys["city"])
        a.selectbox("Land", list(COUNTRIES), format_func=lambda k: COUNTRIES[k], key=keys["country"])
        b.text_input("Ansprechperson", key=keys["contact_person"])
        a.text_input("USt-IdNr. (optional)", key=keys["vat_id"])
        b.checkbox("Kunde für später speichern", key=f"{prefix}_save_customer")


def _fill_buyer(prefix: str, buyer: Party) -> None:
    for attr, key in _bkeys(prefix).items():
        st.session_state[key] = getattr(buyer, attr)
    st.session_state[f"{prefix}_customer"] = NEW_CUSTOMER
    st.session_state[f"{prefix}_save_customer"] = False


def _read_buyer(prefix: str) -> Party:
    return Party(**{attr: st.session_state[key] for attr, key in _bkeys(prefix).items()})


def _remember_customer(storage: Storage, customers: dict[str, dict[str, Any]], buyer: Party) -> None:
    saved = {**customers, buyer.name: asdict(buyer)}
    storage.save_customers(list(saved.values()))


# --------------------------------------------------------------------------- dashboard + pipeline
def dashboard(storage: Storage, _profile: BusinessProfile) -> None:
    """Render the dashboard page."""
    quotes, contracts = storage.load_quotes(), storage.load_contracts()
    n = counts(quotes, contracts)
    ui.hero("Dashboard", "Pipeline, Abschlussquote, Vertragsfristen und dein NoMoreManual-Effekt auf einen Blick.", "dashboard",
            chips=[(str(n["quotes"]), "Angebote"), (str(n["open"]), "offen"), (str(n["active"]), "Verträge aktiv")])  # fmt: skip
    left, right = st.columns([5, 1.7], vertical_alignment="center")
    left.caption("Zeitraum und Ansichten lassen sich direkt im Dashboard umschalten.")
    demo = right.toggle("Demo-Daten anzeigen", value=False, help="Wird nicht gespeichert.")
    dq, dc = demo_frames() if demo else (quotes, contracts)
    ui.render_dashboard(build_dashboard_bundle(dq, dc))


def pipeline(storage: Storage, _profile: BusinessProfile) -> None:
    """Render the pipeline board and the contract timeline."""
    quotes, contracts = storage.load_quotes(), storage.load_contracts()
    n = counts(quotes, contracts)
    ui.hero("Pipeline", "Angebote nach Phase, gewichtete Prognose und alle Vertragslaufzeiten auf einer Zeitachse.", "pipeline",
            chips=[(str(n["open"]), "offen"), (str(n["won"]), "angenommen"), (str(n["expiring"]), "laufen aus")])  # fmt: skip
    left, right = st.columns([5, 1.7], vertical_alignment="center")
    left.caption("Suche, Kundenfilter und Wahrscheinlichkeiten lassen sich direkt im Board ändern.")
    demo = right.toggle("Demo-Daten anzeigen", value=False, help="Wird nicht gespeichert.", key="pipe_demo")
    dq, dc = demo_frames() if demo else (quotes, contracts)
    ui.render_pipeline(build_pipeline_bundle(dq, dc))


# --------------------------------------------------------------------------- quotes: browse
def quotes_browse(storage: Storage, _profile: BusinessProfile) -> None:
    """Render the searchable quote list with preview and actions."""
    frame = storage.load_quotes()
    n = counts(frame, storage.load_contracts())
    ui.hero("Angebote", "Suchen, filtern, ansehen, herunterladen, Status ändern und angenommene Angebote in Verträge umwandeln.", "quote",
            chips=[(str(n["quotes"]), "gesamt"), (str(n["open"]), "offen"), (str(n["won"]), "angenommen")])  # fmt: skip
    if frame.empty:
        ui.empty_state("Noch keine Angebote", "Erstelle das erste unter „Angebot erstellen“. NoMoreManual erledigt den Rest.", "📝")
        return
    frame = quote_state(frame, date.today())
    with st.container(key="card_filters"):
        c1, c2, c3 = st.columns([2, 3.2, 2], vertical_alignment="bottom")
        query = c1.text_input("Suche", placeholder="Nummer, Kunde oder Betreff")
        states = c2.pills("Status", [*QUOTE_STATUSES, EXPIRED], selection_mode="multi", default=[]) or []
        issued = pd.to_datetime(frame["issue_date"]).dt.date
        span = c3.date_input("Zeitraum", value=(issued.min(), max(issued.max(), date.today())))
    mask = pd.Series(True, index=frame.index)
    if query:
        hay = frame["number"].astype(str) + " " + frame["buyer"].astype(str) + " " + frame["subject"].astype(str)
        mask &= hay.str.contains(query, case=False, regex=False)
    if states:
        mask &= frame["state"].isin(states)
    if isinstance(span, tuple) and len(span) == 2:
        mask &= (issued >= span[0]) & (issued <= span[1])
    view = frame[mask].sort_values("issue_date", ascending=False).reset_index(drop=True)
    ui.strip([
        ("Treffer", f"{len(view)} von {len(frame)}"),
        ("Netto gesamt", fmt_money(float(view["net"].sum()))),
        ("Offen (versendet)", fmt_money(float(view.loc[view["state"] == "Versendet", "net"].sum()))),
        ("Angenommen", fmt_money(float(view.loc[view["state"] == "Angenommen", "net"].sum()))),
    ])  # fmt: skip
    shown = view[["number", "issue_date", "buyer", "subject", "net", "state", "valid_until", "contract_number"]].copy()
    shown["state"] = [f"{DOT.get(s, '•')} {s}" for s in shown["state"]]
    event = st.dataframe(
        shown, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row", key="quotes_table",
        column_config={
            "number": "Nummer", "issue_date": "Datum", "buyer": "Kunde", "subject": "Betreff",
            "net": st.column_config.NumberColumn("Netto", format="%.2f €"), "state": "Status",
            "valid_until": "Gültig bis", "contract_number": "Vertrag",
        },
    )  # fmt: skip
    st.download_button("CSV der Auswahl exportieren", view.drop(columns=["state"]).to_csv(index=False).encode(),
                       "angebote.csv", "text/csv", icon=":material/download:")  # fmt: skip
    rows = event.selection.rows
    number = view.loc[rows[0], "number"] if rows else st.session_state.get("quote_focus")
    if not number:
        st.caption("Zeile anklicken, um die Vorschau zu öffnen.")
        return
    quote = storage.load_quote(str(number))
    if quote is None:
        return
    state = frame.loc[frame["number"] == number, "state"]
    state_name = str(state.iloc[0]) if len(state) else quote.status
    left, right = st.columns([3, 1.35], gap="large")
    with left, st.container(key="paper"):
        ui.render_preview(ui.quote_preview_html(quote, state_name))
    with right:
        _quote_actions(storage, quote, state_name)


def _quote_actions(storage: Storage, q: Quote, state: str) -> None:
    """Summary, status, downloads and actions of one quote."""
    ss = st.session_state
    with st.container(key="card_detail"):
        st.html(ui.quote_header_html(q, state))
        status = st.selectbox("Status ändern", QUOTE_STATUSES, index=QUOTE_STATUSES.index(q.status), key=f"qst_{q.number}")
        if status != q.status and st.button("Status speichern", type="primary", width="stretch", key=f"qsave_{q.number}"):
            storage.set_quote_status(q.number, status)
            ss["quote_focus"] = q.number
            navigate("Angebote", f"Status von {q.number}: {status}")
        pdf, docx = storage.load_quote_files(q.number)
        d1, d2 = st.columns(2)
        if pdf:
            d1.download_button("PDF", pdf, f"{q.number}.pdf", "application/pdf", width="stretch", icon=":material/picture_as_pdf:")
        if docx:
            d2.download_button("Word", docx, f"{q.number}.docx", DOCX_MIME, width="stretch", icon=":material/description:")
        if q.status == "Angenommen" and not q.contract_number:
            if st.button("Vertrag erstellen", type="primary", width="stretch", icon=":material/gavel:", key=f"mk_{q.number}"):
                ss["contract_from_quote"] = q.number
                navigate("Vertrag erstellen")
        e1, e2 = st.columns(2)
        if e1.button("Bearbeiten", width="stretch", icon=":material/edit:", key=f"edit_{q.number}"):
            ss["edit_quote"] = q.number
            ss.pop("quote_copy_from", None)
            navigate("Angebot erstellen")
        if e2.button("Duplizieren", width="stretch", icon=":material/content_copy:", key=f"dup_{q.number}"):
            ss.pop("edit_quote", None)
            ss["quote_copy_from"] = q.number
            navigate("Angebot erstellen")
        with st.popover("Löschen", icon=":material/delete:", width="stretch"):
            st.warning("Das Angebot wird endgültig entfernt.")
            if st.button("Ja, löschen", key=f"del_{q.number}", type="primary"):
                storage.delete_quote(q.number)
                ss.pop("quote_focus", None)
                navigate("Angebote", f"{q.number} gelöscht")


# --------------------------------------------------------------------------- quotes: create
def _init_quote(existing: Quote | None, source: Quote | None, profile: BusinessProfile, blocks: list[dict[str, str]]) -> None:
    """Fill the quote form widgets once per edited / copied quote."""
    ss = st.session_state
    tag = f"edit:{existing.number}" if existing else (f"copy:{source.number}" if source else "new")
    if ss.get("q_tag") == tag and "q_subject" in ss:
        return
    ss["q_tag"] = tag
    ss["q_nonce"] = ss.get("q_nonce", 0) + 1
    base = existing or source
    intro = next((b["text"] for b in blocks if b["category"] == CAT_INTRO), "")
    closing = next((b["text"] for b in blocks if b["category"] == CAT_CLOSING), "")
    today = date.today()
    ss["q_issue"] = existing.issue_date if existing else today
    days = (existing.valid_until - existing.issue_date).days if existing else profile.valid_days
    ss["q_days"] = days if days in VALID_DAYS else 30
    ss["q_status"] = existing.status if existing else "Entwurf"
    ss["q_subject"] = base.subject if base else ""
    ss["q_intro"] = base.intro if base else intro
    ss["q_closing"] = base.closing if base else closing
    ss["q_payment"] = base.payment_terms if base else f"Zahlbar innerhalb von {profile.payment_days} Tagen nach Rechnungsstellung ohne Abzug."
    ss["q_delivery"] = base.delivery if base else ""
    ss["q_discount"] = float(base.discount_pct) if base else 0.0
    ss["q_intro_pick"] = ss["q_closing_pick"] = "– Baustein wählen –"
    _fill_buyer("q", base.buyer if base else Party())
    ss["q_items_df"] = _items_df(base.items if base else [], optional=True)


def _apply_block(target: str, picker: str, texts: dict[str, str]) -> None:
    """Copy the chosen text block into a text area."""
    text = texts.get(st.session_state[picker])
    if text:
        st.session_state[target] = text


def quote_create(storage: Storage, profile: BusinessProfile) -> None:
    """Render the create / edit quote form."""
    ss = st.session_state
    edit_no = ss.get("edit_quote")
    existing = storage.load_quote(edit_no) if edit_no else None
    source = storage.load_quote(ss["quote_copy_from"]) if (not existing and ss.get("quote_copy_from")) else None
    blocks = storage.load_blocks()
    title = f"Angebot {existing.number} bearbeiten" if existing else ("Angebot duplizieren" if source else "Angebot erstellen")
    ui.hero(title, "Positionen, Rabatt und Texte werden live berechnet. Ausgabe als PDF und als bearbeitbares Word-Dokument.", "quote",
            chips=[("PDF", "fertig"), ("Word", "editierbar"), ("live", "Prüfung")])  # fmt: skip
    _init_quote(existing, source, profile, blocks)
    customers = {c["name"]: c for c in storage.load_customers()}
    intro_t = {b["title"]: b["text"] for b in blocks if b["category"] == CAT_INTRO}
    close_t = {b["title"]: b["text"] for b in blocks if b["category"] == CAT_CLOSING}
    left, right = st.columns([2.25, 1], gap="large")
    with left:
        _customer_card("q", customers, "card_customer")
        with st.container(key="card_data"):
            st.html('<div class="card-title">Angebotsdaten</div>')
            st.text_input("Betreff", key="q_subject", placeholder="z. B. Entwicklung eines Messsystems")
            d1, d2, d3, d4 = st.columns(4)
            issue = d1.date_input("Angebotsdatum", key="q_issue")
            d2.selectbox("Gültigkeit (Tage)", VALID_DAYS, key="q_days")
            d3.number_input("Rabatt (%)", min_value=0.0, max_value=100.0, step=1.0, key="q_discount")
            d4.selectbox("Status", QUOTE_STATUSES, key="q_status")
            st.text_input("Lieferung / Leistungszeitraum (optional)", key="q_delivery", placeholder="z. B. Start 4 Wochen nach Beauftragung")
            st.text_input("Zahlungsbedingungen", key="q_payment")
        with st.container(key="card_items"):
            st.html('<div class="card-title">Positionen</div>')
            edited = st.data_editor(ss["q_items_df"], key=f"qitems_{ss['q_nonce']}", num_rows="dynamic", hide_index=True,
                                    width="stretch", column_config=_item_columns(True))  # fmt: skip
        with st.container(key="card_texts"):
            st.html('<div class="card-title">Texte</div>')
            p1, p2 = st.columns(2)
            p1.selectbox("Einleitung aus Baustein", ["– Baustein wählen –", *intro_t], key="q_intro_pick",
                         on_change=_apply_block, args=("q_intro", "q_intro_pick", intro_t))  # fmt: skip
            p2.selectbox("Schlusstext aus Baustein", ["– Baustein wählen –", *close_t], key="q_closing_pick",
                         on_change=_apply_block, args=("q_closing", "q_closing_pick", close_t))  # fmt: skip
            st.text_area("Einleitung", key="q_intro", height=100)
            st.text_area("Schlusstext", key="q_closing", height=100)
    items = _items_from(edited, optional=True)
    totals = compute_totals(items, ss["q_discount"])
    buyer = _read_buyer("q")
    number = existing.number if existing else storage.next_number("quote", profile.quote_prefix, issue.year)
    quote = Quote(
        number=number, issue_date=issue, valid_until=issue + timedelta(days=ss["q_days"]), seller=profile.seller,
        buyer=buyer, items=items, subject=ss["q_subject"].strip(), intro=ss["q_intro"], closing=ss["q_closing"],
        payment_terms=ss["q_payment"], delivery=ss["q_delivery"], discount_pct=float(ss["q_discount"]),
        iban=profile.iban, bic=profile.bic, bank_name=profile.bank_name, status=ss["q_status"],
        contract_number=existing.contract_number if existing else "",
        created_at=existing.created_at if existing else now_iso(),
    )  # fmt: skip
    problems = validate_quote(quote)
    percent, rows = _readiness(problems, CHECKS_Q)
    with right, st.container(key="side"):
        with st.container(key="card_ready"):
            head = "Alles bereit zum Speichern" if not problems else "Fast geschafft"
            text = f"Nächste Nummer: {number}" if not existing else "Änderungen werden neu gerendert"
            st.html(ui.ring_html(percent, head, text) + ui.checks_html(rows))
        with st.container(key="card_totals"):
            lines = []
            if totals.discount:
                lines += [("Netto vor Rabatt", fmt_money(totals.subtotal)), (f"Rabatt {ss['q_discount']:g} %", "− " + fmt_money(totals.discount))]
            lines += [("Netto", fmt_money(totals.net)), ("Umsatzsteuer", fmt_money(totals.tax))]
            st.html('<div class="card-title">Summe</div>' + ui.totals_html(lines, ("Gesamtbetrag", fmt_money(totals.gross))))
            saved = st.button("Angebot speichern", type="primary", width="stretch", icon=":material/bolt:")
            st.toggle("Live-Vorschau anzeigen", key="q_live")
    if ss.get("q_live"):
        with st.container(key="paper"):
            ui.render_preview(ui.quote_preview_html(quote))
    if not saved:
        return
    if problems:
        for text in problems:
            st.error(text)
        return
    storage.save_quote(quote, quote_pdf(quote), quote_docx(quote))
    if ss.get("q_save_customer") and buyer.name:
        _remember_customer(storage, customers, buyer)
    for key in ("edit_quote", "quote_copy_from", "q_tag", "q_live"):
        ss.pop(key, None)
    ss["quote_focus"] = number
    navigate("Angebote", f"Angebot {number} gespeichert, automatisch erstellt mit NoMoreManual")


# --------------------------------------------------------------------------- contracts: browse
def contracts_browse(storage: Storage, _profile: BusinessProfile) -> None:
    """Render the searchable contract list with preview and actions."""
    raw = storage.load_contracts()
    n = counts(storage.load_quotes(), raw)
    ui.hero("Verträge", "Laufzeiten, Kündigungsfristen und Status aller Verträge, mit Vorschau, PDF und Word.", "contract",
            chips=[(str(n["contracts"]), "gesamt"), (str(n["active"]), "aktiv"), (str(n["expiring"]), "laufen aus")])  # fmt: skip
    if raw.empty:
        ui.empty_state("Noch keine Verträge", "Erstelle einen Vertrag unter „Vertrag erstellen“ oder wandle ein angenommenes Angebot um.", "📜")
        return
    frame = contract_frame(raw, date.today())
    with st.container(key="card_filters"):
        c1, c2, c3 = st.columns([2, 3.4, 1.6], vertical_alignment="bottom")
        query = c1.text_input("Suche", placeholder="Nummer, Kunde oder Titel")
        states = c2.pills("Status", [*CONTRACT_STATUSES, EXPIRING], selection_mode="multi", default=[]) or []
        soon = c3.toggle("Frist ≤ 60 Tage", help="Kündigungsfrist endet innerhalb von 60 Tagen.")
    mask = pd.Series(True, index=frame.index)
    if query:
        hay = frame["number"].astype(str) + " " + frame["buyer"].astype(str) + " " + frame["title"].astype(str)
        mask &= hay.str.contains(query, case=False, regex=False)
    if states:
        mask &= frame["state"].isin(states)
    if soon:
        left_days = (frame["notice_by"] - pd.Timestamp(date.today())).dt.days
        mask &= left_days.between(0, 60)
    view = frame[mask].sort_values("start_date", ascending=False).reset_index(drop=True)
    live = view[view["state"].isin(["Aktiv", EXPIRING])]
    nxt = view.loc[view["notice_by"] >= pd.Timestamp(date.today()), "notice_by"].min() if len(view) else pd.NaT
    ui.strip([
        ("Treffer", f"{len(view)} von {len(frame)}"),
        ("Jahreswert aktiv", fmt_money(float(live["annual_value"].sum()))),
        ("Gesamtwert", fmt_money(float(view["total_value"].sum()))),
        ("Nächste Kündigungsfrist", fmt_date(nxt.date()) if pd.notna(nxt) else "–"),
    ])  # fmt: skip
    shown = pd.DataFrame({
        "number": view["number"], "type": view["type"], "buyer": view["buyer"], "title": view["title"],
        "annual_value": view["annual_value"], "state": [f"{DOT.get(s, '•')} {s}" for s in view["state"]],
        "end": view["eff_end"].dt.strftime("%Y-%m-%d").fillna("unbefristet"),
        "notice": view["notice_by"].dt.strftime("%Y-%m-%d").fillna("–"),
    })  # fmt: skip
    event = st.dataframe(
        shown, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row", key="contracts_table",
        column_config={
            "number": "Nummer", "type": "Art", "buyer": "Kunde", "title": "Titel",
            "annual_value": st.column_config.NumberColumn("Jahreswert", format="%.2f €"),
            "state": "Status", "end": "Laufzeitende", "notice": "Kündigung bis",
        },
    )  # fmt: skip
    st.download_button("CSV der Auswahl exportieren", view.drop(columns=["state", "eff_end", "notice_by", "start", "auto"]).to_csv(index=False).encode(),
                       "vertraege.csv", "text/csv", icon=":material/download:")  # fmt: skip
    rows = event.selection.rows
    number = view.loc[rows[0], "number"] if rows else st.session_state.get("contract_focus")
    if not number:
        st.caption("Zeile anklicken, um die Vorschau zu öffnen.")
        return
    contract = storage.load_contract(str(number))
    if contract is None:
        return
    state = frame.loc[frame["number"] == number, "state"]
    state_name = str(state.iloc[0]) if len(state) else contract.status
    left, right = st.columns([3, 1.35], gap="large")
    with left, st.container(key="paper"):
        ui.render_preview(ui.contract_preview_html(contract, state_name))
    with right:
        _contract_actions(storage, contract, state_name)


def _contract_actions(storage: Storage, c: Contract, state: str) -> None:
    """Summary, term bar, status, downloads and actions of one contract."""
    ss = st.session_state
    with st.container(key="card_detail"):
        st.html(ui.contract_header_html(c, state))
        status = st.selectbox("Status ändern", CONTRACT_STATUSES, index=CONTRACT_STATUSES.index(c.status), key=f"cst_{c.number}")
        if status != c.status and st.button("Status speichern", type="primary", width="stretch", key=f"csave_{c.number}"):
            storage.set_contract_status(c.number, status)
            ss["contract_focus"] = c.number
            navigate("Verträge", f"Status von {c.number}: {status}")
        pdf, docx = storage.load_contract_files(c.number)
        d1, d2 = st.columns(2)
        if pdf:
            d1.download_button("PDF", pdf, f"{c.number}.pdf", "application/pdf", width="stretch", icon=":material/picture_as_pdf:")
        if docx:
            d2.download_button("Word", docx, f"{c.number}.docx", DOCX_MIME, width="stretch", icon=":material/description:")
        if st.button("Bearbeiten", width="stretch", icon=":material/edit:", key=f"cedit_{c.number}"):
            ss["edit_contract"] = c.number
            ss.pop("contract_from_quote", None)
            navigate("Vertrag erstellen")
        with st.popover("Löschen", icon=":material/delete:", width="stretch"):
            st.warning("Der Vertrag wird endgültig entfernt.")
            if st.button("Ja, löschen", key=f"cdel_{c.number}", type="primary"):
                storage.delete_contract(c.number)
                ss.pop("contract_focus", None)
                navigate("Verträge", f"{c.number} gelöscht")


# --------------------------------------------------------------------------- contracts: create
def _template_defaults(kind: str) -> dict[str, Any]:
    return CONTRACT_TEMPLATES.get(kind, CONTRACT_TEMPLATES["Individueller Vertrag"])


def _apply_template(texts: dict[str, str]) -> None:
    """Apply term, billing, preamble and clauses of the chosen contract type."""
    ss = st.session_state
    tpl = _template_defaults(ss["c_type"])
    ss["c_title"] = tpl["title"]
    ss["c_term"], ss["c_notice"], ss["c_auto"] = tpl["term"], tpl["notice"], tpl["auto"]
    ss["c_renew"], ss["c_billing"], ss["c_preamble"] = tpl["renew"], tpl["billing"], tpl["preamble"]
    ss["c_clauses"] = [t for t in tpl["clauses"] if t in texts]


def _init_contract(existing: Contract | None, quote: Quote | None, profile: BusinessProfile, texts: dict[str, str]) -> None:
    """Fill the contract form widgets once per edited contract / source quote."""
    ss = st.session_state
    tag = f"edit:{existing.number}" if existing else (f"quote:{quote.number}" if quote else "new")
    if ss.get("c_tag") == tag and "c_title" in ss:
        return
    ss["c_tag"] = tag
    ss["c_nonce"] = ss.get("c_nonce", 0) + 1
    if existing:
        ss["c_type"] = existing.type if existing.type in CONTRACT_TEMPLATES else "Individueller Vertrag"
        ss["c_title"], ss["c_start"], ss["c_term"] = existing.title, existing.start_date, existing.term_months
        ss["c_notice"], ss["c_auto"], ss["c_renew"] = existing.notice_days, existing.auto_renew, existing.renew_months
        ss["c_billing"], ss["c_preamble"], ss["c_extra"] = existing.billing, existing.preamble, existing.extra
        ss["c_clauses"] = [c["title"] for c in existing.clauses]
        ss["c_status"], ss["c_quote"] = existing.status, existing.quote_number
        _fill_buyer("c", existing.buyer)
        ss["c_items_df"] = _items_df(existing.items, optional=False)
        return
    ss["c_type"] = "Dienstleistungsvertrag"
    _apply_template(texts)
    ss["c_start"], ss["c_extra"], ss["c_status"], ss["c_quote"] = date.today(), "", "Entwurf", ""
    if quote:
        ss["c_title"] = f"{ss['c_title']}: {quote.subject}" if quote.subject else ss["c_title"]
        ss["c_quote"] = quote.number
        _fill_buyer("c", quote.buyer)
        ss["c_items_df"] = _items_df([i for i in quote.items if not i.optional], optional=False)
    else:
        _fill_buyer("c", Party())
        ss["c_items_df"] = _items_df([], optional=False)


def contract_create(storage: Storage, profile: BusinessProfile) -> None:
    """Render the create / edit contract form."""
    ss = st.session_state
    edit_no = ss.get("edit_contract")
    existing = storage.load_contract(edit_no) if edit_no else None
    src_no = ss.get("contract_from_quote")
    quote = storage.load_quote(src_no) if (not existing and src_no) else None
    blocks = storage.load_blocks()
    texts = {b["title"]: b["text"] for b in blocks if b["category"] == CAT_CLAUSE}
    if existing:  # clauses of an edited contract keep their stored wording
        texts = {**texts, **{c["title"]: c["text"] for c in existing.clauses}}
    title = f"Vertrag {existing.number} bearbeiten" if existing else ("Vertrag aus Angebot " + quote.number if quote else "Vertrag erstellen")
    ui.hero(title, "Vorlage wählen, Laufzeit und Fristen festlegen, Klauseln aus der Bibliothek zusammenstellen.", "contract",
            chips=[("5", "Vorlagen"), (str(len(texts)), "Klauseln"), ("PDF + Word", "Ausgabe")])  # fmt: skip
    _init_contract(existing, quote, profile, texts)
    customers = {c["name"]: c for c in storage.load_customers()}
    left, right = st.columns([2.25, 1], gap="large")
    with left:
        with st.container(key="card_template"):
            st.html('<div class="card-title">Vorlage</div>')
            t1, t2 = st.columns([1.2, 1.4], vertical_alignment="center")
            t1.selectbox("Vertragsart", list(CONTRACT_TEMPLATES), key="c_type", on_change=_apply_template, args=(texts,))
            with t2:
                st.html(f'<div class="due" style="margin-top:1.4rem">{ui.escape(_template_defaults(ss["c_type"])["blurb"])}</div>')
        _customer_card("c", customers, "card_customer")
        with st.container(key="card_data"):
            st.html('<div class="card-title">Vertragsdaten</div>')
            st.text_input("Titel", key="c_title")
            a, b, c_, d = st.columns(4)
            start = a.date_input("Vertragsbeginn", key="c_start")
            b.selectbox("Laufzeit", _opts(list(TERMS), ss["c_term"]), format_func=lambda m: TERMS.get(m, f"{m} Monate"), key="c_term")
            c_.selectbox("Kündigungsfrist (Tage)", _opts(NOTICE_DAYS, ss["c_notice"]), key="c_notice")
            d.selectbox("Status", CONTRACT_STATUSES, key="c_status")
            e1, e2, e3, e4 = st.columns(4, vertical_alignment="bottom")
            e1.checkbox("Automatische Verlängerung", key="c_auto", disabled=ss["c_term"] == 0)
            e2.selectbox("Verlängerung um (Monate)", _opts(RENEW_MONTHS, ss["c_renew"]), key="c_renew", disabled=not ss["c_auto"] or ss["c_term"] == 0)
            e3.selectbox("Abrechnung", list(BILLING), key="c_billing")
            e4.text_input("Angebotsbezug", key="c_quote", placeholder="z. B. AN-2026-0001")
        with st.container(key="card_items"):
            st.html('<div class="card-title">Leistungen &amp; Vergütung</div>')
            edited = st.data_editor(ss["c_items_df"], key=f"citems_{ss['c_nonce']}", num_rows="dynamic", hide_index=True,
                                    width="stretch", column_config=_item_columns(False))  # fmt: skip
            st.caption("Beträge gelten je Abrechnungszeitraum. Bei „Einmalig“ ist es die Gesamtvergütung.")
        with st.container(key="card_texts"):
            st.html('<div class="card-title">Präambel &amp; Klauseln</div>')
            st.text_area("Präambel", key="c_preamble", height=90)
            options = list(dict.fromkeys([*texts, *ss["c_clauses"]]))
            ss["c_clauses"] = [t for t in ss["c_clauses"] if t in options]
            st.multiselect("Klauseln (Reihenfolge = Auswahlreihenfolge)", options, key="c_clauses")
            st.text_area("Besondere Vereinbarungen (optional)", key="c_extra", height=90,
                         help="Eigener Freitext, wird als letzter Paragraph eingefügt.")  # fmt: skip
    items = _items_from(edited, optional=False)
    buyer = _read_buyer("c")
    number = existing.number if existing else storage.next_number("contract", profile.contract_prefix, start.year)
    contract = Contract(
        number=number, type=ss["c_type"], title=ss["c_title"].strip(), start_date=start, seller=profile.seller, buyer=buyer,
        items=items, term_months=int(ss["c_term"]), notice_days=int(ss["c_notice"]), auto_renew=bool(ss["c_auto"] and ss["c_term"] > 0),
        renew_months=int(ss["c_renew"]), billing=ss["c_billing"], preamble=ss["c_preamble"],
        clauses=[{"title": t, "text": texts[t]} for t in ss["c_clauses"] if t in texts], extra=ss["c_extra"],
        quote_number=ss["c_quote"].strip(), payment_days=profile.payment_days, jurisdiction=profile.jurisdiction,
        status=ss["c_status"], created_at=existing.created_at if existing else now_iso(),
    )  # fmt: skip
    problems = validate_contract(contract, needs_items=_template_defaults(ss["c_type"])["needs_items"])
    percent, rows = _readiness(problems, [c for c in CHECKS_C if c[0] != "Leistungen" or _template_defaults(ss["c_type"])["needs_items"]])
    with right, st.container(key="side"):
        with st.container(key="card_ready"):
            head = "Alles bereit zum Speichern" if not problems else "Fast geschafft"
            text = f"Nächste Nummer: {number}" if not existing else "Änderungen werden neu gerendert"
            st.html(ui.ring_html(percent, head, text) + ui.checks_html(rows))
        with st.container(key="card_totals"):
            t = contract.totals
            lines = [("Je Abrechnungszeitraum (netto)", fmt_money(t.net)), ("Jahreswert (netto)", fmt_money(contract.annual_value)),
                     ("Laufzeit", TERMS.get(contract.term_months, f"{contract.term_months} Monate")),
                     ("Ende", fmt_date(contract.end_date) if contract.end_date else "unbefristet"),
                     ("Kündigung bis", fmt_date(contract.notice_deadline(start)) if contract.end_date else "jederzeit mit Frist")]  # fmt: skip
            st.html('<div class="card-title">Vertragswert</div>' + ui.totals_html(lines, ("Gesamtwert 1. Laufzeit", fmt_money(contract.total_value))))
            st.html(ui.term_bar_html(start, contract.end_date, contract.notice_deadline(start), date.today(), contract.auto_renew))
            saved = st.button("Vertrag speichern", type="primary", width="stretch", icon=":material/bolt:")
            st.toggle("Live-Vorschau anzeigen", key="c_live")
    if ss.get("c_live"):
        with st.container(key="paper"):
            ui.render_preview(ui.contract_preview_html(contract))
    if not saved:
        return
    if problems:
        for text in problems:
            st.error(text)
        return
    storage.save_contract(contract, contract_pdf(contract), contract_docx(contract))
    if ss.get("c_save_customer") and buyer.name:
        _remember_customer(storage, customers, buyer)
    for key in ("edit_contract", "contract_from_quote", "c_tag", "c_live"):
        ss.pop(key, None)
    ss["contract_focus"] = number
    navigate("Verträge", f"Vertrag {number} gespeichert, automatisch erstellt mit NoMoreManual")


# --------------------------------------------------------------------------- customers
def customers_page(storage: Storage, _profile: BusinessProfile) -> None:
    """Render the customer cards and the editable customer table."""
    cols = ["name", "contact_person", "email", "street", "postcode", "city", "country", "vat_id", "phone"]
    saved = storage.load_customers()
    frame = pd.DataFrame(saved, columns=cols)
    overview = customer_overview(storage.load_quotes(), storage.load_contracts())
    known = set(overview["buyer"])
    extra = pd.DataFrame(
        [{"buyer": c["name"], "volume": 0.0, "won": 0.0, "open": 0.0, "quotes": 0, "contracts": 0, "annual": 0.0, "last": ""}
         for c in saved if c["name"] not in known],
        columns=overview.columns,
    )  # fmt: skip
    cards = pd.concat([overview, extra], ignore_index=True) if len(extra) else overview
    won = float(overview["won"].sum()) if len(overview) else 0.0
    annual = float(overview["annual"].sum()) if len(overview) else 0.0
    ui.hero("Kunden", "Stammdaten fürs Dropdown, und wer wirklich Umsatz und laufende Verträge bringt.", "users",
            chips=[(str(len(cards)), "Kunden"), (fmt_money(won), "gewonnen"), (fmt_money(annual), "Verträge p. a.")])  # fmt: skip
    if len(cards):
        top = overview.iloc[0] if len(overview) else None
        ui.strip([
            ("Kunden", str(len(cards))),
            ("Top-Kunde", str(top["buyer"]) if top is not None else "–"),
            ("Anteil Top-Kunde", f"{top['won'] / won * 100:.0f} %" if top is not None and won else "–"),
            ("Ø gewonnen je Kunde", fmt_money(won / max(1, len(overview)))),
        ])  # fmt: skip
        st.html(ui.customer_cards_html(cards.head(24)))
    else:
        ui.empty_state("Noch keine Kunden", "Speichere einen Kunden beim Erstellen eines Angebots oder trage unten Stammdaten ein.", "👥")
    with st.container(key="card_edit"):
        st.html('<div class="card-title">Stammdaten bearbeiten</div>')
        edited = st.data_editor(
            frame, num_rows="dynamic", hide_index=True, width="stretch",
            column_config={"country": st.column_config.SelectboxColumn("country", options=list(COUNTRIES), default="DE")},
        )  # fmt: skip
        if st.button("Kunden speichern", type="primary", icon=":material/save:"):
            clean = edited.fillna("").to_dict("records")
            storage.save_customers([c for c in clean if c["name"]])
            navigate("Kunden", "Kunden gespeichert")


# --------------------------------------------------------------------------- text blocks
def blocks_page(storage: Storage, _profile: BusinessProfile) -> None:
    """Render the text-block library: browse, edit, add and restore defaults."""
    blocks = storage.load_blocks()
    per_cat = {c: sum(1 for b in blocks if b["category"] == c) for c in BLOCK_CATEGORIES}
    ui.hero("Textbausteine", "Einleitungen, Schlusstexte und Vertragsklauseln einmal pflegen und überall wiederverwenden.", "blocks",
            chips=[(str(per_cat[CAT_INTRO] + per_cat[CAT_CLOSING]), "Angebotstexte"), (str(per_cat[CAT_CLAUSE]), "Klauseln")])  # fmt: skip
    st.info("Die mitgelieferten Texte sind allgemeine Startvorlagen für B2B und keine Rechtsberatung. "
            "Bitte vor dem Einsatz juristisch prüfen lassen. In Klauseln sind die Platzhalter "
            "{payment_days} und {jurisdiction} möglich.", icon=":material/gavel:")  # fmt: skip
    left, right = st.columns([2.25, 1], gap="large")
    with left, st.container(key="card_editor"):
        st.html('<div class="card-title">Baustein bearbeiten</div>')
        labels = [f"{b['category']} · {b['title']}" for b in blocks]
        new = "➕ Neuer Baustein"
        pick = st.selectbox("Baustein", [new, *labels], key="blk_pick")
        current = blocks[labels.index(pick)] if pick != new else {"category": CAT_CLAUSE, "title": "", "text": ""}
        tag = pick
        if st.session_state.get("blk_tag") != tag or "blk_title" not in st.session_state:
            st.session_state.update(blk_tag=tag, blk_cat=current["category"], blk_title=current["title"], blk_text=current["text"])
        a, b = st.columns(2)
        b.selectbox("Kategorie", BLOCK_CATEGORIES, key="blk_cat")
        a.text_input("Titel", key="blk_title")
        st.text_area("Text", key="blk_text", height=190)
        s1, s2 = st.columns(2)
        if s1.button("Baustein speichern", type="primary", width="stretch", icon=":material/save:"):
            title = st.session_state["blk_title"].strip()
            if not title or not st.session_state["blk_text"].strip():
                st.error("Titel und Text dürfen nicht leer sein.")
            else:
                entry = {"category": st.session_state["blk_cat"], "title": title, "text": st.session_state["blk_text"].strip()}
                if pick == new:
                    blocks.append(entry)
                else:
                    blocks[labels.index(pick)] = entry
                storage.save_blocks(blocks)
                st.session_state.pop("blk_tag", None)
                navigate("Textbausteine", f"Baustein „{title}“ gespeichert")
        with s2.popover("Löschen / zurücksetzen", icon=":material/delete:", width="stretch"):
            if pick != new and st.button("Diesen Baustein löschen", key="blk_del"):
                blocks.pop(labels.index(pick))
                storage.save_blocks(blocks)
                st.session_state.pop("blk_tag", None)
                navigate("Textbausteine", "Baustein gelöscht")
            if st.button("Alle auf Standard zurücksetzen", key="blk_reset", type="primary"):
                storage.save_blocks([dict(x) for x in DEFAULT_BLOCKS])
                st.session_state.pop("blk_tag", None)
                navigate("Textbausteine", "Standard-Bausteine wiederhergestellt")
    with right:
        st.html(ui.blocks_html(blocks, BLOCK_CATEGORIES))


# --------------------------------------------------------------------------- settings
def settings_page(storage: Storage, profile: BusinessProfile) -> None:
    """Render the business settings form."""
    s = profile.seller
    required = [s.name, s.street, s.postcode, s.city, s.email or s.phone, s.contact_person, profile.iban, profile.jurisdiction]
    percent = round(sum(1 for r in required if r) / len(required) * 100)
    ui.hero("Einstellungen", "Absenderdaten, Bankverbindung, Nummernkreise und Standardwerte, einmal pflegen und überall automatisch nutzen.", "settings",
            chips=[(storage.backend, "Speicher"), (f"{percent} %", "vollständig")])  # fmt: skip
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
        st.html('<div class="card-title" style="margin-top:1rem">Nummernkreise &amp; Standardwerte</div>')
        a, b = st.columns(2)
        profile.quote_prefix = a.text_input("Präfix Angebote", profile.quote_prefix)
        profile.contract_prefix = b.text_input("Präfix Verträge", profile.contract_prefix)
        profile.valid_days = int(a.selectbox("Standard-Gültigkeit Angebote (Tage)", VALID_DAYS,
                                             VALID_DAYS.index(profile.valid_days) if profile.valid_days in VALID_DAYS else 3))  # fmt: skip
        profile.payment_days = int(b.selectbox("Standard-Zahlungsziel (Tage)", PAY_DAYS,
                                               PAY_DAYS.index(profile.payment_days) if profile.payment_days in PAY_DAYS else 2))  # fmt: skip
        profile.jurisdiction = st.text_input("Gerichtsstand (Ort)", profile.jurisdiction, help="Wird in der Klausel „Gerichtsstand“ eingesetzt.")
        saved = st.form_submit_button("Einstellungen speichern", type="primary", icon=":material/save:")
    with right, st.container(key="side"), st.container(key="card_status"):
        year = date.today().year
        nq = storage.next_number("quote", profile.quote_prefix, year)
        nc = storage.next_number("contract", profile.contract_prefix, year)
        st.html(
            ui.ring_html(percent, "Profil vollständig" if percent == 100 else "Profil ergänzen", "Pflichtangaben für Angebote und Verträge")
            + f'<ul class="checks"><li style="--i:0"><i>#</i>Nächstes Angebot: {nq}</li>'
            + f'<li style="--i:1"><i>#</i>Nächster Vertrag: {nc}</li>'
            + f'<li style="--i:2"><i>€</i>Zahlungsziel: {profile.payment_days} Tage</li>'
            + f'<li style="--i:3"><i>☁</i>Speicher: {storage.backend}</li></ul>'
        )
    if saved:
        storage.save_profile(profile)
        navigate("Einstellungen", "Einstellungen gespeichert")
