"""Styling and HTML renderers (theme, hero banners, brand, dashboard, previews)."""

from __future__ import annotations

import base64
import json
from datetime import date
from html import escape
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from invoicer import __version__
from invoicer.analytics import OVERDUE, with_effective_status
from invoicer.models import COUNTRIES, Invoice, fmt_date, fmt_money

ASSETS = Path(__file__).parent / "assets"
BRAND = "NoMoreManual"
CLAIM = "Nie wieder manuell Rechnungen tippen."

STATE_COLORS = {
    "Entwurf": "#94a3b8",
    "Versendet": "#6366f1",
    "Bezahlt": "#10b981",
    "Storniert": "#64748b",
    OVERDUE: "#f43f5e",
}

# 24x24 stroke icons (inner SVG markup)
ICONS = {
    "dashboard": '<rect x="3" y="3" width="7" height="9" rx="1.8"/><rect x="14" y="3" width="7" height="5" rx="1.8"/><rect x="14" y="12" width="7" height="9" rx="1.8"/><rect x="3" y="16" width="7" height="5" rx="1.8"/>',
    "list": '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2z"/><path d="M9 8h6M9 12h6"/>',
    "edit": '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
    "users": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c0-3.6 2.9-6 6.5-6s6.5 2.4 6.5 6"/><circle cx="17.5" cy="9" r="2.5"/><path d="M17 14c3 0 4.8 2 4.8 5"/>',
    "settings": '<path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>',
    "bolt": '<path d="M13 2L4 14h6l-1 8 9-12h-6z"/>',
    "euro": '<path d="M18 6.5A7 7 0 1 0 18 17.5"/><path d="M4 10h9M4 14h9"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "alert": '<path d="M12 3l10 18H2z"/><path d="M12 10v4M12 17.5v.01"/>',
    "check": '<circle cx="12" cy="12" r="9"/><path d="M8 12.5l2.8 2.8L16 9.5"/>',
    "doc": '<path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5M10 13h6M10 17h6"/>',
    "shield": '<path d="M12 3l8 3v6c0 4.5-3.4 8-8 9-4.6-1-8-4.5-8-9V6z"/><path d="M8.5 12l2.5 2.5 4.5-5"/>',
    "lock": '<rect x="5" y="11" width="14" height="10" rx="2.5"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
}


def asset(name: str) -> str:
    """Read a text asset next to this module.

    Parameters
    ----------
    name : str
        File name inside ``invoicer/assets``.

    Returns
    -------
    str
        File content.
    """
    return (ASSETS / name).read_text(encoding="utf-8")


def icon(name: str) -> str:
    """Return an icon element (drawn with a CSS mask, because ``st.html`` removes inline SVG)."""
    return f'<i class="ico ico-{name}" aria-hidden="true"></i>'


# --------------------------------------------------------------------------- brand
LOGO_BASE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
    '<stop offset="0" stop-color="#4f46e5"/><stop offset=".6" stop-color="#2563eb"/><stop offset="1" stop-color="#06b6d4"/></linearGradient></defs>'
    '<rect width="48" height="48" rx="14" fill="url(#g)"/>'
    '<path d="M17.5 24.8l4.6 4.6 8.6-9.8" fill="none" stroke="#fff" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"/></svg>'
)
LOGO_ORBIT = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48"><path d="M24 11A13 13 0 1 1 12.74 17.5" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round"/>'
    '<path d="M14.49 14.47L15.45 20.8L8.53 16.8Z" fill="#fff"/></svg>'
)


def _data_uri(svg: str) -> str:
    """Encode an SVG document as a CSS ``url()`` value."""
    return 'url("data:image/svg+xml;base64,' + base64.b64encode(svg.encode()).decode() + '")'


def _generated_css() -> str:
    """CSS variables for the logo and one mask rule per icon.

    ``st.html`` strips inline ``<svg>`` elements, so the logo and all icons are
    delivered as data-URI backgrounds / masks.
    """
    rules = [f":root{{--logo-base:{_data_uri(LOGO_BASE)};--logo-orbit:{_data_uri(LOGO_ORBIT)}}}"]
    for name, inner in ICONS.items():
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#000" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round">{inner}</svg>'
        )
        rules.append(f".ico-{name}{{--m:{_data_uri(svg)}}}")
    return "\n".join(rules)


def logo_svg() -> str:
    """Return the mark as inline SVG for use inside iframes (where SVG is allowed)."""
    return LOGO_BASE.replace('id="g"', 'id="nmmg"').replace("url(#g)", "url(#nmmg)").replace("</svg>", LOGO_ORBIT.split(">", 1)[1])


def logo_mark() -> str:
    """Return the NoMoreManual mark (check inside a loop = automation)."""
    return '<span class="nmm-mark" aria-hidden="true"></span>'


def logo(size: int = 38, dark: bool = False, sub: str = "", word_size: int = 19) -> str:
    """Return the clickable brand (mark + wordmark).

    Parameters
    ----------
    size : int, optional
        Edge length of the mark in pixels.
    dark : bool, optional
        Use light text for dark backgrounds.
    sub : str, optional
        Small line below the wordmark.
    word_size : int, optional
        Font size of the wordmark in pixels.
    """
    small = f"<small>{escape(sub)}</small>" if sub else ""
    return (
        f'<span class="nmm-logo{" dark" if dark else ""}" title="{BRAND}" style="--s:{size}px;--fs:{word_size}px">'
        f'{logo_mark()}<span class="nmm-word">No<span style="font-weight:600;opacity:.8">More</span><i>Manual</i>{small}</span></span>'
    )


def inject_css() -> None:
    """Inject the global stylesheet (does not take space on the page)."""
    # theme.css first: an @import rule is only valid at the very top of a stylesheet
    st.html(f"<style>{asset('theme.css')}\n{_generated_css()}</style>")


def install_runtime() -> None:
    """Add the top-right brand pill and the page-effects / easter-egg script.

    Call it at the same place on every run. The script guards itself against
    being installed twice, and the helper container is hidden by the theme.

    Note
    ----
    ``st.html`` drops a whole script that contains HTML-looking text such as
    ``<b class=...>``, even inside a comment. Keep the ``.js`` files free of it.
    """
    with st.container(key="nmm_pill"):
        st.html(
            f'<div class="nmm-pill">{logo(28, word_size=14)}<span class="tag">Invoicer</span></div>'
        )
    with st.container(key="nmm_rt"):
        st.html(f"<script>{asset('fx.js')}\n{asset('egg.js')}</script>", unsafe_allow_javascript=True)


# --------------------------------------------------------------------------- layout blocks
def hero(title: str, subtitle: str = "", icon_name: str = "dashboard", chips: list[tuple[str, str]] | None = None) -> None:
    """Render the animated banner at the top of a page.

    Parameters
    ----------
    title : str
        Headline.
    subtitle : str, optional
        Line below the headline.
    icon_name : str, optional
        Key of :data:`ICONS`.
    chips : list of (value, label), optional
        Small facts shown on the right.
    """
    chip_html = "".join(
        f'<span class="chip"><b>{escape(v)}</b>{escape(lab)}</span>' for v, lab in (chips or [])
    )
    sub = f"<p>{escape(subtitle)}</p>" if subtitle else ""
    st.html(
        '<div class="hero"><i class="b b1"></i><i class="b b2"></i><i class="b b3"></i><div class="grid"></div>'
        f'<div class="hero-in"><div class="hero-ico">{icon(icon_name)}</div><div class="hero-txt">'
        f'<div class="kick"><span class="dot"></span>{BRAND} · Invoicer</div><h1>{escape(title)}</h1>{sub}</div>'
        f'<div class="hero-chips">{chip_html}</div></div></div>'
    )


def page_header(title: str, subtitle: str = "") -> None:
    """Backward compatible alias of :func:`hero`."""
    hero(title, subtitle)


def kpi_card(icon_name: str, label: str, value: float, fmt: str, sub: str = "", color: str = "#4f46e5", i: int = 0) -> str:
    """Return one KPI tile whose number counts up.

    Parameters
    ----------
    icon_name : str
        Key of :data:`ICONS`.
    label : str
        Caption.
    value : float
        Number to show.
    fmt : {"eur", "int", "dec", "pct"}
        Number format used by the count-up script.
    sub : str, optional
        Small line below the number.
    color : str, optional
        Accent colour.
    i : int, optional
        Position for the staggered entrance.
    """
    shown = {
        "eur": fmt_money(value),
        "int": f"{value:,.0f}".replace(",", "."),
        "dec": f"{value:,.1f}".replace(",", "X").replace(".", ",").replace("X", "."),
        "pct": f"{value:,.1f} %".replace(".", ","),
    }[fmt]
    return (
        f'<div class="kpi fx" style="--c:{color};--i:{i}"><div class="ic">{icon(icon_name)}</div><span class="l">{escape(label)}</span>'
        f'<b class="v cnt" data-to="{value}" data-fmt="{fmt}">{shown}</b><small class="s">{escape(sub)}</small></div>'
    )


def kpis(cards: list[str]) -> None:
    """Render a row of :func:`kpi_card` tiles."""
    st.html(f'<div class="kpis">{"".join(cards)}</div>')


def strip(items: list[tuple[str, str]]) -> None:
    """Render a compact row of ``(label, value)`` facts."""
    st.html(
        '<div class="strip">'
        + "".join(f'<div class="s fx" style="--i:{i}"><span>{escape(a)}</span><b>{escape(b)}</b></div>' for i, (a, b) in enumerate(items))
        + "</div>"
    )


def badge(state: str) -> str:
    """Return a coloured status badge."""
    return f'<span class="badge" style="--c:{STATE_COLORS.get(state, "#64748b")}">{escape(state)}</span>'


def empty_state(title: str, text: str, glyph: str = "🧾") -> None:
    """Render a friendly empty state."""
    st.html(f'<div class="card empty"><span class="big">{glyph}</span><b>{escape(title)}</b>{escape(text)}</div>')


def footer() -> None:
    """Render the brand strip at the end of every page."""
    st.html(
        f'<div class="nmm-footer"><span class="claim">{logo(22, word_size=14)}<span>{escape(CLAIM)}</span></span>'
        f'<span>Invoicer <b>v{__version__}</b> · ZUGFeRD &amp; XRechnung · entwickelt von <b>Dr.-Ing. Diyar Altinses</b></span></div>'
    )


# --------------------------------------------------------------------------- sidebar
def sidebar_brand() -> None:
    """Render the logo block at the top of the sidebar."""
    st.html(
        f'<div class="nmm-side-brand">{logo(42, dark=True, sub="Invoicer", word_size=21)}</div>'
        '<div class="nmm-nav-label">Navigation</div>'
    )


def sidebar_status(frame: pd.DataFrame, backend: str) -> None:
    """Render live counters below the navigation.

    Parameters
    ----------
    frame : pandas.DataFrame
        Invoice index.
    backend : str
        Name of the storage backend.
    """
    if frame.empty:
        counts: dict[str, int] = {}
    else:
        counts = with_effective_status(frame, date.today())["state"].value_counts().to_dict()
    rows = [("Versendet", "Offen", "#6366f1"), (OVERDUE, "Überfällig", "#f43f5e"), ("Entwurf", "Entwürfe", "#94a3b8"), ("Bezahlt", "Bezahlt", "#10b981")]
    body = "".join(
        f'<div class="r"><span><i class="d" style="--c:{c}"></i>{lab}</span><b>{int(counts.get(key, 0))}</b></div>'
        for key, lab, c in rows
    )
    st.html(
        f'<div class="nmm-side-card"><div class="t">Live</div>{body}</div>'
        f'<div class="nmm-side-foot">Speicher: <b>{escape(backend)}</b><br>Automatisiert mit <b>{BRAND}</b></div>'
    )


# --------------------------------------------------------------------------- dashboard
def render_dashboard(bundle: dict[str, Any], height: int | str = "content") -> None:
    """Embed the interactive dashboard.

    Parameters
    ----------
    bundle : dict
        Output of :func:`invoicer.analytics.build_dashboard_bundle`.
    height : int or "content", optional
        Frame height in pixels, or ``"content"`` to fit the page.
    """
    data = json.dumps(bundle, ensure_ascii=False).replace("</", "<\\/").replace("<!--", "<\\!--")
    page = asset("dashboard.html").replace("__MARK__", logo_svg()).replace("__DATA__", data)
    st.iframe(page, width="stretch", height=height)


# --------------------------------------------------------------------------- invoice widgets
def stepper_html(status: str) -> str:
    """Return the status timeline of an invoice."""
    if status == "Storniert":
        steps = [("Entwurf", True, False), ("Versendet", True, False), ("Storniert", True, True)]
        cur = 2
    else:
        order = ["Entwurf", "Versendet", "Bezahlt"]
        cur = order.index(status) if status in order else 0
        steps = [(s, i <= cur, False) for i, s in enumerate(order)]
    out = []
    for i, (name, on, bad) in enumerate(steps):
        if i:
            out.append(f'<div class="ln{" on" if on else ""}"></div>')
        cls = "st" + (" on" if on else "") + (" bad" if bad else "") + (" cur" if i == cur else "")
        out.append(f'<div class="{cls}"><i>{"✓" if on and i < cur else ("✕" if bad else i + 1)}</i>{name}</div>')
    return f'<div class="stepper">{"".join(out)}</div>'


def invoice_header_html(invoice: Invoice, state: str, today: date | None = None) -> str:
    """Return the summary card shown next to the invoice preview."""
    today = today or date.today()
    days = (invoice.due_date - today).days
    if invoice.status == "Bezahlt":
        due = '<span class="due ok">✓ Bezahlt</span>'
    elif invoice.status in ("Entwurf", "Storniert"):
        due = f'<span class="due">Fällig am {fmt_date(invoice.due_date)}</span>'
    elif days < 0:
        due = f'<span class="due late">⚠ {-days} Tage überfällig</span>'
    elif days == 0:
        due = '<span class="due late">Heute fällig</span>'
    else:
        due = f'<span class="due">Fällig in {days} Tagen · {fmt_date(invoice.due_date)}</span>'
    return (
        '<div class="inv-head"><div><div class="no">'
        f'{escape(invoice.number)}</div><div class="by">{escape(invoice.buyer.name)}</div></div>{badge(state)}</div>'
        f'<div class="inv-amt cnt" data-to="{float(invoice.totals.gross)}" data-fmt="eur">{fmt_money(invoice.totals.gross, invoice.currency)}</div>'
        f'<div class="by" style="color:var(--muted);font-size:12.5px">Netto {fmt_money(invoice.totals.net, invoice.currency)} · {invoice.format.upper()}</div>'
        f'{stepper_html(invoice.status)}{due}'
    )


def ring_html(percent: int, title: str, text: str) -> str:
    """Return a progress ring with a caption."""
    color = "#10b981" if percent >= 100 else ("#4f46e5" if percent >= 50 else "#f59e0b")
    return (
        f'<div class="ringbox"><div class="ring" style="--p:{percent};--c:{color}"><b>{percent}%</b></div>'
        f'<div class="tx"><b>{escape(title)}</b><span>{escape(text)}</span></div></div>'
    )


def checks_html(items: list[tuple[str, bool]]) -> str:
    """Return a checklist of ``(label, ok)`` pairs."""
    lis = "".join(
        f'<li class="{"" if ok else "no"}" style="--i:{i}"><i>{"✓" if ok else "!"}</i>{escape(label)}</li>'
        for i, (label, ok) in enumerate(items)
    )
    return f'<ul class="checks">{lis}</ul>'


def totals_html(net: str, tax: str, gross: str) -> str:
    """Return the live totals panel.

    Parameters
    ----------
    net, tax, gross : str
        Preformatted amounts.

    Returns
    -------
    str
        HTML fragment.
    """
    return (
        '<div class="totals"><div class="row"><span>Netto</span><b>' + net + "</b></div>"
        '<div class="row"><span>Umsatzsteuer</span><b>' + tax + "</b></div>"
        '<div class="row grand"><span>Gesamtbetrag</span><b>' + gross + "</b></div></div>"
    )


def customer_cards_html(rows: pd.DataFrame) -> str:
    """Return the customer card grid.

    Parameters
    ----------
    rows : pandas.DataFrame
        Output of :func:`invoicer.analytics.customer_overview`.
    """
    palette = [("#4f46e5", "#0ea5e9"), ("#0ea5e9", "#14b8a6"), ("#8b5cf6", "#ec4899"), ("#f59e0b", "#f43f5e"), ("#14b8a6", "#22c55e"), ("#2563eb", "#8b5cf6")]
    top = float(rows["revenue"].max()) if len(rows) else 0.0
    cards = []
    for i, r in enumerate(rows.itertuples()):
        a, b = palette[sum(map(ord, str(r.buyer))) % len(palette)]
        initials = "".join(w[0] for w in str(r.buyer).split()[:2]).upper() or "?"
        share = (r.revenue / top * 100) if top else 0
        last = fmt_date(date.fromisoformat(r.last)) if r.last else "–"
        cards.append(
            f'<div class="cust fx" style="--a:{a};--b:{b};--i:{i}"><div class="top"><div class="av">{escape(initials)}</div>'
            f'<div><div class="nm">{escape(str(r.buyer))}</div><div class="ct">{r.invoices} Rechnungen · zuletzt {last}</div></div></div>'
            f'<div class="bar"><i style="width:{share:.0f}%"></i></div>'
            f'<div class="nums"><div><b>{fmt_money(r.revenue)}</b>Umsatz (netto)</div><div style="text-align:right"><b>{fmt_money(r.open)}</b>offen</div></div></div>'
        )
    return f'<div class="cgrid">{"".join(cards)}</div>'


def invoice_preview_html(invoice: Invoice) -> str:
    """Build a paper-style HTML preview of an invoice.

    Parameters
    ----------
    invoice : Invoice
        Invoice to display.

    Returns
    -------
    str
        Complete HTML document for :func:`streamlit.iframe`.
    """
    e, cur, t = escape, invoice.currency, invoice.totals
    s, b = invoice.seller, invoice.buyer
    rows = "".join(
        f"<tr><td>{i}</td><td>{e(it.description)}</td><td class='r'>{it.quantity:g}</td>"
        f"<td class='r'>{fmt_money(it.unit_price, cur)}</td><td class='r'>{it.vat_rate:g} %</td>"
        f"<td class='r'>{fmt_money(it.net, cur)}</td></tr>"
        for i, it in enumerate(invoice.items, start=1)
    )
    vat = "".join(
        f"<tr><td>USt {float(r):g} % auf {fmt_money(base, cur)}</td><td class='r'>{fmt_money(tx, cur)}</td></tr>"
        for r, (base, tx) in t.vat_groups.items()
    )
    stamp = {"Bezahlt": ("BEZAHLT", "#10b981"), "Storniert": ("STORNIERT", "#64748b"), "Entwurf": ("ENTWURF", "#94a3b8")}.get(invoice.status)
    if invoice.status == "Versendet" and invoice.due_date < date.today():
        stamp = ("ÜBERFÄLLIG", "#f43f5e")
    stamp_html = f'<div class="stamp" style="--c:{stamp[1]}">{stamp[0]}</div>' if stamp else ""
    return f"""<!doctype html><meta charset="utf-8"><style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
body{{margin:0;font-family:Inter,Helvetica,Arial,sans-serif;background:transparent;perspective:1400px}}
.paper{{position:relative;background:#fff;color:#161a2e;margin:8px auto 14px;padding:46px 50px 40px;max-width:760px;border-radius:8px;
box-shadow:0 1px 2px rgba(15,23,42,.08),0 30px 60px -26px rgba(30,41,120,.55);font-size:13px;animation:up .8s cubic-bezier(.2,.8,.2,1) both;transform-origin:top;transition:transform .4s}}
.paper:hover{{transform:rotateX(1.2deg) translateY(-3px)}}
@keyframes up{{from{{opacity:0;transform:translateY(26px) rotateX(8deg)}}to{{opacity:1;transform:none}}}}
.from{{font-size:10px;color:#6a7090;margin-bottom:18px}}h1{{font-size:24px;margin:28px 0 12px;letter-spacing:-.02em}}
.meta{{display:grid;grid-template-columns:repeat(4,auto);gap:4px 18px;font-size:12px;margin-bottom:22px}}.meta span{{color:#6a7090}}
table{{width:100%;border-collapse:collapse}}th{{background:#0b1b3a;color:#fff;text-align:left;padding:8px 7px;font-size:12px}}
th:first-child{{border-radius:6px 0 0 6px}}th:last-child{{border-radius:0 6px 6px 0}}
td{{padding:9px 7px;border-bottom:1px solid #e8ebf5;vertical-align:top}}tbody tr{{animation:in .5s both}}.r{{text-align:right}}th.r{{text-align:right}}
.sum{{width:55%;margin:14px 0 0 auto}}.sum td{{border:0;padding:3px 7px}}
.sum tr:last-child td{{border-top:2px solid #0b1b3a;font-weight:700;font-size:15px;padding-top:8px}}
.foot{{margin-top:26px;font-size:11px;color:#6a7090;line-height:1.6}}
.brand{{margin-top:18px;padding-top:10px;border-top:1px dashed #e1e6f3;font-size:10px;color:#a0a8c4;text-align:center;letter-spacing:.04em}}
.stamp{{position:absolute;right:46px;top:120px;transform:rotate(-12deg) scale(1);border:3px solid var(--c);color:var(--c);font-weight:800;letter-spacing:.14em;padding:6px 16px;border-radius:10px;font-size:18px;opacity:.78;animation:stamp .6s .5s cubic-bezier(.2,1.6,.4,1) both}}
@keyframes stamp{{from{{opacity:0;transform:rotate(-12deg) scale(2.4)}}to{{opacity:.78;transform:rotate(-12deg) scale(1)}}}}
@keyframes in{{from{{opacity:0;transform:translateX(-10px)}}to{{opacity:1;transform:none}}}}
</style><div class="paper">{stamp_html}
<div class="from">{e(s.name)} · {e(s.street)} · {e(s.postcode)} {e(s.city)}</div>
<div>{e(b.name)}<br>{e(b.street)}<br>{e(b.postcode)} {e(b.city)}<br>{e(COUNTRIES.get(b.country, b.country))}</div>
<h1>Rechnung {e(invoice.number)}</h1>
<div class="meta"><span>Datum</span><b>{fmt_date(invoice.issue_date)}</b><span>Leistung</span><b>{fmt_date(invoice.service_date)}</b>
<span>Fällig</span><b>{fmt_date(invoice.due_date)}</b><span>Bestellnr.</span><b>{e(invoice.order_reference or "–")}</b></div>
<table><thead><tr><th>Pos.</th><th>Beschreibung</th><th class="r">Menge</th><th class="r">Einzelpreis</th><th class="r">USt</th><th class="r">Netto</th></tr></thead><tbody>{rows}</tbody></table>
<table class="sum"><tr><td>Netto</td><td class="r">{fmt_money(t.net, cur)}</td></tr>{vat}
<tr><td>Gesamtbetrag</td><td class="r">{fmt_money(t.gross, cur)}</td></tr></table>
<div class="foot">Zahlbar bis {fmt_date(invoice.due_date)} · IBAN {e(invoice.iban)}<br>{e(invoice.notes)}</div>
<div class="brand">Vorschau · erzeugt mit NoMoreManual Invoicer</div>
</div>"""


def render_preview(invoice: Invoice, height: int | str = "content") -> None:
    """Show the invoice preview inside the page.

    Parameters
    ----------
    invoice : Invoice
        Invoice to display.
    height : int or "content", optional
        Frame height in pixels, or ``"content"`` to fit the paper.
    """
    st.iframe(invoice_preview_html(invoice), width="stretch", height=height)
