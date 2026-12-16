"""Runtime configuration from environment variables or Streamlit secrets."""

from __future__ import annotations

import os
from dataclasses import dataclass

import streamlit as st


def _secret(section: str, key: str, default: str = "") -> str:
    """Read a configuration value.

    Environment variables named ``SECTION_KEY`` take precedence over
    ``st.secrets[section][key]``.

    Parameters
    ----------
    section : str
        Secrets section, e.g. ``"s3"``.
    key : str
        Key inside the section.
    default : str, optional
        Value returned when nothing is configured.

    Returns
    -------
    str
        The configured value or ``default``.
    """
    env_name = f"{section}_{key}".upper()
    if env_name in os.environ:
        return os.environ[env_name]
    try:
        return str(st.secrets[section][key])
    except (KeyError, FileNotFoundError):
        return default


@dataclass(frozen=True)
class AuthSettings:
    """Login configuration.

    Attributes
    ----------
    username : str
        Accepted user name.
    password_hash : str
        PBKDF2 hash created by ``scripts/hash_password.py``.
    session_hours : float
        Hours until a login expires.
    """

    username: str
    password_hash: str
    session_hours: float = 8.0


@dataclass(frozen=True)
class S3Settings:
    """Connection details of an S3-compatible object store.

    Works with AWS S3, Supabase Storage, Cloudflare R2, MinIO and others.

    Attributes
    ----------
    endpoint_url : str
        S3 endpoint, e.g. ``https://<project>.storage.supabase.co/storage/v1/s3``.
    region : str
        Signing region, e.g. ``eu-central-1`` (``auto`` for Cloudflare R2).
    access_key_id : str
        Access key.
    secret_access_key : str
        Secret key.
    bucket : str
        Bucket name.
    """

    endpoint_url: str
    region: str
    access_key_id: str
    secret_access_key: str
    bucket: str

    @property
    def configured(self) -> bool:
        """bool: Whether all required values are present."""
        return all((self.endpoint_url, self.access_key_id, self.secret_access_key, self.bucket))


@dataclass(frozen=True)
class AppSettings:
    """Aggregated application settings.

    Attributes
    ----------
    auth : AuthSettings
        Login configuration.
    s3 : S3Settings
        Object storage configuration.
    """

    auth: AuthSettings
    s3: S3Settings


def _load_s3() -> S3Settings:
    """Read the ``[s3]`` section; fall back to a legacy ``[r2]`` block.

    Returns
    -------
    S3Settings
        Storage settings. For ``[r2]`` the endpoint is built from ``account_id``
        and the region is ``auto``.
    """
    endpoint = _secret("s3", "endpoint_url")
    access = _secret("s3", "access_key_id")
    secret = _secret("s3", "secret_access_key")
    bucket = _secret("s3", "bucket")
    region = _secret("s3", "region")
    if not any((endpoint, access, secret, bucket)):
        account = _secret("r2", "account_id")
        endpoint = f"https://{account}.r2.cloudflarestorage.com" if account else ""
        access = _secret("r2", "access_key_id")
        secret = _secret("r2", "secret_access_key")
        bucket = _secret("r2", "bucket")
        region = region or ("auto" if account else "")
    return S3Settings(
        endpoint_url=endpoint.strip().rstrip("/"),
        region=region.strip() or "us-east-1",
        access_key_id=access.strip(),
        secret_access_key=secret.strip(),
        bucket=bucket.strip(),
    )


def load_settings() -> AppSettings:
    """Load all settings.

    Returns
    -------
    AppSettings
        Immutable settings object.
    """
    hours = _secret("auth", "session_hours", "8")
    return AppSettings(
        auth=AuthSettings(
            username=_secret("auth", "username"),
            password_hash=_secret("auth", "password_hash"),
            session_hours=float(hours) if hours else 8.0,
        ),
        s3=_load_s3(),
    )
