"""Smoke test: models, documents, storage, analytics, embedded pages and all Streamlit pages.

Run from the project folder:  python tests/smoke_test.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TMP = tempfile.mkdtemp(prefix="dealdesk_test_")
os.chdir(TMP)  # Storage writes to ./data when no S3 is configured

from dealdesk import ui  # noqa: E402
from dealdesk.analytics import (  # noqa: E402
    build_dashboard_bundle,
    build_pipeline_bundle,
    counts,
    customer_overview,
    demo_frames,
)
from dealdesk.config import S3Settings  # noqa: E402
from dealdesk.documents import (  # noqa: E402
    contract_docx,
    contract_pdf,
    quote_docx,
    quote_pdf,
    validate_contract,
    validate_quote,
)
from dealdesk.models import (  # noqa: E402
    BusinessProfile,
    Contract,
    LineItem,
    Party,
    Quote,
    add_months,
    compute_totals,
)
from dealdesk.storage import Storage  # noqa: E402
from dealdesk.templates import CONTRACT_TEMPLATES, DEFAULT_BLOCKS  # noqa: E402

OK = []


def check(name: str, cond: bool, extra: str = "") -> None:
    OK.append(cond)
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra else ""))


def party(name: str) -> Party:
    return Party(name=name, street="Hauptstr. 1", postcode="59494", city="Soest", country="DE",
                 email="a@b.de", contact_person="Max Muster", phone="0123")  # fmt: skip


seller = Party(name="Dr.-Ing. Diyar Altinses", street="Teststr. 5", postcode="59494", city="Soest",
               email="d@example.com", contact_person="Dr.-Ing. Diyar Altinses")  # fmt: skip
today = date.today()

# ---------------------------------------------------------------- models
items = [LineItem("Entwicklung", 10, "Stunde", 120.0, 19), LineItem("Reise", 1, "Pauschale", 300.0, 19),
         LineItem("Option Schulung", 2, "Tag", 900.0, 19, optional=True), LineItem("Buch", 1, "Stück", 50.0, 7)]  # fmt: skip
t = compute_totals(items, 10)
check("totals: subtotal/discount/net", str(t.subtotal) == "1550.00" and str(t.discount) == "155.00" and str(t.net) == "1395.00", f"{t.subtotal}/{t.discount}/{t.net}")
check("totals: VAT groups 19 % and 7 %", len(t.vat_groups) == 2 and str(t.tax) == "259.65", str(t.tax))
check("add_months clamps month end", add_months(date(2026, 1, 31), 1) == date(2026, 2, 28))

quote = Quote(number="AN-2026-0001", issue_date=today, valid_until=today + timedelta(days=30), seller=seller,
              buyer=party("Nordlicht Robotics"), items=items, subject="Messsystem", intro="vielen Dank.",
              closing="Wir freuen uns.", payment_terms="14 Tage netto", delivery="4 Wochen", discount_pct=10,
              iban="DE02120300000000202051", status="Versendet")  # fmt: skip
check("validate_quote ok", validate_quote(quote) == [], str(validate_quote(quote)))
bad = Quote(number="X", issue_date=today, valid_until=today, seller=Party(), buyer=Party(), items=[])
check("validate_quote finds problems", len(validate_quote(bad)) >= 4)

q_pdf, q_docx = quote_pdf(quote), quote_docx(quote)
check("quote PDF", q_pdf[:4] == b"%PDF" and len(q_pdf) > 2000, f"{len(q_pdf)} bytes")
check("quote DOCX", q_docx[:2] == b"PK" and len(q_docx) > 2000, f"{len(q_docx)} bytes")

blocks = {b["title"]: b["text"] for b in DEFAULT_BLOCKS}
for kind, tpl in CONTRACT_TEMPLATES.items():
    contract = Contract(
        number="VT-2026-0001", type=kind, title=tpl["title"], start_date=today, seller=seller, buyer=party("Hanse Logistik"),
        items=items[:2] if tpl["needs_items"] else [], term_months=tpl["term"], notice_days=tpl["notice"],
        auto_renew=tpl["auto"], renew_months=tpl["renew"], billing=tpl["billing"], preamble=tpl["preamble"],
        clauses=[{"title": c, "text": blocks[c]} for c in tpl["clauses"]], quote_number="AN-2026-0001",
        payment_days=14, jurisdiction="Soest", status="Aktiv",
    )  # fmt: skip
    problems = validate_contract(contract, tpl["needs_items"])
    pdf, docx = contract_pdf(contract), contract_docx(contract)
    check(f"contract '{kind}': valid + PDF + DOCX", problems == [] and pdf[:4] == b"%PDF" and docx[:2] == b"PK", str(problems))
    html = ui.contract_preview_html(contract)
    check(f"contract '{kind}': preview HTML", "§ 1" in html and "Gerichtsstand" in html)

check("quote preview HTML", "Angebot AN-2026-0001" in ui.quote_preview_html(quote))
c1 = Contract(number="VT-1", type="Dienstleistungsvertrag", title="T", start_date=date(2025, 1, 1), seller=seller,
              buyer=party("K"), items=items[:2], term_months=12, notice_days=30, auto_renew=True, renew_months=12,
              billing="Monatlich")  # fmt: skip
check("contract: auto-renew rolls term end", c1.current_end(date(2026, 6, 1)) == date(2026, 12, 31), str(c1.current_end(date(2026, 6, 1))))
check("contract: notice deadline", c1.notice_deadline(date(2026, 6, 1)) == date(2026, 12, 1), str(c1.notice_deadline(date(2026, 6, 1))))
check("contract: annual value (12 x monthly)", str(c1.annual_value) == "18000.00", str(c1.annual_value))
json.dumps(c1.to_dict())
check("contract: JSON round trip", Contract.from_dict(c1.to_dict()).annual_value == c1.annual_value)

# ---------------------------------------------------------------- storage
store = Storage(S3Settings("", "", "", "", ""))
profile = BusinessProfile(seller=seller, jurisdiction="Soest")
store.save_profile(profile)
n1 = store.next_number("quote", "AN", today.year)
quote.number = n1
store.save_quote(quote, q_pdf, q_docx)
check("storage: quote saved + index", len(store.load_quotes()) == 1 and store.load_quote(n1).subject == "Messsystem")
check("storage: next number increments", store.next_number("quote", "AN", today.year).endswith("0002"))
store.set_quote_status(n1, "Angenommen")
check("storage: status change", store.load_quote(n1).status == "Angenommen" and store.load_quotes().iloc[0]["status"] == "Angenommen")
cnum = store.next_number("contract", "VT", today.year)
c1.number, c1.quote_number, c1.status = cnum, n1, "Aktiv"
store.save_contract(c1, contract_pdf(c1), contract_docx(c1))
check("storage: contract saved + quote linked", store.load_quote(n1).contract_number == cnum and len(store.load_contracts()) == 1)
check("storage: files retrievable", all(store.load_quote_files(n1)) and all(store.load_contract_files(cnum)))
store.save_blocks(store.load_blocks())
check("storage: blocks default + save", len(store.load_blocks()) == len(DEFAULT_BLOCKS))

# ---------------------------------------------------------------- analytics
q_idx, c_idx = store.load_quotes(), store.load_contracts()
real = build_dashboard_bundle(q_idx, c_idx)
check("analytics: real bundle serialisable", bool(json.dumps(real)))
demo_q, demo_c = demo_frames()
demo = build_dashboard_bundle(demo_q, demo_c)
k = demo["periods"]["12m"]["kpi"]
check("analytics: demo KPIs plausible", k["contracts"] > 0 and k["win_rate"] is not None and k["open_n"] >= 0, str({x: k[x] for x in ("open", "win_rate", "won", "contracts", "arr", "expiring")}))
check("analytics: demo bundle serialisable", bool(json.dumps(demo)))
empty = build_dashboard_bundle(store.load_quotes().iloc[0:0], store.load_contracts().iloc[0:0])
check("analytics: empty bundle flagged", empty["empty"] is True and bool(json.dumps(empty)))
check("analytics: pipeline bundle", len(build_pipeline_bundle(demo_q, demo_c)["quotes"]) == len(demo_q))
check("analytics: customer overview", len(customer_overview(demo_q, demo_c)) > 0 and len(customer_overview(q_idx, c_idx)) == 2)
check("analytics: counts", counts(demo_q, demo_c)["quotes"] == len(demo_q))
page = ui._embed("dashboard.html", demo)
check("embed: dashboard data injected", "__DATA__" not in page and "__MARK__" not in page)
check("embed: pipeline data injected", "__DATA__" not in ui._embed("pipeline.html", build_pipeline_bundle(demo_q, demo_c)))

# ---------------------------------------------------------------- streamlit pages (headless)
from streamlit.testing.v1 import AppTest  # noqa: E402

os.environ["AUTH_USERNAME"] = "tester"
os.environ["AUTH_PASSWORD_HASH"] = "pbkdf2_sha256$1$x$y"
# seed a few more quotes so that the lists are not trivial
for i in range(3):
    qq = Quote(number=store.next_number("quote", "AN", today.year), issue_date=today - timedelta(days=i * 20 + 3),
               valid_until=today + timedelta(days=10 - i * 20), seller=seller, buyer=party(f"Kunde {i}"),
               items=items[:2], subject=f"Projekt {i}", status=["Versendet", "Entwurf", "Abgelehnt"][i])  # fmt: skip
    store.save_quote(qq, b"%PDF", b"PK")

at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
at.session_state["auth_ts"] = time.time()
at.run()
check("app: first page renders without exception", not at.exception, "; ".join(str(e.value) for e in at.exception))
pages = ["Dashboard", "Pipeline", "Angebote", "Angebot erstellen", "Verträge", "Vertrag erstellen", "Kunden", "Textbausteine", "Einstellungen"]
for name in pages:
    at.radio(key="nav").set_value(name).run()
    check(f"page '{name}'", not at.exception, "; ".join(str(e.value) for e in at.exception))

# quote form: fill in the fields
at.radio(key="nav").set_value("Angebot erstellen").run()
at.text_input(key="q_b_name").set_value("Testkunde GmbH")
at.text_input(key="q_b_street").set_value("Weg 1")
at.text_input(key="q_b_zip").set_value("12345")
at.text_input(key="q_b_city").set_value("Berlin")
at.text_input(key="q_subject").set_value("Testprojekt")
at.run()
check("quote form: no exception after input", not at.exception, "; ".join(str(e.value) for e in at.exception))
labels = [b.label for b in at.button]
check("quote form: save button present", "Angebot speichern" in labels, str(labels))

# quote form: valid data -> click save -> stored
import pandas as pd  # noqa: E402

at.session_state["q_items_df"] = pd.DataFrame(
    [{"Beschreibung": "Messkampagne", "Menge": 5.0, "Einheit": "Tag", "Einzelpreis (netto)": 800.0, "USt": "19 %", "Optional": False}])
at.session_state["q_nonce"] = at.session_state["q_nonce"] + 1
at.text_input(key="q_b_name").set_value("Testkunde GmbH")
at.run()
n_before = len(store.load_quotes())
at.button[0].click().run()
store._index.clear()
check("quote form: save stores a new quote", len(store.load_quotes()) == n_before + 1, f"{n_before} -> {len(store.load_quotes())}")
check("quote form: PDF + DOCX stored", all(store.load_quote_files(store.load_quotes()["number"].iloc[-1])))
check("after save: navigated to 'Angebote'", at.session_state["nav"] == "Angebote" and not at.exception, "; ".join(str(e.value) for e in at.exception))

# accepted quote -> contract (prefilled from the quote)
acc = store.load_quotes()["number"].iloc[-1]
store.set_quote_status(acc, "Angenommen")
at.session_state["contract_from_quote"] = acc
at.radio(key="nav").set_value("Vertrag erstellen").run()
check("contract form: prefilled from quote", at.session_state["c_quote"] == acc and at.session_state["c_b_name"] == "Testkunde GmbH", str(at.session_state["c_title"]))
n_c = len(store.load_contracts())
at.button[0].click().run()
store._index.clear()
check("contract form: save stores a new contract", len(store.load_contracts()) == n_c + 1, f"{n_c} -> {len(store.load_contracts())}")
check("contract linked back to the quote", store.load_quote(acc).contract_number != "")

# edit + duplicate flows
at.session_state["edit_quote"] = acc
at.radio(key="nav").set_value("Angebot erstellen").run()
check("edit quote flow", not at.exception and at.session_state["q_subject"] == "Testprojekt", "; ".join(str(e.value) for e in at.exception))
at.session_state["edit_contract"] = store.load_contracts()["number"].iloc[-1]
at.radio(key="nav").set_value("Vertrag erstellen").run()
check("edit contract flow", not at.exception, "; ".join(str(e.value) for e in at.exception))

print("\n%d / %d checks passed" % (sum(OK), len(OK)))
sys.exit(0 if all(OK) else 1)
