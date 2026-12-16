"""Persistence in an S3-compatible object store with a local-folder fallback."""

from __future__ import annotations

import io
import json
import re
from pathlib import Path
from typing import Any

import pandas as pd

from invoicer.config import S3Settings
from invoicer.models import BusinessProfile, Invoice, now_iso

INDEX_KEY = "index/invoices.csv"
PROFILE_KEY = "meta/profile.json"
CUSTOMERS_KEY = "meta/customers.json"
INDEX_COLUMNS = [
    "number", "issue_date", "due_date", "service_date", "buyer", "buyer_country",
    "buyer_vat_id", "positions", "net", "tax", "gross", "currency", "status",
    "format", "created_at", "updated_at",
]  # fmt: skip


def _safe(number: str) -> str:
    """Make an invoice number safe for use inside an object key."""
    return re.sub(r"[^A-Za-z0-9_.-]", "_", number)


class Storage:
    """Read and write invoices, the CSV index and metadata.

    Parameters
    ----------
    s3 : S3Settings
        S3 endpoint, region and credentials. If incomplete, files are stored
        in ``local_dir``.
    local_dir : Path, optional
        Fallback directory for local development.
    """

    def __init__(self, s3: S3Settings, local_dir: Path = Path("data")) -> None:
        self._s3 = s3
        self._local = local_dir
        self._client: Any = None
        self._index: pd.DataFrame | None = None
        if s3.configured:
            import boto3
            from botocore.config import Config

            self._client = boto3.client(
                "s3",
                endpoint_url=s3.endpoint_url,
                aws_access_key_id=s3.access_key_id,
                aws_secret_access_key=s3.secret_access_key,
                region_name=s3.region,
                config=Config(
                    signature_version="s3v4",
                    s3={"addressing_style": "path"},  # required by Supabase
                    retries={"max_attempts": 3},
                ),
            )

    @property
    def backend(self) -> str:
        """str: Human-readable name of the active backend."""
        return "S3-Speicher" if self._client else "Lokaler Ordner"

    def _put(self, key: str, data: bytes, content_type: str) -> None:
        """Store ``data`` under ``key``."""
        if self._client:
            self._client.put_object(
                Bucket=self._s3.bucket, Key=key, Body=data, ContentType=content_type
            )
            return
        path = self._local / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def _get(self, key: str) -> bytes | None:
        """Return the object content or ``None`` if it does not exist."""
        if self._client:
            from botocore.exceptions import ClientError

            try:
                obj = self._client.get_object(Bucket=self._s3.bucket, Key=key)
            except ClientError as exc:
                if exc.response["Error"]["Code"] in {"NoSuchKey", "404"}:
                    return None
                raise
            return obj["Body"].read()
        path = self._local / key
        return path.read_bytes() if path.exists() else None

    def _delete(self, key: str) -> None:
        """Delete an object if present."""
        if self._client:
            self._client.delete_object(Bucket=self._s3.bucket, Key=key)
            return
        path = self._local / key
        if path.exists():
            path.unlink()

    def _base(self, number: str) -> str:
        """Key prefix of an invoice."""
        return f"invoices/{_safe(number)}"

    def load_index(self) -> pd.DataFrame:
        """Load the CSV index of all invoices.

        Returns
        -------
        pandas.DataFrame
            One row per invoice; empty with all columns if none exist.
        """
        if self._index is None:
            raw = self._get(INDEX_KEY)
            if raw:
                self._index = pd.read_csv(io.BytesIO(raw), keep_default_na=False)
            else:
                self._index = pd.DataFrame(columns=INDEX_COLUMNS)
        return self._index.copy()

    def _save_index(self, frame: pd.DataFrame) -> None:
        """Persist the index and refresh the cache."""
        frame = frame.sort_values("number").reset_index(drop=True)
        self._put(INDEX_KEY, frame.to_csv(index=False).encode(), "text/csv")
        self._index = frame

    def next_number(self, prefix: str, year: int) -> str:
        """Create the next free invoice number ``PREFIX-YYYY-NNNN``.

        Parameters
        ----------
        prefix : str
            Number prefix, e.g. ``"RE"``.
        year : int
            Year of issue.

        Returns
        -------
        str
            Unused invoice number.
        """
        stem = f"{prefix}-{year}-"
        used = [
            int(n[len(stem):])
            for n in self.load_index()["number"].astype(str)
            if n.startswith(stem) and n[len(stem):].isdigit()
        ]  # fmt: skip
        return f"{stem}{max(used, default=0) + 1:04d}"

    def save_invoice(self, invoice: Invoice, pdf: bytes, xml: bytes) -> None:
        """Store an invoice with its documents and update the index.

        Parameters
        ----------
        invoice : Invoice
            Invoice to persist.
        pdf, xml : bytes
            Rendered PDF and e-invoice XML.
        """
        invoice.created_at = invoice.created_at or now_iso()
        invoice.updated_at = now_iso()
        base = self._base(invoice.number)
        self._put(f"{base}/invoice.pdf", pdf, "application/pdf")
        self._put(f"{base}/invoice.xml", xml, "application/xml")
        self._write_json(invoice)
        self._upsert_index(invoice)

    def _write_json(self, invoice: Invoice) -> None:
        """Write the invoice JSON document."""
        payload = json.dumps(invoice.to_dict(), ensure_ascii=False, indent=2)
        self._put(
            f"{self._base(invoice.number)}/invoice.json",
            payload.encode(),
            "application/json",
        )

    def _upsert_index(self, invoice: Invoice) -> None:
        """Insert or replace the invoice's row in the index."""
        frame = self.load_index()
        frame = frame[frame["number"] != invoice.number]
        row = pd.DataFrame([invoice.index_row()], columns=INDEX_COLUMNS)
        self._save_index(pd.concat([frame, row], ignore_index=True))

    def load_invoice(self, number: str) -> Invoice | None:
        """Load a stored invoice.

        Parameters
        ----------
        number : str
            Invoice number.

        Returns
        -------
        Invoice or None
            The invoice, or ``None`` if it does not exist.
        """
        raw = self._get(f"{self._base(number)}/invoice.json")
        return Invoice.from_dict(json.loads(raw)) if raw else None

    def load_files(self, number: str) -> tuple[bytes | None, bytes | None]:
        """Return the stored ``(pdf, xml)`` of an invoice."""
        base = self._base(number)
        return self._get(f"{base}/invoice.pdf"), self._get(f"{base}/invoice.xml")

    def set_status(self, number: str, status: str) -> None:
        """Change an invoice status without re-rendering its documents.

        Parameters
        ----------
        number : str
            Invoice number.
        status : str
            New status.
        """
        invoice = self.load_invoice(number)
        if invoice is None:
            return
        invoice.status = status
        invoice.updated_at = now_iso()
        self._write_json(invoice)
        self._upsert_index(invoice)

    def delete_invoice(self, number: str) -> None:
        """Delete an invoice, its files and its index row."""
        base = self._base(number)
        for name in ("invoice.json", "invoice.pdf", "invoice.xml"):
            self._delete(f"{base}/{name}")
        frame = self.load_index()
        self._save_index(frame[frame["number"] != number])

    def load_profile(self) -> BusinessProfile:
        """Load business settings, returning defaults if none are saved."""
        raw = self._get(PROFILE_KEY)
        return BusinessProfile.from_dict(json.loads(raw)) if raw else BusinessProfile()

    def save_profile(self, profile: BusinessProfile) -> None:
        """Persist business settings."""
        payload = json.dumps(profile.to_dict(), ensure_ascii=False, indent=2)
        self._put(PROFILE_KEY, payload.encode(), "application/json")

    def load_customers(self) -> list[dict[str, Any]]:
        """Load the saved customer list."""
        raw = self._get(CUSTOMERS_KEY)
        return json.loads(raw) if raw else []

    def save_customers(self, customers: list[dict[str, Any]]) -> None:
        """Persist the customer list."""
        payload = json.dumps(customers, ensure_ascii=False, indent=2)
        self._put(CUSTOMERS_KEY, payload.encode(), "application/json")
