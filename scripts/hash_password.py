"""Create a PBKDF2 hash for the login: ``python scripts/hash_password.py``.

Paste the printed value into ``.streamlit/secrets.toml`` under ``[auth] password_hash``.
"""

from __future__ import annotations

import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dealdesk.auth import hash_password  # noqa: E402


def main() -> None:
    """Ask for a password (twice) and print its hash."""
    first = getpass.getpass("Passwort: ")
    if first != getpass.getpass("Passwort wiederholen: "):
        raise SystemExit("Die Passwörter stimmen nicht überein.")
    if len(first) < 10:
        raise SystemExit("Bitte mindestens 10 Zeichen verwenden.")
    print("\npassword_hash =", f'"{hash_password(first)}"')


if __name__ == "__main__":
    main()
