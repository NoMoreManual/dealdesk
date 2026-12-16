"""Domain models and money arithmetic for quotes (Angebote) and contracts (Verträge)."""

from __future__ import annotations

import calendar
from dataclasses import asdict, dataclass, field, fields
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

CENT = Decimal("0.01")

UNITS: list[str] = ["Stück", "Stunde", "Tag", "Monat", "Pauschale", "Lizenz", "Kilometer"]

VAT_OPTIONS: dict[str, Decimal] = {
    "19 %": Decimal("19"),
    "7 %": Decimal("7"),
    "0 % (steuerfrei)": Decimal("0"),
}

QUOTE_STATUSES: list[str] = ["Entwurf", "Versendet", "Angenommen", "Abgelehnt"]
EXPIRED = "Abgelaufen"  # effective quote state: sent, but not answered before "gültig bis"

CONTRACT_STATUSES: list[str] = ["Entwurf", "Unterschrift offen", "Aktiv", "Gekündigt", "Beendet"]
EXPIRING = "Läuft aus"  # effective contract state: active and ending / renewing soon
EXPIRING_DAYS = 60

# billing interval -> number of invoices per year (0 = one-off)
BILLING: dict[str, int] = {"Einmalig": 0, "Monatlich": 12, "Vierteljährlich": 4, "Jährlich": 1}
BILLING_UNIT: dict[str, str] = {"Monatlich": "Monat", "Vierteljährlich": "Quartal", "Jährlich": "Jahr"}

COUNTRIES: dict[str, str] = {
    "DE": "Deutschland", "AT": "Österreich", "CH": "Schweiz", "NL": "Niederlande",
    "FR": "Frankreich", "IT": "Italien", "ES": "Spanien", "PL": "Polen", "BE": "Belgien",
    "LU": "Luxemburg", "DK": "Dänemark", "SE": "Schweden", "CZ": "Tschechien",
    "GB": "Vereinigtes Königreich", "US": "USA",
}  # fmt: skip

QUOTE_COLUMNS: list[str] = [
    "number", "issue_date", "valid_until", "buyer", "buyer_country", "subject", "positions",
    "net", "tax", "gross", "currency", "status", "contract_number", "created_at", "updated_at",
]  # fmt: skip

CONTRACT_COLUMNS: list[str] = [
    "number", "type", "title", "buyer", "buyer_country", "start_date", "end_date", "term_months",
    "auto_renew", "renew_months", "notice_days", "billing", "annual_value", "total_value",
    "status", "quote_number", "created_at", "updated_at",
]  # fmt: skip

_DE_SEPARATORS = {ord(","): ".", ord("."): ","}


# --------------------------------------------------------------------------- helpers
def to_decimal(value: Any) -> Decimal:
    """Convert a number-like value to :class:`~decimal.Decimal` (floats go through ``str``)."""
    return value if isinstance(value, Decimal) else Decimal(str(value))


def quantize(value: Decimal) -> Decimal:
    """Round half-up to cents."""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def fmt_money(value: Decimal | float, currency: str = "EUR") -> str:
    """Format an amount in German notation, e.g. ``"1.234,50 €"``."""
    text = f"{to_decimal(value):,.2f}".translate(_DE_SEPARATORS)
    return f"{text} {'€' if currency == 'EUR' else currency}"


def fmt_date(value: date | None) -> str:
    """Format a date as ``DD.MM.YYYY`` (``"–"`` for ``None``)."""
    return value.strftime("%d.%m.%Y") if value else "–"


def add_months(day: date, months: int) -> date:
    """Add calendar months and clamp the day to the length of the target month."""
    idx = day.month - 1 + months
    year, month = day.year + idx // 12, idx % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def roll_end(end: date, renew_months: int, auto: bool, today: date) -> date:
    """Return the end of the term that is running on ``today`` (auto-renewal rolls it forward)."""
    guard = 0
    while auto and renew_months > 0 and end < today and guard < 1200:
        end = add_months(end + timedelta(days=1), renew_months) - timedelta(days=1)
        guard += 1
    return end


def now_iso() -> str:
    """Current UTC time as ISO string without microseconds."""
    return datetime.now(UTC).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def _pick(cls: type, data: dict[str, Any]) -> dict[str, Any]:
    """Filter ``data`` down to the dataclass fields of ``cls``."""
    names = {f.name for f in fields(cls)}
    return {k: v for k, v in data.items() if k in names}


# --------------------------------------------------------------------------- parties and items
@dataclass
class Party:
    """Seller or buyer (name, address, contact and tax ids)."""

    name: str = ""
    street: str = ""
    postcode: str = ""
    city: str = ""
    country: str = "DE"
    email: str = ""
    phone: str = ""
    vat_id: str = ""
    tax_number: str = ""
    contact_person: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Party:
        """Create a party from a dictionary, ignoring unknown keys."""
        return cls(**_pick(cls, data))

    @property
    def address_ok(self) -> bool:
        """bool: Name and a complete postal address are present."""
        return bool(self.name and self.street and self.postcode and self.city)


@dataclass
class LineItem:
    """One position of a quote or contract."""

    description: str
    quantity: float
    unit: str
    unit_price: float
    vat_rate: float
    optional: bool = False

    @property
    def net(self) -> Decimal:
        """Decimal: Net line amount rounded to cents."""
        return quantize(to_decimal(self.quantity) * to_decimal(self.unit_price))


@dataclass(frozen=True)
class Totals:
    """Totals of a document.

    ``subtotal`` is the net sum before the discount, ``net`` after the discount.
    ``vat_groups`` maps ``rate -> (taxable basis, tax)``.
    """

    subtotal: Decimal
    discount: Decimal
    net: Decimal
    tax: Decimal
    gross: Decimal
    vat_groups: dict[Decimal, tuple[Decimal, Decimal]]


def compute_totals(items: list[LineItem], discount_pct: float = 0.0) -> Totals:
    """Compute net, discount, VAT and gross. Optional positions are not part of the sums."""
    basis: dict[Decimal, Decimal] = {}
    for item in items:
        if item.optional:
            continue
        rate = to_decimal(item.vat_rate)
        basis[rate] = basis.get(rate, Decimal("0")) + item.net
    factor = Decimal("1") - to_decimal(discount_pct) / 100
    groups: dict[Decimal, tuple[Decimal, Decimal]] = {}
    for rate, amount in sorted(basis.items(), reverse=True):
        after = quantize(amount * factor)
        groups[rate] = (after, quantize(after * rate / 100))
    subtotal = sum(basis.values(), Decimal("0"))
    net = sum((b for b, _ in groups.values()), Decimal("0"))
    tax = sum((t for _, t in groups.values()), Decimal("0"))
    return Totals(subtotal, subtotal - net, net, tax, net + tax, groups)


@dataclass
class BusinessProfile:
    """Own business data and defaults."""

    seller: Party = field(
        default_factory=lambda: Party(
            name="Dr.-Ing. Diyar Altinses", contact_person="Dr.-Ing. Diyar Altinses"
        )
    )
    iban: str = ""
    bic: str = ""
    bank_name: str = ""
    quote_prefix: str = "AN"
    contract_prefix: str = "VT"
    valid_days: int = 30
    payment_days: int = 14
    jurisdiction: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a JSON-compatible dictionary."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BusinessProfile:
        """Create a profile from a dictionary, ignoring unknown keys."""
        data = dict(data)
        seller = Party.from_dict(data.pop("seller", {}))
        return cls(seller=seller, **_pick(cls, data))


# --------------------------------------------------------------------------- quote
@dataclass
class Quote:
    """A quote (Angebot)."""

    number: str
    issue_date: date
    valid_until: date
    seller: Party
    buyer: Party
    items: list[LineItem]
    subject: str = ""
    intro: str = ""
    closing: str = ""
    payment_terms: str = ""
    delivery: str = ""
    discount_pct: float = 0.0
    currency: str = "EUR"
    iban: str = ""
    bic: str = ""
    bank_name: str = ""
    status: str = "Entwurf"
    contract_number: str = ""
    created_at: str = ""
    updated_at: str = ""

    @property
    def totals(self) -> Totals:
        """Totals: Computed totals of all non-optional positions."""
        return compute_totals(self.items, self.discount_pct)

    @property
    def optional_net(self) -> Decimal:
        """Decimal: Net sum of the optional positions (before discount)."""
        return sum((i.net for i in self.items if i.optional), Decimal("0"))

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a JSON-compatible dictionary."""
        data = asdict(self)
        for key in ("issue_date", "valid_until"):
            data[key] = getattr(self, key).isoformat()
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Quote:
        """Deserialise from :meth:`to_dict` output."""
        data = dict(data)
        for key in ("issue_date", "valid_until"):
            data[key] = date.fromisoformat(data[key])
        data["seller"] = Party.from_dict(data["seller"])
        data["buyer"] = Party.from_dict(data["buyer"])
        data["items"] = [LineItem(**_pick(LineItem, i)) for i in data["items"]]
        return cls(**_pick(cls, data))

    def index_row(self) -> dict[str, Any]:
        """Flat summary row for the CSV index."""
        t = self.totals
        return {
            "number": self.number, "issue_date": self.issue_date.isoformat(),
            "valid_until": self.valid_until.isoformat(), "buyer": self.buyer.name,
            "buyer_country": self.buyer.country, "subject": self.subject,
            "positions": len(self.items), "net": float(t.net), "tax": float(t.tax),
            "gross": float(t.gross), "currency": self.currency, "status": self.status,
            "contract_number": self.contract_number, "created_at": self.created_at,
            "updated_at": self.updated_at,
        }  # fmt: skip


# --------------------------------------------------------------------------- contract
@dataclass
class Contract:
    """A contract (Vertrag) with term, fees and clauses."""

    number: str
    type: str
    title: str
    start_date: date
    seller: Party
    buyer: Party
    items: list[LineItem] = field(default_factory=list)
    term_months: int = 12  # 0 = unbefristet
    notice_days: int = 30
    auto_renew: bool = True
    renew_months: int = 12
    billing: str = "Monatlich"
    preamble: str = ""
    clauses: list[dict[str, str]] = field(default_factory=list)
    extra: str = ""
    quote_number: str = ""
    payment_days: int = 14
    jurisdiction: str = ""
    currency: str = "EUR"
    status: str = "Entwurf"
    created_at: str = ""
    updated_at: str = ""

    @property
    def end_date(self) -> date | None:
        """date or None: Last day of the first term (``None`` if unbefristet)."""
        if self.term_months <= 0:
            return None
        return add_months(self.start_date, self.term_months) - timedelta(days=1)

    def current_end(self, today: date | None = None) -> date | None:
        """date or None: End of the term running today (auto-renewal considered)."""
        end = self.end_date
        if end is None:
            return None
        return roll_end(end, self.renew_months, self.auto_renew, today or date.today())

    def notice_deadline(self, today: date | None = None) -> date | None:
        """date or None: Last day to give notice for the current term."""
        end = self.current_end(today)
        return end - timedelta(days=self.notice_days) if end else None

    @property
    def totals(self) -> Totals:
        """Totals: Fees of one billing period."""
        return compute_totals(self.items)

    @property
    def periods(self) -> Decimal:
        """Decimal: Number of billing periods in the first term."""
        per_year = BILLING.get(self.billing, 0)
        if per_year == 0:
            return Decimal("1")
        months = self.term_months or 12
        return Decimal(months) * Decimal(per_year) / Decimal(12)

    @property
    def total_value(self) -> Decimal:
        """Decimal: Net value of the first term (unbefristet: first 12 months)."""
        return quantize(self.totals.net * self.periods)

    @property
    def annual_value(self) -> Decimal:
        """Decimal: Net value per year."""
        months = self.term_months or 12
        return quantize(self.total_value * Decimal(12) / Decimal(months))

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a JSON-compatible dictionary."""
        data = asdict(self)
        data["start_date"] = self.start_date.isoformat()
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Contract:
        """Deserialise from :meth:`to_dict` output."""
        data = dict(data)
        data["start_date"] = date.fromisoformat(data["start_date"])
        data["seller"] = Party.from_dict(data["seller"])
        data["buyer"] = Party.from_dict(data["buyer"])
        data["items"] = [LineItem(**_pick(LineItem, i)) for i in data.get("items", [])]
        return cls(**_pick(cls, data))

    def index_row(self) -> dict[str, Any]:
        """Flat summary row for the CSV index."""
        end = self.end_date
        return {
            "number": self.number, "type": self.type, "title": self.title,
            "buyer": self.buyer.name, "buyer_country": self.buyer.country,
            "start_date": self.start_date.isoformat(), "end_date": end.isoformat() if end else "",
            "term_months": self.term_months, "auto_renew": bool(self.auto_renew),
            "renew_months": self.renew_months, "notice_days": self.notice_days,
            "billing": self.billing, "annual_value": float(self.annual_value),
            "total_value": float(self.total_value), "status": self.status,
            "quote_number": self.quote_number, "created_at": self.created_at,
            "updated_at": self.updated_at,
        }  # fmt: skip
