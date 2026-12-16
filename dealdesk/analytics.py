"""Aggregations that feed the dashboard, the pipeline board and the customer cards."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd

from dealdesk.models import (
    BILLING,
    COUNTRIES,
    EXPIRED,
    EXPIRING,
    EXPIRING_DAYS,
    QUOTE_STATUSES,
    add_months,
    roll_end,
)

SENT, WON, LOST, DRAFT = "Versendet", "Angenommen", "Abgelehnt", "Entwurf"
MONTHS_DE = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"]
PERIODS: dict[str, str] = {"12m": "12 Monate", "6m": "6 Monate", "ytd": "Dieses Jahr", "all": "Gesamt"}
HEAT_WEEKS = 26
FOLLOW_UP_DAYS = 14


# --------------------------------------------------------------------------- frame preparation
def quote_state(frame: pd.DataFrame, today: date) -> pd.DataFrame:
    """Add a ``state`` column that marks unanswered, outdated quotes as ``Abgelaufen``."""
    out = frame.copy()
    if out.empty:
        out["state"] = pd.Series(dtype=object)
        return out
    valid = pd.to_datetime(out["valid_until"], errors="coerce")
    late = (out["status"] == SENT) & (valid < pd.Timestamp(today))
    out["state"] = np.where(late, EXPIRED, out["status"])
    return out


def _prep_quotes(frame: pd.DataFrame, today: date) -> pd.DataFrame:
    data = quote_state(frame, today)
    for col in ("net", "tax", "gross"):
        data[col] = pd.to_numeric(data[col], errors="coerce").fillna(0.0)
    for col in ("buyer", "buyer_country", "number", "subject", "contract_number"):
        if col not in data:
            data[col] = ""
    data["issued"] = pd.to_datetime(data["issue_date"], errors="coerce")
    data["valid"] = pd.to_datetime(data["valid_until"], errors="coerce")
    stamp = pd.to_datetime(data.get("updated_at", pd.Series(dtype=object)), errors="coerce", utc=True)
    data["touched"] = stamp.dt.tz_localize(None) if len(data) else pd.NaT
    return data


def contract_frame(frame: pd.DataFrame, today: date) -> pd.DataFrame:
    """Prepare contracts: effective state, current term end and notice deadline."""
    data = frame.copy()
    cols = ["eff_end", "notice_by", "start", "auto"]
    if data.empty:
        data["state"] = pd.Series(dtype=object)
        for col in cols:
            data[col] = pd.Series(dtype="datetime64[ns]" if col != "auto" else bool)
        return data
    for col in ("annual_value", "total_value", "notice_days", "renew_months", "term_months"):
        data[col] = pd.to_numeric(data[col], errors="coerce").fillna(0)
    data["auto"] = data["auto_renew"].astype(str).str.lower().isin(["true", "1", "yes"])
    data["start"] = pd.to_datetime(data["start_date"], errors="coerce")
    ends = []
    for r in data.itertuples():
        raw = pd.to_datetime(r.end_date, errors="coerce")
        if pd.isna(raw):
            ends.append(pd.NaT)
            continue
        ends.append(pd.Timestamp(roll_end(raw.date(), int(r.renew_months), bool(r.auto), today)))
    data["eff_end"] = pd.to_datetime(pd.Series(ends, index=data.index))
    data["notice_by"] = data["eff_end"] - pd.to_timedelta(data["notice_days"], unit="D")
    now = pd.Timestamp(today)
    active = data["status"] == "Aktiv"
    ended = active & data["eff_end"].notna() & (data["eff_end"] < now)
    soon = active & data["eff_end"].notna() & (data["eff_end"] >= now) & (
        (data["eff_end"] - now).dt.days <= EXPIRING_DAYS)
    data["state"] = np.where(ended, "Beendet", np.where(soon, EXPIRING, data["status"]))
    return data


# --------------------------------------------------------------------------- helpers
def _label(month: pd.Period) -> str:
    return f"{MONTHS_DE[month.month - 1]} {str(month.year)[2:]}"


def _month_axis(data: pd.DataFrame, today: date, period: str) -> pd.PeriodIndex:
    now = pd.Period(today, freq="M")
    if period == "6m":
        return pd.period_range(now - 5, now, freq="M")
    if period == "ytd":
        return pd.period_range(pd.Period(date(today.year, 1, 1), freq="M"), now, freq="M")
    if period == "all":
        first = data["issued"].dropna()
        first = first[first <= pd.Timestamp(today)]
        if len(first):
            return pd.period_range(first.min().to_period("M"), now, freq="M")
    return pd.period_range(now - 11, now, freq="M")


def _comparison_window(months: pd.PeriodIndex, today: date, period: str):
    if period == "all":
        return None
    start = months[0].to_timestamp()
    if period == "ytd":
        try:
            end = pd.Timestamp(today.replace(year=today.year - 1)) + pd.Timedelta(days=1)
        except ValueError:  # 29 February
            end = pd.Timestamp(today.replace(year=today.year - 1, day=28)) + pd.Timedelta(days=1)
        return start - pd.DateOffset(years=1), end, "vs. Vorjahr"
    return (months[0] - len(months)).to_timestamp(), start, "vs. Vorperiode"


def _trend(values: np.ndarray, partial_last: bool) -> list[float | None]:
    n = len(values)
    fit_n = n - 1 if partial_last else n
    if fit_n < 3 or np.count_nonzero(values[:fit_n]) < 3:
        return [None] * n
    x = np.arange(n, dtype=float)
    slope, icpt = np.polyfit(x[:fit_n], values[:fit_n], 1)
    return [round(max(0.0, float(icpt + slope * i)), 2) for i in range(n)]


def _histogram(values: pd.Series) -> list[dict[str, Any]]:
    vals = values[values > 0].to_numpy(dtype=float)
    if len(vals) == 0:
        return []
    if len(vals) < 2 or vals.min() == vals.max():
        return [{"lo": float(vals.min()), "hi": float(vals.max()), "count": int(len(vals))}]
    counts, edges = np.histogram(vals, bins=min(6, len(vals)))
    return [
        {"lo": round(float(edges[i]), 2), "hi": round(float(edges[i + 1]), 2), "count": int(c)}
        for i, c in enumerate(counts)
    ]  # fmt: skip


def _heatmap(data: pd.DataFrame, today: date) -> dict[str, Any]:
    monday = today - timedelta(days=today.weekday())
    first = monday - timedelta(weeks=HEAT_WEEKS - 1)
    counts = data["issued"].dropna().dt.date.value_counts().to_dict()
    weeks, total = [], 0
    for w in range(HEAT_WEEKS):
        col = []
        for d in range(7):
            day = first + timedelta(weeks=w, days=d)
            n = 0 if day > today else int(counts.get(day, 0))
            total += n
            col.append(n if day <= today else -1)
        weeks.append(col)
    return {"start": first.isoformat(), "weeks": weeks, "total": total}


def _top(series: pd.Series, limit: int) -> dict[str, Any]:
    total = float(series.sum())
    head = series.nlargest(limit)
    return {
        "labels": [str(i) for i in head.index],
        "values": [round(float(v), 2) for v in head],
        "total": round(total, 2),
        "other": round(max(0.0, total - float(head.sum())), 2),
    }


def _days_label(days: int, prefix: str = "in") -> str:
    if days < 0:
        return f"seit {-days} Tagen"
    if days == 0:
        return "heute"
    if days == 1:
        return "morgen"
    return f"{prefix} {days} Tagen"


def _todo(quotes: pd.DataFrame, contracts: pd.DataFrame, today: date) -> list[dict[str, Any]]:
    """Open points that need a decision: expiring quotes, follow-ups, notice deadlines."""
    now = pd.Timestamp(today)
    items: list[tuple[int, dict[str, Any]]] = []
    sent = quotes[quotes["state"] == SENT]
    for r in sent.itertuples():
        left = (r.valid - now).days if pd.notna(r.valid) else 999
        age = (now - r.issued).days if pd.notna(r.issued) else 0
        if left <= 14:
            items.append((left, {"kind": "quote", "title": f"Angebot {r.number} läuft ab",
                                 "sub": f"{r.buyer} · {r.subject}"[:70], "label": _days_label(left),
                                 "tone": "hot" if left <= 7 else "warm", "value": float(r.net)}))
        elif age >= FOLLOW_UP_DAYS:
            items.append((200 - age, {"kind": "followup", "title": f"Nachfassen: {r.number}",
                                      "sub": f"{r.buyer} · seit {age} Tagen offen"[:70],
                                      "label": f"{age} Tage", "tone": "cool", "value": float(r.net)}))
    live = contracts[contracts["state"].isin(["Aktiv", EXPIRING])]
    for r in live.itertuples():
        if pd.isna(r.notice_by):
            continue
        left = (r.notice_by - now).days
        if 0 <= left <= EXPIRING_DAYS:
            what = "Kündigungsfrist endet" if r.auto else "Vertrag endet bald"
            items.append((left, {"kind": "contract", "title": f"{what}: {r.number}",
                                 "sub": f"{r.buyer} · {r.title}"[:70], "label": _days_label(left),
                                 "tone": "hot" if left <= 14 else "warm", "value": float(r.annual_value)}))
    items.sort(key=lambda x: x[0])
    return [x for _, x in items][:7]


# --------------------------------------------------------------------------- dashboard
def build_dashboard_payload(
    quotes: pd.DataFrame, contracts: pd.DataFrame, today: date, period: str
) -> dict[str, Any]:
    """Prepare all dashboard figures for one period."""
    q = _prep_quotes(quotes, today)
    c = contract_frame(contracts, today)
    months = _month_axis(q, today, period)
    start = months[0].to_timestamp()
    end = pd.Timestamp(today) + pd.Timedelta(days=1)
    inside = q[(q["issued"] >= start) & (q["issued"] < end)]
    sent_like = q[q["state"] != DRAFT]
    inside_sent = inside[inside["state"] != DRAFT]
    won = inside[inside["state"] == WON]

    def monthly(df: pd.DataFrame, shift: int = 0) -> tuple[np.ndarray, np.ndarray]:
        grp = df.assign(month=df["issued"].dt.to_period("M") + shift).groupby("month")["net"]
        return (grp.sum().reindex(months, fill_value=0.0).to_numpy(dtype=float),
                grp.count().reindex(months, fill_value=0).to_numpy(dtype=int))  # fmt: skip

    vol, n_vol = monthly(inside_sent)
    won_m, n_won = monthly(won)
    ghost_vol, _ = monthly(sent_like, 12)
    ghost_won, _ = monthly(q[q["state"] == WON], 12)

    compare = _comparison_window(months, today, period)
    won_net = float(won["net"].sum())
    delta = delta_label = None
    if compare:
        lo, hi, delta_label = compare
        prev = q[(q["state"] == WON) & (q["issued"] >= lo) & (q["issued"] < hi)]["net"].sum()
        delta = round((won_net - float(prev)) / float(prev) * 100, 1) if prev > 0 else None

    decided = inside[inside["state"].isin([WON, LOST, EXPIRED])]
    days = (decided["touched"].dt.normalize() - decided["issued"]).dt.days.dropna().clip(lower=0)
    open_ = q[q["state"] == SENT]
    live = c[c["state"].isin(["Aktiv", EXPIRING])]
    soon = c[c["state"] == EXPIRING]
    status_counts = inside["state"].value_counts()
    status_net = inside.groupby("state")["net"].sum()
    won_all = inside[inside["state"] == WON]
    customers = _top(inside_sent.groupby("buyer")["net"].sum(), 6)
    won_by = won.groupby("buyer")["net"].sum()
    countries = _top(inside_sent.groupby(inside_sent["buyer_country"].replace("", "??"))["net"].sum(), 5)
    countries["labels"] = [COUNTRIES.get(x, x if x != "??" else "Unbekannt") for x in countries["labels"]]

    # contract renewals: next 12 months by end of current term
    now_p = pd.Period(today, freq="M")
    ren_months = pd.period_range(now_p, now_p + 11, freq="M")
    cur = live[live["eff_end"].notna()]
    ren = cur.assign(month=cur["eff_end"].dt.to_period("M")).groupby("month")["annual_value"].agg(["count", "sum"])
    ren = ren.reindex(ren_months, fill_value=0)
    expiring_rows = []
    for r in cur.sort_values("notice_by").head(6).itertuples():
        expiring_rows.append({
            "number": r.number, "buyer": r.buyer, "title": r.title, "end": r.eff_end.date().isoformat(),
            "notice": r.notice_by.date().isoformat(), "annual": float(r.annual_value), "auto": bool(r.auto),
            "state": r.state,
        })  # fmt: skip

    types = live["type"].value_counts() if len(live) else pd.Series(dtype=int)
    billing = live["billing"].value_counts() if len(live) else pd.Series(dtype=int)
    created_c = int(((c["start"] >= start) & (c["start"] < end)).sum()) if len(c) else 0
    latest = q.sort_values(["issued", "number"], ascending=False).head(8)
    top3 = sum(customers["values"][:3])
    decided_n = int(len(decided))
    return {
        "period": period,
        "kpi": {
            "open": round(float(open_["net"].sum()), 2), "open_n": int(len(open_)),
            "win_rate": round(len(decided[decided["state"] == WON]) / decided_n * 100, 1) if decided_n else None,
            "decided_n": decided_n, "won_n": int(len(won)),
            "won": round(won_net, 2), "delta": delta, "delta_label": delta_label or "",
            "avg": round(float(won["net"].mean()), 2) if len(won) else 0.0,
            "avg_sent": round(float(inside_sent["net"].mean()), 2) if len(inside_sent) else 0.0,
            "days_to_decision": round(float(days.mean()), 1) if len(days) else None,
            "contracts": int(len(live)), "arr": round(float(live["annual_value"].sum()), 2) if len(live) else 0.0,
            "expiring": int(len(soon)), "expiring_value": round(float(soon["annual_value"].sum()), 2) if len(soon) else 0.0,
            "created_q": int((inside["state"] != "").sum()), "created_c": created_c,
            "converted": int((won_all["contract_number"].astype(str) != "").sum()),
            "top3_share": round(top3 / customers["total"] * 100, 1) if customers["total"] else None,
            "volume": round(float(inside_sent["net"].sum()), 2),
        },  # fmt: skip
        "months": [_label(m) for m in months],
        "volume": [round(float(v), 2) for v in vol], "won": [round(float(v), 2) for v in won_m],
        "n_volume": [int(v) for v in n_vol], "n_won": [int(v) for v in n_won],
        "ghost_volume": [round(float(v), 2) for v in ghost_vol], "ghost_won": [round(float(v), 2) for v in ghost_won],
        "trend_volume": _trend(vol, True), "trend_won": _trend(won_m, True),
        "status": {s: int(status_counts.get(s, 0)) for s in [*QUOTE_STATUSES, EXPIRED]},
        "status_net": {s: round(float(status_net.get(s, 0.0)), 2) for s in [*QUOTE_STATUSES, EXPIRED]},
        "top": customers, "top_won": {k: round(float(v), 2) for k, v in won_by.items()},
        "todo": _todo(q, c, today),
        "types": {str(k): int(v) for k, v in types.items()},
        "billing": {str(k): int(v) for k, v in billing.items()},
        "countries": countries,
        "renewals": {
            "labels": [_label(m) for m in ren_months], "count": [int(v) for v in ren["count"]],
            "value": [round(float(v), 2) for v in ren["sum"]],
        },
        "expiring": expiring_rows,
        "hist": _histogram(inside_sent["net"]),
        "heat": _heatmap(q, today),
        "latest": [
            {"number": r.number, "buyer": r.buyer, "subject": r.subject, "net": float(r.net),
             "state": r.state, "date": str(r.issue_date)}
            for r in latest.itertuples()
        ],  # fmt: skip
    }


def build_dashboard_bundle(
    quotes: pd.DataFrame, contracts: pd.DataFrame, today: date | None = None
) -> dict[str, Any]:
    """Prepare the payloads of all periods so the page can switch without a rerun."""
    today = today or date.today()
    return {
        "today": today.isoformat(),
        "labels": PERIODS,
        "empty": bool(len(quotes) == 0 and len(contracts) == 0),
        "periods": {k: build_dashboard_payload(quotes, contracts, today, k) for k in PERIODS},
    }


# --------------------------------------------------------------------------- pipeline
def build_pipeline_bundle(
    quotes: pd.DataFrame, contracts: pd.DataFrame, today: date | None = None
) -> dict[str, Any]:
    """Prepare quote cards and contract bars for the pipeline board."""
    today = today or date.today()
    now = pd.Timestamp(today)
    q = _prep_quotes(quotes, today)
    c = contract_frame(contracts, today)
    cards = []
    for r in q.sort_values("issued", ascending=False).itertuples():
        cards.append({
            "n": r.number, "b": r.buyer, "s": r.subject, "net": float(r.net), "gross": float(r.gross),
            "st": r.state, "iss": r.issued.date().isoformat() if pd.notna(r.issued) else "",
            "val": r.valid.date().isoformat() if pd.notna(r.valid) else "",
            "ctr": str(r.contract_number),
            "age": int((now - r.issued).days) if pd.notna(r.issued) else 0,
        })  # fmt: skip
    bars = []
    for r in c.sort_values("start").itertuples():
        bars.append({
            "n": r.number, "b": r.buyer, "t": r.title, "type": r.type, "st": r.state,
            "start": r.start.date().isoformat() if pd.notna(r.start) else "",
            "end": r.eff_end.date().isoformat() if pd.notna(r.eff_end) else "",
            "notice": r.notice_by.date().isoformat() if pd.notna(r.notice_by) else "",
            "ann": float(r.annual_value), "auto": bool(r.auto), "term": int(r.term_months),
        })  # fmt: skip
    return {"today": today.isoformat(), "quotes": cards, "contracts": bars, "empty": not cards and not bars}


# --------------------------------------------------------------------------- customers
def customer_overview(quotes: pd.DataFrame, contracts: pd.DataFrame, today: date | None = None) -> pd.DataFrame:
    """Figures per customer for the customer cards."""
    today = today or date.today()
    cols = ["buyer", "volume", "won", "open", "quotes", "contracts", "annual", "last"]
    q = _prep_quotes(quotes, today) if len(quotes) else quotes
    c = contract_frame(contracts, today) if len(contracts) else contracts
    names = set(q["buyer"]) if len(q) else set()
    names |= set(c["buyer"]) if len(c) else set()
    rows = []
    for name in sorted(n for n in names if n):
        qq = q[q["buyer"] == name] if len(q) else q
        cc = c[c["buyer"] == name] if len(c) else c
        live = cc[cc["state"].isin(["Aktiv", EXPIRING])] if len(cc) else cc
        last = qq["issued"].dropna().max() if len(qq) else pd.NaT
        rows.append({
            "buyer": name,
            "volume": round(float(qq.loc[qq["state"] != DRAFT, "net"].sum()), 2) if len(qq) else 0.0,
            "won": round(float(qq.loc[qq["state"] == WON, "net"].sum()), 2) if len(qq) else 0.0,
            "open": round(float(qq.loc[qq["state"] == SENT, "net"].sum()), 2) if len(qq) else 0.0,
            "quotes": int(len(qq)), "contracts": int(len(live)),
            "annual": round(float(live["annual_value"].sum()), 2) if len(live) else 0.0,
            "last": last.date().isoformat() if pd.notna(last) else "",
        })  # fmt: skip
    frame = pd.DataFrame(rows, columns=cols)
    return frame.sort_values(["won", "volume"], ascending=False).reset_index(drop=True)


def counts(quotes: pd.DataFrame, contracts: pd.DataFrame, today: date | None = None) -> dict[str, int]:
    """Counters for the sidebar: open quotes, won quotes, active and expiring contracts."""
    today = today or date.today()
    qs = quote_state(quotes, today)["state"].value_counts().to_dict() if len(quotes) else {}
    cs = contract_frame(contracts, today)["state"].value_counts().to_dict() if len(contracts) else {}
    return {
        "open": int(qs.get(SENT, 0)), "won": int(qs.get(WON, 0)), "draft": int(qs.get(DRAFT, 0)),
        "active": int(cs.get("Aktiv", 0)) + int(cs.get(EXPIRING, 0)), "expiring": int(cs.get(EXPIRING, 0)),
        "quotes": int(len(quotes)), "contracts": int(len(contracts)),
    }  # fmt: skip


# --------------------------------------------------------------------------- demo data
def demo_frames(today: date | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Create synthetic quotes and contracts for previewing the dashboard (never persisted)."""
    today = today or date.today()
    rng = np.random.default_rng(11)
    clients = [
        ("Nordlicht Robotics", "DE"), ("Hanse Logistik", "DE"), ("Stadtwerke Aurach", "DE"),
        ("Medizintechnik Weiß", "AT"), ("Alpen Sensorik", "CH"), ("Delta Magnetics BV", "NL"),
        ("Kreis Verwaltung", "DE"),
    ]  # fmt: skip
    weights = np.array([26, 22, 16, 12, 10, 8, 6], dtype=float)
    weights /= weights.sum()
    subjects = ["Entwicklungsleistung", "Wartung & Support", "Beratungspaket", "Systemintegration",
                "Messkampagne", "Schulung", "Studie"]  # fmt: skip
    q_rows, c_rows = [], []
    seq_c = 0
    for i in range(64):
        issued = today - timedelta(days=int(i * 5.6) + int(rng.integers(0, 4)))
        age = (today - issued).days
        name, country = clients[int(rng.choice(len(clients), p=weights))]
        net = float(round(rng.uniform(1200, 24000) * (1.0 + 0.4 * (1 - i / 64)), 2))
        valid = issued + timedelta(days=int(rng.choice([14, 30, 30, 45])))
        if age > 70:
            status = str(rng.choice(["Angenommen", "Angenommen", "Abgelehnt", "Versendet"]))
        elif age > 12:
            status = str(rng.choice(["Versendet", "Angenommen", "Abgelehnt"]))
        else:
            status = str(rng.choice(["Entwurf", "Versendet", "Versendet"]))
        number = f"AN-{issued.year}-{900 + 64 - i:04d}"
        contract_no = ""
        if status == "Angenommen" and rng.random() < 0.55:
            seq_c += 1
            contract_no = f"VT-{issued.year}-{900 + seq_c:04d}"
            term = int(rng.choice([12, 12, 24, 36]))
            start = issued + timedelta(days=int(rng.integers(7, 30)))
            end = add_months(start, term) - timedelta(days=1)
            auto = bool(rng.random() < 0.7)
            billing = str(rng.choice(["Monatlich", "Monatlich", "Jährlich", "Vierteljährlich"]))
            annual = round(net * (12 / term) if billing == "Einmalig" else net / max(1, term / 12), 2)
            c_rows.append({
                "number": contract_no, "type": str(rng.choice(["Dienstleistungsvertrag", "Wartungs- und Supportvertrag", "Rahmenvertrag"])),
                "title": subjects[int(rng.integers(0, len(subjects)))], "buyer": name, "buyer_country": country,
                "start_date": start.isoformat(), "end_date": end.isoformat(), "term_months": term,
                "auto_renew": auto, "renew_months": 12, "notice_days": int(rng.choice([30, 60, 90])),
                "billing": billing, "annual_value": annual, "total_value": round(annual * term / 12, 2),
                "status": "Aktiv" if start <= today else "Unterschrift offen", "quote_number": number,
                "created_at": issued.isoformat() + "T09:00:00Z", "updated_at": issued.isoformat() + "T09:00:00Z",
            })  # fmt: skip
        decided = issued + timedelta(days=int(rng.integers(3, 25)))
        q_rows.append({
            "number": number, "issue_date": issued.isoformat(), "valid_until": valid.isoformat(),
            "buyer": name, "buyer_country": country, "subject": subjects[int(rng.integers(0, len(subjects)))],
            "positions": int(rng.integers(1, 5)), "net": net, "tax": round(net * 0.19, 2),
            "gross": round(net * 1.19, 2), "currency": "EUR", "status": status, "contract_number": contract_no,
            "created_at": issued.isoformat() + "T09:00:00Z", "updated_at": min(decided, today).isoformat() + "T10:00:00Z",
        })  # fmt: skip
    for idx, days in ((1, 31), (4, 52)):  # two active contracts that end soon (warning states)
        if idx < len(c_rows):
            end = today + timedelta(days=days)
            c_rows[idx].update(term_months=12, status="Aktiv", end_date=end.isoformat(),
                               start_date=(add_months(end + timedelta(days=1), -12)).isoformat())
    return pd.DataFrame(q_rows), pd.DataFrame(c_rows)
