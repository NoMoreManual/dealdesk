"""Domain models and money arithmetic for invoices."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

CENT = Decimal("0.01")

UNITS: dict[str, str] = {
    "Stück": "C62",
    "Stunde": "HUR",
    "Tag": "DAY",
    "Monat": "MON",
    "Pauschale": "LS",
    "Kilometer": "KMT",
}
VAT_OPTIONS: dict[str, Decimal] = {
    "19 %": Decimal("19"),
    "7 %": Decimal("7"),
    "0 % (steuerfrei)": Decimal("0"),
}
STATUSES: list[str] = ["Entwurf", "Versendet", "Bezahlt", "Storniert"]
FORMATS: dict[str, str] = {
    "zugferd": "ZUGFeRD (PDF mit XML)",
    "xrechnung": "XRechnung (XML)",
}
COUNTRIES: dict[str, str] = {
    "DE": "Deutschland",
    "AT": "Österreich",
    "CH": "Schweiz",
    "NL": "Niederlande",
    "FR": "Frankreich",
    "IT": "Italien",
    "ES": "Spanien",
    "PL": "Polen",
    "BE": "Belgien",
    "LU": "Luxemburg",
    "DK": "Dänemark",
    "SE": "Schweden",
    "CZ": "Tschechien",
    "GB": "Vereinigtes Königreich",
    "US": "USA",
}


def to_decimal(value: Any) -> Decimal:
    """Convert a number-like value to :class:`~decimal.Decimal`.

    Parameters
    ----------
    value : Any
        Float, int, str or Decimal.

    Returns
    -------
    Decimal
        Exact decimal representation (floats go through ``str``).
    """
    return value if isinstance(value, Decimal) else Decimal(str(value))


def quantize(value: Decimal) -> Decimal:
    """Round half-up to cents.

    Parameters
    ----------
    value : Decimal
        Amount to round.

    Returns
    -------
    Decimal
        Amount with two decimal places.
    """
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def fmt_money(value: Decimal | float, currency: str = "EUR") -> str:
    """Format an amount in German notation.

    Parameters
    ----------
    value : Decimal or float
        Amount to format.
    currency : str, optional
        ISO currency code.

    Returns
    -------
    str
        For example ``"1.234,50 €"``.
    """
    text = f"{to_decimal(value):,.2f}"
    text = text.replace(",", "\0").replace(".", ",").replace("\0", ".")
    return f"{text} {'€' if currency == 'EUR' else currency}"


def fmt_date(value: date) -> str:
    """Format a date as ``DD.MM.YYYY``.

    Parameters
    ----------
    value : date
        Date to format.

    Returns
    -------
    str
        German date string.
    """
    return value.strftime("%d.%m.%Y")


def _pick(cls: type, data: dict[str, Any]) -> dict[str, Any]:
    """Filter ``data`` down to the dataclass fields of ``cls``."""
    names = {f.name for f in fields(cls)}
    return {k: v for k, v in data.items() if k in names}


@dataclass
class Party:
    """Seller or buyer.

    Attributes
    ----------
    name : str
        Legal name.
    street, postcode, city : str
        Postal address.
    country : str
        ISO 3166-1 alpha-2 code.
    email, phone : str
        Contact channels.
    vat_id : str
        EU VAT id (``USt-IdNr.``).
    tax_number : str
        National tax number (``Steuernummer``), sellers only.
    contact_person : str
        Named contact (mandatory for XRechnung sellers).
    buyer_reference : str
        Leitweg-ID or buyer reference (buyers only).
    """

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
    buyer_reference: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Party:
        """Create a party from a dictionary, ignoring unknown keys."""
        return cls(**_pick(cls, data))


@dataclass
class LineItem:
    """Invoice position.

    Attributes
    ----------
    description : str
        Service or product description.
    quantity : float
        Billed quantity.
    unit : str
        UN/ECE Rec. 20 unit code.
    unit_price : float
        Net price per unit.
    vat_rate : float
        VAT percentage.
    """

    description: str
    quantity: float
    unit: str
    unit_price: float
    vat_rate: float

    @property
    def net(self) -> Decimal:
        """Decimal: Net line amount rounded to cents."""
        return quantize(to_decimal(self.quantity) * to_decimal(self.unit_price))


@dataclass(frozen=True)
class Totals:
    """Invoice totals.

    Attributes
    ----------
    net, tax, gross : Decimal
        Summed amounts.
    vat_groups : dict
        Mapping ``rate -> (taxable basis, tax amount)``.
    """

    net: Decimal
    tax: Decimal
    gross: Decimal
    vat_groups: dict[Decimal, tuple[Decimal, Decimal]]


def compute_totals(items: list[LineItem]) -> Totals:
    """Compute net, VAT and gross per EN 16931 rounding rules.

    Parameters
    ----------
    items : list of LineItem
        Invoice positions.

    Returns
    -------
    Totals
        Totals including the VAT breakdown per rate.
    """
    basis: dict[Decimal, Decimal] = {}
    for item in items:
        rate = to_decimal(item.vat_rate)
        basis[rate] = basis.get(rate, Decimal("0")) + item.net
    groups = {
        rate: (amount, quantize(amount * rate / 100))
        for rate, amount in sorted(basis.items(), reverse=True)
    }
    net = sum((b for b, _ in groups.values()), Decimal("0"))
    tax = sum((t for _, t in groups.values()), Decimal("0"))
    return Totals(net=net, tax=tax, gross=net + tax, vat_groups=groups)


@dataclass
class BusinessProfile:
    """Own business data and defaults.

    Attributes
    ----------
    seller : Party
        Issuer of invoices.
    iban, bic, bank_name : str
        Bank details for payments.
    invoice_prefix : str
        Prefix of generated invoice numbers.
    payment_days : int
        Default payment term.
    exemption_note : str
        Legal note printed for 0 % positions.
    """

    seller: Party = field(
        default_factory=lambda: Party(
            name="Dr.-Ing. Diyar Altinses", contact_person="Dr.-Ing. Diyar Altinses"
        )
    )
    iban: str = ""
    bic: str = ""
    bank_name: str = ""
    invoice_prefix: str = "RE"
    payment_days: int = 14
    exemption_note: str = "Kein Ausweis von Umsatzsteuer gemäß § 19 UStG."

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a JSON-compatible dictionary."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BusinessProfile:
        """Create a profile from a dictionary, ignoring unknown keys."""
        data = dict(data)
        seller = Party.from_dict(data.pop("seller", {}))
        return cls(seller=seller, **_pick(cls, data))


@dataclass
class Invoice:
    """Complete invoice document.

    Attributes
    ----------
    number : str
        Unique invoice number.
    issue_date, due_date, service_date : date
        Issue, payment due and delivery/service date.
    seller, buyer : Party
        Invoice parties.
    items : list of LineItem
        Positions.
    currency : str
        ISO 4217 code.
    iban, bic, bank_name : str
        Payment details.
    exemption_note : str
        Reason text for 0 % VAT.
    notes, order_reference : str
        Free text and buyer order number.
    status : str
        One of :data:`STATUSES`.
    format : str
        ``"zugferd"`` or ``"xrechnung"``.
    created_at, updated_at : str
        ISO timestamps.
    """

    number: str
    issue_date: date
    due_date: date
    service_date: date
    seller: Party
    buyer: Party
    items: list[LineItem]
    currency: str = "EUR"
    iban: str = ""
    bic: str = ""
    bank_name: str = ""
    exemption_note: str = ""
    notes: str = ""
    order_reference: str = ""
    status: str = "Entwurf"
    format: str = "zugferd"
    created_at: str = ""
    updated_at: str = ""

    @property
    def totals(self) -> Totals:
        """Totals: Computed totals of all positions."""
        return compute_totals(self.items)

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a JSON-compatible dictionary."""
        data = asdict(self)
        for key in ("issue_date", "due_date", "service_date"):
            data[key] = getattr(self, key).isoformat()
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Invoice:
        """Deserialise from :meth:`to_dict` output."""
        data = dict(data)
        for key in ("issue_date", "due_date", "service_date"):
            data[key] = date.fromisoformat(data[key])
        data["seller"] = Party.from_dict(data["seller"])
        data["buyer"] = Party.from_dict(data["buyer"])
        data["items"] = [LineItem(**_pick(LineItem, i)) for i in data["items"]]
        return cls(**_pick(cls, data))

    def index_row(self) -> dict[str, Any]:
        """Summary row for the CSV index used in analyses.

        Returns
        -------
        dict
            Flat record with the most important invoice figures.
        """
        totals = self.totals
        return {
            "number": self.number,
            "issue_date": self.issue_date.isoformat(),
            "due_date": self.due_date.isoformat(),
            "service_date": self.service_date.isoformat(),
            "buyer": self.buyer.name,
            "buyer_country": self.buyer.country,
            "buyer_vat_id": self.buyer.vat_id,
            "positions": len(self.items),
            "net": float(totals.net),
            "tax": float(totals.tax),
            "gross": float(totals.gross),
            "currency": self.currency,
            "status": self.status,
            "format": self.format,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


def now_iso() -> str:
    """Return the current UTC time as ISO string without microseconds."""
    return datetime.now(UTC).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")
