"""Persistence in an S3-compatible object store with a local-folder fallback."""

from __future__ import annotations

import io
import json
import re
from pathlib import Path
from typing import Any

import pandas as pd

from dealdesk.config import S3Settings
from dealdesk.models import (
    CONTRACT_COLUMNS,
    QUOTE_COLUMNS,
    BusinessProfile,
    Contract,
    Quote,
    now_iso,
)
from dealdesk.templates import DEFAULT_BLOCKS

PROFILE_KEY = "meta/profile.json"
CUSTOMERS_KEY = "meta/customers.json"
BLOCKS_KEY = "meta/blocks.json"

KINDS = {
    "quote": {"index": "index/quotes.csv", "folder": "quotes", "columns": QUOTE_COLUMNS},
    "contract": {"index": "index/contracts.csv", "folder": "contracts", "columns": CONTRACT_COLUMNS},
}  # fmt: skip


def _safe(number: str) -> str:
    """Make a document number safe for use inside an object key."""
    return re.sub(r"[^A-Za-z0-9_.-]", "_", number)


class Storage:
    """Read and write quotes, contracts, the CSV indexes and metadata.

    Parameters
    ----------
    s3 : S3Settings
        S3 endpoint, region and credentials. If incomplete, files are stored in
        ``local_dir``.
    local_dir : Path, optional
        Fallback directory for local development.
    """

    def __init__(self, s3: S3Settings, local_dir: Path = Path("data")) -> None:
        self._s3 = s3
        self._local = local_dir
        self._client: Any = None
        self._index: dict[str, pd.DataFrame] = {}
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

    # ------------------------------------------------------------------ raw objects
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

    def _base(self, kind: str, number: str) -> str:
        """Key prefix of a document."""
        return f"{KINDS[kind]['folder']}/{_safe(number)}"

    # ------------------------------------------------------------------ indexes
    def _load_index(self, kind: str) -> pd.DataFrame:
        """Load (and cache) the CSV index of one document kind."""
        if kind not in self._index:
            raw = self._get(KINDS[kind]["index"])
            if raw:
                self._index[kind] = pd.read_csv(io.BytesIO(raw), keep_default_na=False)
            else:
                self._index[kind] = pd.DataFrame(columns=KINDS[kind]["columns"])
        return self._index[kind].copy()

    def _save_index(self, kind: str, frame: pd.DataFrame) -> None:
        """Persist an index and refresh the cache."""
        frame = frame.sort_values("number").reset_index(drop=True)
        self._put(KINDS[kind]["index"], frame.to_csv(index=False).encode(), "text/csv")
        self._index[kind] = frame

    def _upsert(self, kind: str, row: dict[str, Any], number: str) -> None:
        """Insert or replace the row of a document."""
        frame = self._load_index(kind)
        frame = frame[frame["number"] != number]
        new = pd.DataFrame([row], columns=KINDS[kind]["columns"])
        self._save_index(kind, new if frame.empty else pd.concat([frame, new], ignore_index=True))

    def load_quotes(self) -> pd.DataFrame:
        """DataFrame: One row per quote (empty with all columns if none exist)."""
        return self._load_index("quote")

    def load_contracts(self) -> pd.DataFrame:
        """DataFrame: One row per contract (empty with all columns if none exist)."""
        return self._load_index("contract")

    def next_number(self, kind: str, prefix: str, year: int) -> str:
        """Create the next free number ``PREFIX-YYYY-NNNN`` for ``"quote"`` or ``"contract"``."""
        stem = f"{prefix}-{year}-"
        used = [
            int(n[len(stem):])
            for n in self._load_index(kind)["number"].astype(str)
            if n.startswith(stem) and n[len(stem):].isdigit()
        ]  # fmt: skip
        return f"{stem}{max(used, default=0) + 1:04d}"

    # ------------------------------------------------------------------ quotes
    def _write_quote_json(self, quote: Quote) -> None:
        payload = json.dumps(quote.to_dict(), ensure_ascii=False, indent=2)
        self._put(f"{self._base('quote', quote.number)}/quote.json", payload.encode(), "application/json")

    def save_quote(self, quote: Quote, pdf: bytes, docx: bytes) -> None:
        """Store a quote with its PDF and Word file and update the index."""
        quote.created_at = quote.created_at or now_iso()
        quote.updated_at = now_iso()
        base = self._base("quote", quote.number)
        self._put(f"{base}/quote.pdf", pdf, "application/pdf")
        self._put(f"{base}/quote.docx", docx, _DOCX)
        self._write_quote_json(quote)
        self._upsert("quote", quote.index_row(), quote.number)

    def load_quote(self, number: str) -> Quote | None:
        """Load a stored quote or ``None``."""
        raw = self._get(f"{self._base('quote', number)}/quote.json")
        return Quote.from_dict(json.loads(raw)) if raw else None

    def load_quote_files(self, number: str) -> tuple[bytes | None, bytes | None]:
        """Return the stored ``(pdf, docx)`` of a quote."""
        base = self._base("quote", number)
        return self._get(f"{base}/quote.pdf"), self._get(f"{base}/quote.docx")

    def set_quote_status(self, number: str, status: str) -> None:
        """Change a quote status without re-rendering its files."""
        quote = self.load_quote(number)
        if quote is None:
            return
        quote.status = status
        quote.updated_at = now_iso()
        self._write_quote_json(quote)
        self._upsert("quote", quote.index_row(), number)

    def _set_quote_contract(self, number: str, contract_number: str) -> None:
        """Link (or unlink) a contract on a quote."""
        quote = self.load_quote(number)
        if quote is None:
            return
        quote.contract_number = contract_number
        quote.updated_at = now_iso()
        self._write_quote_json(quote)
        self._upsert("quote", quote.index_row(), number)

    def delete_quote(self, number: str) -> None:
        """Delete a quote, its files and its index row."""
        base = self._base("quote", number)
        for name in ("quote.json", "quote.pdf", "quote.docx"):
            self._delete(f"{base}/{name}")
        frame = self._load_index("quote")
        self._save_index("quote", frame[frame["number"] != number])

    # ------------------------------------------------------------------ contracts
    def _write_contract_json(self, contract: Contract) -> None:
        payload = json.dumps(contract.to_dict(), ensure_ascii=False, indent=2)
        self._put(f"{self._base('contract', contract.number)}/contract.json", payload.encode(), "application/json")

    def save_contract(self, contract: Contract, pdf: bytes, docx: bytes) -> None:
        """Store a contract with its PDF and Word file and update both indexes."""
        contract.created_at = contract.created_at or now_iso()
        contract.updated_at = now_iso()
        base = self._base("contract", contract.number)
        self._put(f"{base}/contract.pdf", pdf, "application/pdf")
        self._put(f"{base}/contract.docx", docx, _DOCX)
        self._write_contract_json(contract)
        self._upsert("contract", contract.index_row(), contract.number)
        if contract.quote_number:
            self._set_quote_contract(contract.quote_number, contract.number)

    def load_contract(self, number: str) -> Contract | None:
        """Load a stored contract or ``None``."""
        raw = self._get(f"{self._base('contract', number)}/contract.json")
        return Contract.from_dict(json.loads(raw)) if raw else None

    def load_contract_files(self, number: str) -> tuple[bytes | None, bytes | None]:
        """Return the stored ``(pdf, docx)`` of a contract."""
        base = self._base("contract", number)
        return self._get(f"{base}/contract.pdf"), self._get(f"{base}/contract.docx")

    def set_contract_status(self, number: str, status: str) -> None:
        """Change a contract status without re-rendering its files."""
        contract = self.load_contract(number)
        if contract is None:
            return
        contract.status = status
        contract.updated_at = now_iso()
        self._write_contract_json(contract)
        self._upsert("contract", contract.index_row(), number)

    def delete_contract(self, number: str) -> None:
        """Delete a contract, its files and its index row; unlink the quote."""
        contract = self.load_contract(number)
        base = self._base("contract", number)
        for name in ("contract.json", "contract.pdf", "contract.docx"):
            self._delete(f"{base}/{name}")
        frame = self._load_index("contract")
        self._save_index("contract", frame[frame["number"] != number])
        if contract and contract.quote_number:
            self._set_quote_contract(contract.quote_number, "")

    # ------------------------------------------------------------------ metadata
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

    def load_blocks(self) -> list[dict[str, str]]:
        """Load the text-block library (defaults if none are saved)."""
        raw = self._get(BLOCKS_KEY)
        return json.loads(raw) if raw else [dict(b) for b in DEFAULT_BLOCKS]

    def save_blocks(self, blocks: list[dict[str, str]]) -> None:
        """Persist the text-block library."""
        payload = json.dumps(blocks, ensure_ascii=False, indent=2)
        self._put(BLOCKS_KEY, payload.encode(), "application/json")


_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
