"""Aggregations that feed the dashboard."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd

from invoicer.models import COUNTRIES, STATUSES

OVERDUE = "Überfällig"
MONTHS_DE = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun",
             "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"]  # fmt: skip
PERIODS: dict[str, str] = {
    "12m": "12 Monate",
    "6m": "6 Monate",
    "ytd": "Dieses Jahr",
    "all": "Gesamt",
}
REVENUE_STATES = ("Versendet", "Bezahlt", OVERDUE)
FORMAT_LABELS = {"zugferd": "ZUGFeRD", "xrechnung": "XRechnung"}
AGING_LABELS = ["Nicht fällig", "1–14 Tage", "15–30 Tage", "31–60 Tage", "> 60 Tage"]
HEAT_WEEKS = 26


def with_effective_status(frame: pd.DataFrame, today: date) -> pd.DataFrame:
    """Add a ``state`` column that marks unpaid, expired invoices as overdue.

    Parameters
    ----------
    frame : pandas.DataFrame
        Invoice index.
    today : date
        Reference day.

    Returns
    -------
    pandas.DataFrame
        Copy with the extra column ``state``.
    """
    out = frame.copy()
    due = pd.to_datetime(out["due_date"], errors="coerce").dt.date
    late = (out["status"] == "Versendet") & (due < today)
    out["state"] = np.where(late, OVERDUE, out["status"])
    return out


def _prepare(frame: pd.DataFrame, today: date) -> pd.DataFrame:
    """Normalise the index: state, numeric amounts, parsed dates, safe defaults."""
    data = with_effective_status(frame, today)
    for col in ("net", "tax", "gross"):
        data[col] = pd.to_numeric(data[col], errors="coerce").fillna(0.0)
    for col, default in (("buyer", ""), ("buyer_country", ""), ("format", ""), ("number", "")):
        if col not in data:
            data[col] = default
    data["issued"] = pd.to_datetime(data["issue_date"], errors="coerce")
    data["due"] = pd.to_datetime(data["due_date"], errors="coerce")
    if "updated_at" in data:
        stamp = pd.to_datetime(data["updated_at"], errors="coerce", utc=True)
        data["touched"] = stamp.dt.tz_localize(None)
    else:
        data["touched"] = pd.NaT
    return data


def _label(month: pd.Period) -> str:
    """Short German month label such as ``Mär 26``."""
    return f"{MONTHS_DE[month.month - 1]} {str(month.year)[2:]}"


def _month_axis(data: pd.DataFrame, today: date, period: str) -> pd.PeriodIndex:
    """Months shown for a period, ending with the current month."""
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


def _comparison_window(
    months: pd.PeriodIndex, today: date, period: str
) -> tuple[pd.Timestamp, pd.Timestamp, str] | None:
    """Return ``(start, end, label)`` of the period to compare with, or ``None``."""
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
    """Least-squares trend line over complete months; ``None`` if too little data."""
    n = len(values)
    fit_n = n - 1 if partial_last else n
    if fit_n < 3 or np.count_nonzero(values[:fit_n]) < 3:
        return [None] * n
    x = np.arange(n, dtype=float)
    slope, icpt = np.polyfit(x[:fit_n], values[:fit_n], 1)
    return [round(max(0.0, float(icpt + slope * i)), 2) for i in range(n)]


def _aging(data: pd.DataFrame, today: date) -> list[dict[str, Any]]:
    """Open receivables grouped by days past due."""
    open_ = data[data["state"].isin(["Versendet", OVERDUE])].copy()
    days = (pd.Timestamp(today) - open_["due"]).dt.days.fillna(0)
    edges = [(-10**6, 0), (1, 14), (15, 30), (31, 60), (61, 10**6)]
    rows = []
    for label, (lo, hi) in zip(AGING_LABELS, edges):
        mask = (days >= lo) & (days <= hi)
        rows.append({
            "label": label,
            "gross": round(float(open_.loc[mask, "gross"].sum()), 2),
            "count": int(mask.sum()),
        })  # fmt: skip
    return rows


def _histogram(values: pd.Series) -> list[dict[str, Any]]:
    """Distribution of net invoice values in up to six bins."""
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
    """Invoice count per day for the last weeks as a Monday-first grid."""
    monday = today - timedelta(days=today.weekday())
    first = monday - timedelta(weeks=HEAT_WEEKS - 1)
    live = data[data["status"] != "Storniert"]
    days = live["issued"].dropna().dt.date
    counts = days.value_counts().to_dict()
    weeks = []
    total = 0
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
    """Top groups of a revenue series plus the share of the rest."""
    total = float(series.sum())
    head = series.nlargest(limit)
    return {
        "labels": [str(i) for i in head.index],
        "values": [round(float(v), 2) for v in head],
        "total": round(total, 2),
        "other": round(max(0.0, total - float(head.sum())), 2),
    }


def build_dashboard_payload(
    frame: pd.DataFrame, today: date | None = None, period: str = "12m"
) -> dict[str, Any]:
    """Prepare all figures shown on the dashboard for one period.

    Parameters
    ----------
    frame : pandas.DataFrame
        Invoice index (see :meth:`invoicer.storage.Storage.load_index`).
    today : date, optional
        Reference day; defaults to :meth:`datetime.date.today`.
    period : {"12m", "6m", "ytd", "all"}, optional
        Time window of the revenue-related figures. Open items, overdue
        amounts, the ageing and the heat map always describe the present.

    Returns
    -------
    dict
        JSON-serialisable payload with KPIs, series and breakdowns.
    """
    today = today or date.today()
    data = _prepare(frame, today)
    months = _month_axis(data, today, period)
    start = months[0].to_timestamp()
    end = pd.Timestamp(today) + pd.Timedelta(days=1)

    live = data[data["state"].isin(REVENUE_STATES)]
    inside = data[(data["issued"] >= start) & (data["issued"] < end)]
    revenue = inside[inside["state"].isin(REVENUE_STATES)]

    monthly = (
        revenue.assign(month=revenue["issued"].dt.to_period("M"))
        .groupby("month")[["net", "gross"]]
        .sum()
        .reindex(months, fill_value=0.0)
    )
    counts = (
        revenue.assign(month=revenue["issued"].dt.to_period("M"))
        .groupby("month")["net"].count()
        .reindex(months, fill_value=0)
    )  # fmt: skip
    ghost = (
        live.assign(month=live["issued"].dt.to_period("M") + 12)
        .groupby("month")[["net", "gross"]]
        .sum()
        .reindex(months, fill_value=0.0)
    )
    net = monthly["net"].to_numpy(dtype=float)
    gross = monthly["gross"].to_numpy(dtype=float)

    revenue_net = float(revenue["net"].sum())
    compare = _comparison_window(months, today, period)
    prev_net = None
    delta = None
    delta_label = ""
    if compare:
        lo, hi, delta_label = compare
        prev_net = float(live.loc[(live["issued"] >= lo) & (live["issued"] < hi), "net"].sum())
        delta = round((revenue_net - prev_net) / prev_net * 100, 1) if prev_net > 0 else None

    open_mask = data["state"] == "Versendet"
    late_mask = data["state"] == OVERDUE
    paid = revenue[revenue["state"] == "Bezahlt"]
    days_paid = (paid["touched"].dt.normalize() - paid["issued"]).dt.days.dropna().clip(lower=0)
    quota_base = len(revenue)
    status_counts = inside["state"].value_counts()
    status_gross = inside.groupby("state")["gross"].sum()

    vat_net = float(revenue["net"].sum())
    vat_tax = float(revenue["tax"].sum())
    vat = {
        "net": round(vat_net, 2),
        "tax": round(vat_tax, 2),
        "gross": round(vat_net + vat_tax, 2),
        "rate": round(vat_tax / vat_net * 100, 1) if vat_net > 0 else None,
    }

    countries = revenue.groupby(revenue["buyer_country"].replace("", "??"))["net"].sum()
    country = _top(countries, 5)
    country["labels"] = [COUNTRIES.get(c, c if c != "??" else "Unbekannt") for c in country["labels"]]

    formats = inside[inside["state"] != "Storniert"]["format"].value_counts()
    customers = _top(revenue.groupby("buyer")["net"].sum(), 6)
    top3 = sum(customers["values"][:3])

    latest = data.sort_values(["issued", "number"], ascending=False).head(8)
    created = int((inside["state"] != "Storniert").sum())

    return {
        "period": period,
        "kpi": {
            "revenue": round(revenue_net, 2),
            "delta": delta,
            "delta_label": delta_label,
            "open": round(float(data.loc[open_mask, "gross"].sum()), 2),
            "open_n": int(open_mask.sum()),
            "overdue": round(float(data.loc[late_mask, "gross"].sum()), 2),
            "overdue_n": int(late_mask.sum()),
            "count": int(len(inside)),
            "created": created,
            "avg": round(float(revenue["net"].mean()), 2) if len(revenue) else 0.0,
            "paid_rate": round(len(paid) / quota_base * 100, 1) if quota_base else None,
            "days_to_paid": round(float(days_paid.mean()), 1) if len(days_paid) else None,
            "per_month": round(revenue_net / len(months), 2),
            "top3_share": round(top3 / customers["total"] * 100, 1) if customers["total"] else None,
        },
        "months": [_label(m) for m in months],
        "net": [round(float(v), 2) for v in net],
        "gross": [round(float(v), 2) for v in gross],
        "n": [int(v) for v in counts],
        "ghost_net": [round(float(v), 2) for v in ghost["net"]],
        "ghost_gross": [round(float(v), 2) for v in ghost["gross"]],
        "trend_net": _trend(net, partial_last=True),
        "trend_gross": _trend(gross, partial_last=True),
        "status": {s: int(status_counts.get(s, 0)) for s in [*STATUSES, OVERDUE]},
        "status_gross": {s: round(float(status_gross.get(s, 0.0)), 2) for s in [*STATUSES, OVERDUE]},
        "top": customers,
        "aging": _aging(data, today),
        "formats": {FORMAT_LABELS.get(k, k or "?"): int(v) for k, v in formats.items()},
        "countries": country,
        "vat": vat,
        "hist": _histogram(revenue["net"]),
        "heat": _heatmap(data, today),
        "latest": [
            {
                "number": r.number,
                "buyer": r.buyer,
                "gross": float(r.gross),
                "state": r.state,
                "date": str(r.issue_date),
                "due": str(r.due_date),
            }
            for r in latest.itertuples()
        ],  # fmt: skip
    }


def build_dashboard_bundle(frame: pd.DataFrame, today: date | None = None) -> dict[str, Any]:
    """Prepare the payloads of all periods so the page can switch without a rerun.

    Parameters
    ----------
    frame : pandas.DataFrame
        Invoice index.
    today : date, optional
        Reference day.

    Returns
    -------
    dict
        ``{"today": ISO date, "labels": {...}, "periods": {key: payload}}``.
    """
    today = today or date.today()
    return {
        "today": today.isoformat(),
        "labels": PERIODS,
        "empty": bool(len(frame) == 0),
        "periods": {key: build_dashboard_payload(frame, today, key) for key in PERIODS},
    }


def customer_overview(frame: pd.DataFrame, today: date | None = None) -> pd.DataFrame:
    """Revenue figures per customer for the customer cards.

    Parameters
    ----------
    frame : pandas.DataFrame
        Invoice index.
    today : date, optional
        Reference day.

    Returns
    -------
    pandas.DataFrame
        One row per buyer with ``revenue``, ``invoices``, ``open`` and ``last``.
    """
    cols = ["buyer", "revenue", "invoices", "open", "last"]
    if frame.empty:
        return pd.DataFrame(columns=cols)
    data = _prepare(frame, today or date.today())
    data = data[data["buyer"] != ""]
    rows = []
    for name, grp in data.groupby("buyer"):
        live = grp[grp["state"].isin(REVENUE_STATES)]
        unpaid = grp[grp["state"].isin(["Versendet", OVERDUE])]
        last = grp["issued"].dropna().max()
        rows.append({
            "buyer": name,
            "revenue": round(float(live["net"].sum()), 2),
            "invoices": int((grp["state"] != "Storniert").sum()),
            "open": round(float(unpaid["gross"].sum()), 2),
            "last": last.date().isoformat() if pd.notna(last) else "",
        })  # fmt: skip
    return pd.DataFrame(rows, columns=cols).sort_values("revenue", ascending=False).reset_index(drop=True)


def demo_frame(today: date | None = None) -> pd.DataFrame:
    """Create synthetic invoices for previewing the dashboard.

    Parameters
    ----------
    today : date, optional
        Reference day.

    Returns
    -------
    pandas.DataFrame
        Fake invoice index; never persisted.
    """
    today = today or date.today()
    rng = np.random.default_rng(7)
    clients = [
        ("Nordlicht Robotics", "DE", "zugferd"), ("Hanse Logistik", "DE", "zugferd"),
        ("Stadtwerke Aurach", "DE", "xrechnung"), ("Medizintechnik Weiß", "AT", "zugferd"),
        ("Kreis Verwaltung", "DE", "xrechnung"), ("Alpen Sensorik", "CH", "zugferd"),
        ("Delta Magnetics BV", "NL", "zugferd"),
    ]  # fmt: skip
    weights = np.array([30, 22, 16, 12, 10, 6, 4], dtype=float)
    weights /= weights.sum()
    rows = []
    for i in range(78):
        issued = today - timedelta(days=int(i * 7.1) + int(rng.integers(0, 5)))
        growth = 1.0 + 0.5 * (1 - i / 78)  # newer invoices are a bit larger
        net = float(round(rng.uniform(700, 6200) * growth, 2))
        age = (today - issued).days
        name, country, fmt = clients[int(rng.choice(len(clients), p=weights))]
        if age > 60:
            status = "Bezahlt"
        elif age > 18:
            status = str(rng.choice(["Versendet", "Bezahlt", "Bezahlt"]))
        else:
            status = str(rng.choice(["Versendet", "Versendet", "Bezahlt", "Entwurf"]))
        if age > 120 and rng.random() < 0.05:
            status = "Storniert"
        rate = 0.19 if rng.random() > 0.12 else 0.0
        paid = issued + timedelta(days=int(rng.integers(6, 34)))
        rows.append({
            "number": f"RE-{issued.year}-{999 - i:04d}",
            "issue_date": issued.isoformat(),
            "due_date": (issued + timedelta(days=14)).isoformat(),
            "buyer": name,
            "buyer_country": country,
            "positions": int(rng.integers(1, 4)),
            "net": net, "tax": round(net * rate, 2), "gross": round(net * (1 + rate), 2),
            "status": status,
            "format": fmt,
            "updated_at": (min(paid, today)).isoformat() + "T10:00:00Z",
        })  # fmt: skip
    return pd.DataFrame(rows)
