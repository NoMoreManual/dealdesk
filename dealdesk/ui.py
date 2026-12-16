"""Styling and HTML renderers (theme, hero banners, brand, dashboard, pipeline, previews)."""

from __future__ import annotations

import base64
import json
from datetime import date
from html import escape
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from dealdesk import __version__
from dealdesk.documents import contract_sections, roles
from dealdesk.models import (
    COUNTRIES,
    EXPIRED,
    EXPIRING,
    Contract,
    Quote,
    fmt_date,
    fmt_money,
)

ASSETS = Path(__file__).parent / "assets"
BRAND = "NoMoreManual"
CLAIM = "Nie wieder manuell Angebote und Verträge tippen."

STATE_COLORS = {
    # quotes
    "Entwurf": "#94a3b8", "Versendet": "#6366f1", "Angenommen": "#10b981",
    "Abgelehnt": "#f43f5e", EXPIRED: "#f59e0b",
    # contracts
    "Unterschrift offen": "#6366f1", "Aktiv": "#10b981", EXPIRING: "#f59e0b",
    "Gekündigt": "#f43f5e", "Beendet": "#64748b",
}  # fmt: skip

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
    "quote": '<path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5"/><path d="M10 12h3M10 15.5h6M10 19h4"/>',
    "contract": '<path d="M7 3h10v18H7z"/><path d="M10 7.5h4M10 11h4"/><path d="M10 16l1.6 1.6L15 14"/>',
    "pipeline": '<rect x="3" y="4" width="5" height="16" rx="1.6"/><rect x="9.5" y="4" width="5" height="10" rx="1.6"/><rect x="16" y="4" width="5" height="13" rx="1.6"/>',
    "blocks": '<rect x="3" y="3" width="8" height="8" rx="2"/><rect x="13" y="3" width="8" height="8" rx="2"/><rect x="3" y="13" width="8" height="8" rx="2"/><path d="M17 14v6M14 17h6"/>',
    "calendar": '<rect x="3" y="5" width="18" height="16" rx="2.5"/><path d="M8 3v4M16 3v4M3 10h18"/>',
    "target": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>',
    "trend": '<path d="M3 17l6-6 4 4 8-8"/><path d="M15 7h6v6"/>',
}  # fmt: skip


def asset(name: str) -> str:
    """Read a text asset from ``dealdesk/assets``."""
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
    """CSS variables for the logo and one mask rule per icon."""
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
    return (LOGO_BASE.replace('id="g"', 'id="nmmg"').replace("url(#g)", "url(#nmmg)")
            .replace("</svg>", LOGO_ORBIT.split(">", 1)[1]))  # fmt: skip


def logo_mark() -> str:
    """Return the NoMoreManual mark (check inside a loop = automation)."""
    return '<span class="nmm-mark" aria-hidden="true"></span>'


def logo(size: int = 38, dark: bool = False, sub: str = "", word_size: int = 19) -> str:
    """Return the clickable brand (mark + wordmark)."""
    small = f"<small>{escape(sub)}</small>" if sub else ""
    return (
        f'<span class="nmm-logo{" dark" if dark else ""}" title="{BRAND}" style="--s:{size}px;--fs:{word_size}px">'
        f'{logo_mark()}<span class="nmm-word">No<span style="font-weight:600;opacity:.8">More</span><i>Manual</i>{small}</span></span>'
    )


def inject_css() -> None:
    """Inject the global stylesheet (does not take space on the page)."""
    st.html(f"<style>{asset('theme.css')}\n{_generated_css()}</style>")


def install_runtime() -> None:
    """Add the top-right brand pill and the page-effects / easter-egg script.

    Note
    ----
    ``st.html`` drops a whole script that contains HTML-looking text, even inside a
    comment. Keep the ``.js`` files free of it.
    """
    with st.container(key="nmm_pill"):
        st.html(f'<div class="nmm-pill">{logo(28, word_size=14)}<span class="tag">Dealdesk</span></div>')
    with st.container(key="nmm_rt"):
        st.html(f"<script>{asset('fx.js')}\n{asset('egg.js')}</script>", unsafe_allow_javascript=True)


# --------------------------------------------------------------------------- layout blocks
def hero(title: str, subtitle: str = "", icon_name: str = "dashboard", chips: list[tuple[str, str]] | None = None) -> None:
    """Render the animated banner at the top of a page."""
    chip_html = "".join(f'<span class="chip"><b>{escape(v)}</b>{escape(lab)}</span>' for v, lab in (chips or []))
    sub = f"<p>{escape(subtitle)}</p>" if subtitle else ""
    st.html(
        '<div class="hero"><i class="b b1"></i><i class="b b2"></i><i class="b b3"></i><div class="grid"></div>'
        f'<div class="hero-in"><div class="hero-ico">{icon(icon_name)}</div><div class="hero-txt">'
        f'<div class="kick"><span class="dot"></span>{BRAND} · Dealdesk</div><h1>{escape(title)}</h1>{sub}</div>'
        f'<div class="hero-chips">{chip_html}</div></div></div>'
    )


def kpi_card(icon_name: str, label: str, value: float, fmt: str, sub: str = "", color: str = "#4f46e5", i: int = 0) -> str:
    """Return one KPI tile whose number counts up (``fmt``: eur, int, dec, pct)."""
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


def empty_state(title: str, text: str, glyph: str = "📄") -> None:
    """Render a friendly empty state."""
    st.html(f'<div class="card empty"><span class="big">{glyph}</span><b>{escape(title)}</b>{escape(text)}</div>')


def footer() -> None:
    """Render the brand strip at the end of every page."""
    st.html(
        f'<div class="nmm-footer"><span class="claim">{logo(22, word_size=14)}<span>{escape(CLAIM)}</span></span>'
        f'<span>Dealdesk <b>v{__version__}</b> · Angebote, Verträge &amp; Pipeline · entwickelt von <b>Dr.-Ing. Diyar Altinses</b></span></div>'
    )


# --------------------------------------------------------------------------- sidebar
def sidebar_brand() -> None:
    """Render the logo block at the top of the sidebar."""
    st.html(
        f'<div class="nmm-side-brand">{logo(42, dark=True, sub="Dealdesk", word_size=21)}</div>'
        '<div class="nmm-nav-label">Navigation</div>'
    )


def sidebar_status(counts: dict[str, int], backend: str) -> None:
    """Render live counters below the navigation."""
    rows = [
        ("open", "Offene Angebote", "#6366f1"), ("won", "Angenommen", "#10b981"),
        ("active", "Aktive Verträge", "#14b8a6"), ("expiring", "Läuft aus", "#f59e0b"),
        ("draft", "Entwürfe", "#94a3b8"),
    ]  # fmt: skip
    body = "".join(
        f'<div class="r"><span><i class="d" style="--c:{c}"></i>{lab}</span><b>{int(counts.get(key, 0))}</b></div>'
        for key, lab, c in rows
    )
    st.html(
        f'<div class="nmm-side-card"><div class="t">Live</div>{body}</div>'
        f'<div class="nmm-side-foot">Speicher: <b>{escape(backend)}</b><br>Automatisiert mit <b>{BRAND}</b></div>'
    )


# --------------------------------------------------------------------------- embedded pages
def _embed(name: str, bundle: dict[str, Any]) -> str:
    data = json.dumps(bundle, ensure_ascii=False).replace("</", "<\\/").replace("<!--", "<\\!--")
    return asset(name).replace("__MARK__", logo_svg()).replace("__DATA__", data)


def render_dashboard(bundle: dict[str, Any], height: int | str = "content") -> None:
    """Embed the interactive dashboard."""
    st.iframe(_embed("dashboard.html", bundle), width="stretch", height=height)


def render_pipeline(bundle: dict[str, Any], height: int | str = "content") -> None:
    """Embed the interactive pipeline board."""
    st.iframe(_embed("pipeline.html", bundle), width="stretch", height=height)


# --------------------------------------------------------------------------- detail widgets
def stepper_html(steps: list[str], current: int, bad: bool = False) -> str:
    """Return a status timeline. The last step is drawn red if ``bad`` is set."""
    out = []
    for i, name in enumerate(steps):
        on = i <= current
        if i:
            out.append(f'<div class="ln{" on" if on else ""}"></div>')
        is_bad = bad and i == len(steps) - 1 and on
        cls = "st" + (" on" if on else "") + (" bad" if is_bad else "") + (" cur" if i == current else "")
        mark = "✕" if is_bad else ("✓" if on and i < current else i + 1)
        out.append(f'<div class="{cls}"><i>{mark}</i>{escape(name)}</div>')
    return f'<div class="stepper">{"".join(out)}</div>'


def quote_stepper(status: str) -> str:
    """Timeline of a quote."""
    if status == "Abgelehnt":
        return stepper_html(["Entwurf", "Versendet", "Abgelehnt"], 2, bad=True)
    order = ["Entwurf", "Versendet", "Angenommen"]
    return stepper_html(order, order.index(status) if status in order else 1)


def contract_stepper(status: str) -> str:
    """Timeline of a contract."""
    if status == "Gekündigt":
        return stepper_html(["Entwurf", "Unterschrift offen", "Aktiv", "Gekündigt"], 3, bad=True)
    order = ["Entwurf", "Unterschrift offen", "Aktiv", "Beendet"]
    return stepper_html(order, order.index(status) if status in order else 0)


def quote_header_html(q: Quote, state: str, today: date | None = None) -> str:
    """Return the summary card shown next to the quote preview."""
    today = today or date.today()
    days = (q.valid_until - today).days
    if q.status == "Angenommen":
        due = '<span class="due ok">✓ Angenommen</span>'
    elif q.status == "Abgelehnt":
        due = '<span class="due late">Abgelehnt</span>'
    elif q.status == "Entwurf":
        due = f'<span class="due">Gültig bis {fmt_date(q.valid_until)}</span>'
    elif days < 0:
        due = f'<span class="due late">⚠ seit {-days} Tagen abgelaufen</span>'
    elif days == 0:
        due = '<span class="due late">Läuft heute ab</span>'
    else:
        due = f'<span class="due">Gültig noch {days} Tage · bis {fmt_date(q.valid_until)}</span>'
    contract = f'<span class="due ok" style="margin-left:.4rem">→ Vertrag {escape(q.contract_number)}</span>' if q.contract_number else ""
    t = q.totals
    return (
        f'<div class="inv-head"><div><div class="no">{escape(q.number)}</div><div class="by">{escape(q.buyer.name)}</div></div>{badge(state)}</div>'
        f'<div class="inv-amt cnt" data-to="{float(t.net)}" data-fmt="eur">{fmt_money(t.net, q.currency)}</div>'
        f'<div class="by" style="color:var(--muted);font-size:12.5px">Netto · Brutto {fmt_money(t.gross, q.currency)}</div>'
        f'{quote_stepper(q.status)}{due}{contract}'
    )


def term_bar_html(start: date, end: date | None, notice: date | None, today: date, auto: bool) -> str:
    """Return the animated term bar (progress through the current term, notice marker)."""
    if end is None:
        return '<div class="term"><div class="tr"><i class="fill" style="width:100%"></i></div><div class="lb"><span>Start ' + fmt_date(start) + "</span><span>unbefristet ∞</span></div></div>"
    span = max(1, (end - start).days)
    pos = min(100, max(0, (today - start).days / span * 100))
    mark = ""
    if notice and notice >= start:
        np_ = min(100, max(0, (notice - start).days / span * 100))
        mark = f'<i class="mk notice" style="left:{np_:.1f}%" title="Kündigung bis {fmt_date(notice)}"></i>'
    left = (end - today).days
    chip = (f"Endet in {left} Tagen" if left >= 0 else f"Vor {-left} Tagen beendet") + (" · verlängert sich automatisch" if auto and left >= 0 else "")
    return (
        f'<div class="term"><div class="tr"><i class="fill" style="width:{pos:.1f}%"></i>{mark}<i class="mk now" style="left:{pos:.1f}%"></i></div>'
        f'<div class="lb"><span>{fmt_date(start)}</span><span>{fmt_date(end)}</span></div>'
        f'<div class="due{" late" if 0 <= left <= 30 else ""}" style="margin-top:.5rem">{escape(chip)}</div>'
        + (f'<div class="due" style="margin-top:.4rem">Kündigung bis {fmt_date(notice)}</div>' if notice else "")
        + "</div>"
    )


def contract_header_html(c: Contract, state: str, today: date | None = None) -> str:
    """Return the summary card shown next to the contract preview."""
    today = today or date.today()
    end, notice = c.current_end(today), c.notice_deadline(today)
    return (
        f'<div class="inv-head"><div><div class="no">{escape(c.number)}</div><div class="by">{escape(c.buyer.name)}</div></div>{badge(state)}</div>'
        f'<div class="inv-amt cnt" data-to="{float(c.annual_value)}" data-fmt="eur">{fmt_money(c.annual_value, c.currency)}</div>'
        f'<div class="by" style="color:var(--muted);font-size:12.5px">netto pro Jahr · {escape(c.type)}</div>'
        f'{contract_stepper(c.status)}{term_bar_html(c.start_date, end, notice, today, c.auto_renew)}'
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


def totals_html(rows: list[tuple[str, str]], grand: tuple[str, str]) -> str:
    """Return the live totals panel from ``(label, value)`` rows plus a highlighted grand total."""
    body = "".join(f'<div class="row"><span>{escape(a)}</span><b>{escape(b)}</b></div>' for a, b in rows)
    return f'<div class="totals">{body}<div class="row grand"><span>{escape(grand[0])}</span><b>{escape(grand[1])}</b></div></div>'


def customer_cards_html(rows: pd.DataFrame) -> str:
    """Return the customer card grid."""
    palette = [("#4f46e5", "#0ea5e9"), ("#0ea5e9", "#14b8a6"), ("#8b5cf6", "#ec4899"), ("#f59e0b", "#f43f5e"), ("#14b8a6", "#22c55e"), ("#2563eb", "#8b5cf6")]
    top = float(rows["volume"].max()) if len(rows) else 0.0
    cards = []
    for i, r in enumerate(rows.itertuples()):
        a, b = palette[sum(map(ord, str(r.buyer))) % len(palette)]
        initials = "".join(w[0] for w in str(r.buyer).split()[:2]).upper() or "?"
        share = (r.volume / top * 100) if top else 0
        last = fmt_date(date.fromisoformat(r.last)) if r.last else "–"
        cards.append(
            f'<div class="cust fx" style="--a:{a};--b:{b};--i:{i}"><div class="top"><div class="av">{escape(initials)}</div>'
            f'<div><div class="nm">{escape(str(r.buyer))}</div><div class="ct">{r.quotes} Angebote · {r.contracts} Verträge · zuletzt {last}</div></div></div>'
            f'<div class="bar"><i style="width:{share:.0f}%"></i></div>'
            f'<div class="nums"><div><b>{fmt_money(r.won)}</b>gewonnen (netto)</div><div style="text-align:right"><b>{fmt_money(r.annual)}</b>Verträge p. a.</div></div></div>'
        )
    return f'<div class="cgrid">{"".join(cards)}</div>'


def blocks_html(blocks: list[dict[str, str]], categories: list[str]) -> str:
    """Return the text-block library as small cards grouped by category."""
    out = []
    for cat in categories:
        items = [b for b in blocks if b.get("category") == cat]
        cards = "".join(
            f'<div class="blk fx" style="--i:{i}"><b>{escape(b["title"])}</b><span>{escape(b["text"][:150])}{"…" if len(b["text"]) > 150 else ""}</span></div>'
            for i, b in enumerate(items)
        ) or '<div class="blk"><span>Noch keine Bausteine.</span></div>'
        out.append(f'<div class="blkgrp"><div class="card-title">{escape(cat)} · {len(items)}</div>{cards}</div>')
    return "".join(out)


# --------------------------------------------------------------------------- paper previews
PAPER_CSS = """
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
body{margin:0;font-family:Inter,Helvetica,Arial,sans-serif;background:transparent;perspective:1400px}
.paper{position:relative;background:#fff;color:#161a2e;margin:8px auto 14px;padding:46px 50px 40px;max-width:760px;border-radius:8px;
box-shadow:0 1px 2px rgba(15,23,42,.08),0 30px 60px -26px rgba(30,41,120,.55);font-size:13px;line-height:1.5;animation:up .8s cubic-bezier(.2,.8,.2,1) both;transform-origin:top;transition:transform .4s}
.paper:hover{transform:rotateX(1.2deg) translateY(-3px)}
@keyframes up{from{opacity:0;transform:translateY(26px) rotateX(8deg)}to{opacity:1;transform:none}}
.from{font-size:10px;color:#6a7090;margin-bottom:18px}h1{font-size:24px;margin:28px 0 4px;letter-spacing:-.02em}
h2{font-size:14px;margin:20px 0 6px;color:#0b1b3a;letter-spacing:-.01em}
.sub{font-size:14px;font-weight:700;color:#4f46e5;margin-bottom:14px}
.meta{display:grid;grid-template-columns:repeat(4,auto);gap:4px 18px;font-size:12px;margin-bottom:22px}.meta span{color:#6a7090}
table{width:100%;border-collapse:collapse}th{background:#0b1b3a;color:#fff;text-align:left;padding:8px 7px;font-size:12px}
th:first-child{border-radius:6px 0 0 6px}th:last-child{border-radius:0 6px 6px 0}
td{padding:9px 7px;border-bottom:1px solid #e8ebf5;vertical-align:top}tbody tr{animation:in .5s both}.r{text-align:right}th.r{text-align:right}
.opt td{color:#6a7090;font-style:italic}
.sum{width:55%;margin:14px 0 0 auto}.sum td{border:0;padding:3px 7px}
.sum tr:last-child td{border-top:2px solid #0b1b3a;font-weight:700;font-size:15px;padding-top:8px}
.foot{margin-top:22px;font-size:12px;color:#44496a;line-height:1.6}
.sig{display:grid;grid-template-columns:1fr 1fr;gap:46px;margin-top:46px;font-size:11px;color:#6a7090}.sig div{border-top:1.5px solid #0b1b3a;padding-top:6px}
.brand{margin-top:18px;padding-top:10px;border-top:1px dashed #e1e6f3;font-size:10px;color:#a0a8c4;text-align:center;letter-spacing:.04em}
.stamp{position:absolute;right:46px;top:120px;transform:rotate(-12deg) scale(1);border:3px solid var(--c);color:var(--c);font-weight:800;letter-spacing:.14em;padding:6px 16px;border-radius:10px;font-size:18px;opacity:.78;animation:stamp .6s .5s cubic-bezier(.2,1.6,.4,1) both}
@keyframes stamp{from{opacity:0;transform:rotate(-12deg) scale(2.4)}to{opacity:.78;transform:rotate(-12deg) scale(1)}}
@keyframes in{from{opacity:0;transform:translateX(-10px)}to{opacity:1;transform:none}}
.party{margin:8px 0}.party small{color:#6a7090;display:block}
.sec p{margin:0 0 6px}
"""


def _paper(body: str) -> str:
    return '<!doctype html><meta charset="utf-8"><style>' + PAPER_CSS + "</style>" + body


def _stamp(label: str, color: str) -> str:
    return f'<div class="stamp" style="--c:{color}">{escape(label)}</div>'


def quote_preview_html(q: Quote, state: str | None = None) -> str:
    """Build a paper-style HTML preview of a quote (complete document for ``st.iframe``)."""
    e, cur, t = escape, q.currency, q.totals
    s, b = q.seller, q.buyer
    state = state or q.status
    rows = "".join(
        f"<tr class='{'opt' if it.optional else ''}'><td>{i}</td><td>{e(it.description)}{' <small>(optional)</small>' if it.optional else ''}</td>"
        f"<td class='r'>{it.quantity:g} {e(it.unit)}</td><td class='r'>{fmt_money(it.unit_price, cur)}</td>"
        f"<td class='r'>{it.vat_rate:g} %</td><td class='r'>{fmt_money(it.net, cur)}</td></tr>"
        for i, it in enumerate(q.items, start=1)
    )
    disc = (f"<tr><td>Zwischensumme</td><td class='r'>{fmt_money(t.subtotal, cur)}</td></tr>"
            f"<tr><td>Rabatt {q.discount_pct:g} %</td><td class='r'>− {fmt_money(t.discount, cur)}</td></tr>") if t.discount else ""  # fmt: skip
    vat = "".join(f"<tr><td>USt {float(r):g} % auf {fmt_money(base, cur)}</td><td class='r'>{fmt_money(tx, cur)}</td></tr>" for r, (base, tx) in t.vat_groups.items())
    stamp = {"Angenommen": ("ANGENOMMEN", "#10b981"), "Abgelehnt": ("ABGELEHNT", "#f43f5e"), EXPIRED: ("ABGELAUFEN", "#f59e0b"), "Entwurf": ("ENTWURF", "#94a3b8")}.get(state)
    contact = e(b.contact_person)
    hello = f"Guten Tag {contact}," if contact else "Sehr geehrte Damen und Herren,"
    notes = "".join(f"<div>{e(x)}: {e(y)}</div>" for x, y in (("Zahlungsbedingungen", q.payment_terms), ("Lieferung / Leistungszeitraum", q.delivery)) if y.strip())
    opt = f"<div class='foot' style='margin-top:8px'>Optionale Positionen (nicht in der Summe): {fmt_money(q.optional_net, cur)} netto</div>" if q.optional_net else ""
    return _paper(
        f'<div class="paper">{_stamp(*stamp) if stamp else ""}'
        f'<div class="from">{e(s.name)} · {e(s.street)} · {e(s.postcode)} {e(s.city)}</div>'
        f'<div>{e(b.name)}<br>{e(b.street)}<br>{e(b.postcode)} {e(b.city)}<br>{e(COUNTRIES.get(b.country, b.country))}</div>'
        f'<h1>Angebot {e(q.number)}</h1><div class="sub">{e(q.subject)}</div>'
        f'<div class="meta"><span>Datum</span><b>{fmt_date(q.issue_date)}</b><span>Gültig bis</span><b>{fmt_date(q.valid_until)}</b>'
        f'<span>Ansprechperson</span><b>{e(s.contact_person or s.name)}</b><span>Kontakt</span><b>{e(s.email or s.phone or "–")}</b></div>'
        f'<p>{hello}</p><p>{e(q.intro)}</p>'
        f'<table><thead><tr><th>Pos.</th><th>Beschreibung</th><th class="r">Menge</th><th class="r">Einzelpreis</th><th class="r">USt</th><th class="r">Netto</th></tr></thead><tbody>{rows}</tbody></table>'
        f'<table class="sum">{disc}<tr><td>Nettobetrag</td><td class="r">{fmt_money(t.net, cur)}</td></tr>{vat}<tr><td>Gesamtbetrag</td><td class="r">{fmt_money(t.gross, cur)}</td></tr></table>'
        f'{opt}<div class="foot">{notes}<p>{e(q.closing)}</p><p>Mit freundlichen Grüßen<br>{e(s.contact_person or s.name)}</p></div>'
        f'<div class="sig"><div>Ort, Datum · {e(b.name)} (Auftraggeber)</div><div>Ort, Datum · {e(s.name)} (Auftragnehmer)</div></div>'
        '<div class="brand">Vorschau · erzeugt mit NoMoreManual Dealdesk</div></div>'
    )


def contract_preview_html(c: Contract, state: str | None = None) -> str:
    """Build a paper-style HTML preview of a contract (complete document for ``st.iframe``)."""
    e = escape
    s, b = c.seller, c.buyer
    r_s, r_b = roles(c)
    state = state or c.status
    stamp = {"Aktiv": ("AKTIV", "#10b981"), "Entwurf": ("ENTWURF", "#94a3b8"), "Unterschrift offen": ("UNTERSCHRIFT OFFEN", "#6366f1"),
             "Gekündigt": ("GEKÜNDIGT", "#f43f5e"), "Beendet": ("BEENDET", "#64748b"), EXPIRING: ("LÄUFT AUS", "#f59e0b")}.get(state)  # fmt: skip
    secs = []
    for n, sec in enumerate(contract_sections(c), start=1):
        table = ""
        if sec.table:
            head = "".join(f'<th class="{"r" if i > 2 else ""}">{e(h)}</th>' for i, h in enumerate(sec.table[0]))
            body = "".join("<tr>" + "".join(f'<td class="{"r" if i > 2 else ""}">{e(v)}</td>' for i, v in enumerate(r)) + "</tr>" for r in sec.table[1])
            table = f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"
        paras = "".join(f"<p>{e(p)}</p>" for p in sec.paras)
        secs.append(f'<div class="sec"><h2>§ {n} {e(sec.heading)}</h2>{paras}{table}</div>')
    pre = f'<div class="sec"><h2>Präambel</h2><p>{e(c.preamble)}</p></div>' if c.preamble.strip() else ""
    return _paper(
        f'<div class="paper">{_stamp(*stamp) if stamp else ""}<h1>{e(c.title or "Vertrag")}</h1>'
        f'<div class="from" style="margin:0 0 18px">Vertragsnummer {e(c.number)}{" · Angebot " + e(c.quote_number) if c.quote_number else ""}</div>'
        f'<div class="party"><small>zwischen</small><b>{e(s.name)}</b>, {e(s.street)}, {e(s.postcode)} {e(s.city)}<small>– nachfolgend „{r_s}“ –</small></div>'
        f'<div class="party"><small>und</small><b>{e(b.name)}</b>, {e(b.street)}, {e(b.postcode)} {e(b.city)}<small>– nachfolgend „{r_b}“ –</small></div>'
        f'{pre}{"".join(secs)}'
        f'<div class="sig"><div>Ort, Datum · {e(s.name)} ({r_s})</div><div>Ort, Datum · {e(b.name)} ({r_b})</div></div>'
        '<div class="brand">Vorschau · erzeugt mit NoMoreManual Dealdesk</div></div>'
    )


def render_preview(html: str, height: int | str = "content") -> None:
    """Show a paper preview inside the page."""
    st.iframe(html, width="stretch", height=height)
