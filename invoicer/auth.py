"""Password login with PBKDF2 hashing, global lockout and session expiry."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time

import streamlit as st

from invoicer import ui
from invoicer.config import AuthSettings

ALGORITHM = "pbkdf2_sha256"
DEFAULT_ITERATIONS = 600_000
MAX_ATTEMPTS = 5
LOCKOUT_SECONDS = 300


def hash_password(password: str, iterations: int = DEFAULT_ITERATIONS) -> str:
    """Hash a password with PBKDF2-HMAC-SHA256.

    Parameters
    ----------
    password : str
        Plain-text password.
    iterations : int, optional
        PBKDF2 iteration count.

    Returns
    -------
    str
        ``pbkdf2_sha256$<iterations>$<salt>$<hexdigest>``.
    """
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), iterations).hex()
    return f"{ALGORITHM}${iterations}${salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    """Verify a password against a stored hash in constant time.

    Parameters
    ----------
    password : str
        Candidate password.
    stored : str
        Value produced by :func:`hash_password`.

    Returns
    -------
    bool
        ``True`` if the password matches.
    """
    try:
        algorithm, iterations, salt, expected = stored.split("$")
        if algorithm != ALGORITHM:
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), salt.encode(), int(iterations)
        ).hex()
    except ValueError:
        return False
    return hmac.compare_digest(digest, expected)


@st.cache_resource
def _attempt_state() -> dict[str, float]:
    """Process-wide failed-login counter shared by all sessions."""
    return {"failures": 0.0, "locked_until": 0.0}


def is_authenticated(cfg: AuthSettings) -> bool:
    """Check for a valid, non-expired login in the current session.

    Parameters
    ----------
    cfg : AuthSettings
        Login configuration.

    Returns
    -------
    bool
        ``True`` if the user is logged in.
    """
    stamp = st.session_state.get("auth_ts")
    if stamp is None:
        return False
    if time.time() - stamp > cfg.session_hours * 3600:
        logout()
        return False
    return True


def logout() -> None:
    """Clear the session."""
    st.session_state.clear()


def login_screen(cfg: AuthSettings) -> None:
    """Render the login page and process the submitted credentials.

    Parameters
    ----------
    cfg : AuthSettings
        Login configuration.
    """
    st.html(
        '<div class="nmm-login-bg"><div class="g"></div><i class="o o1"></i><i class="o o2"></i><i class="o o3"></i>'
    #     '<span class="float" style="left:7%;top:62%;animation-delay:-1s">✓ XML valide</span>'
    #     '<span class="float" style="left:36%;top:14%;animation-delay:-3s">RE-2026-0042</span>'
    #     '<span class="float" style="left:44%;top:80%;animation-delay:-5s">€ 4.280,00 · bezahlt</span>'
    #     '<span class="float" style="left:20%;top:90%;animation-delay:-2s">EN 16931</span></div>'
    )
    left, right = st.columns([1.2, 1], gap="large")
    with left:
        st.html(
            '<div class="nmm-login-hero">' + ui.logo(54, dark=True, sub="Invoicer", word_size=30) +
            '<h1>Nie wieder <em>manuell</em> Rechnungen tippen.</h1>'
            '<p>Rechnungen, die Behörden lesen können: ZUGFeRD und XRechnung in Sekunden, '
            'mit Live-Prüfung, Dashboard und Auswertungen.</p>'
            '<div class="feat"><span style="--i:0">ZUGFeRD · EN 16931</span><span style="--i:1">XRechnung 3.0</span>'
            '<span style="--i:2">Live-Prüfung</span><span style="--i:3">Dashboard &amp; Analysen</span></div></div>'
        )
    with right, st.container(key="loginbox"):
        st.html(
            '<h3>Willkommen zurück</h3><div class="sub">Melde dich an, um deine E-Rechnungen zu verwalten.</div>'
        )
        if not cfg.username or not cfg.password_hash:
            st.error(
                "Kein Login konfiguriert. Erzeuge einen Hash mit "
                "`python scripts/hash_password.py` und trage ihn unter "
                "`[auth]` in den Secrets ein."
            )
            return
        state = _attempt_state()
        wait = int(state["locked_until"] - time.time())
        with st.form("login", border=False):
            user = st.text_input("Benutzername", autocomplete="username")
            pwd = st.text_input("Passwort", type="password", autocomplete="current-password")
            submit = st.form_submit_button(
                "Anmelden", type="primary", width="stretch", disabled=wait > 0,
                icon=":material/lock_open:",
            )
        if wait > 0:
            st.warning(f"Zu viele Versuche. Bitte in {wait} s erneut versuchen.")
            return
        if not submit:
            return
        user_ok = hmac.compare_digest(user.encode(), cfg.username.encode())
        pwd_ok = verify_password(pwd, cfg.password_hash)
        if user_ok and pwd_ok:
            state["failures"] = 0.0
            st.session_state["auth_ts"] = time.time()
            st.rerun()
        state["failures"] += 1
        time.sleep(1.0)
        if state["failures"] >= MAX_ATTEMPTS:
            state.update(failures=0.0, locked_until=time.time() + LOCKOUT_SECONDS)
        st.error("Benutzername oder Passwort stimmt nicht.")
    st.html('<div class="nmm-login-foot">Automatisiert mit NoMoreManual · entwickelt von Dr.-Ing. Diyar Altinses</div>')
