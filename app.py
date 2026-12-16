"""Streamlit entry point: login, navigation and page routing."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from dealdesk import auth, ui, views
from dealdesk.analytics import counts
from dealdesk.config import load_settings
from dealdesk.storage import Storage

ICON_FILE = Path(__file__).parent / "dealdesk" / "assets" / "favicon.png"

# label -> (Material icon, page function)
PAGES = {
    "Dashboard": ("space_dashboard", views.dashboard),
    "Pipeline": ("view_kanban", views.pipeline),
    "Angebote": ("request_quote", views.quotes_browse),
    "Angebot erstellen": ("post_add", views.quote_create),
    "Verträge": ("gavel", views.contracts_browse),
    "Vertrag erstellen": ("edit_document", views.contract_create),
    "Kunden": ("groups", views.customers_page),
    "Textbausteine": ("library_books", views.blocks_page),
    "Einstellungen": ("tune", views.settings_page),
}


@st.cache_resource
def get_storage() -> Storage:
    """Create the shared storage backend once per process."""
    return Storage(load_settings().s3)


def main() -> None:
    """Run the application."""
    st.set_page_config(
        page_title="Dealdesk · NoMoreManual",
        page_icon=str(ICON_FILE) if ICON_FILE.exists() else "📝",
        layout="wide",
    )
    ui.inject_css()
    ui.install_runtime()
    settings = load_settings()
    if not auth.is_authenticated(settings.auth):
        auth.login_screen(settings.auth)
        st.stop()
    if "nav_request" in st.session_state:
        st.session_state["nav"] = st.session_state.pop("nav_request")
    if "flash" in st.session_state:
        st.toast(st.session_state.pop("flash"), icon="✅")
    storage = get_storage()
    with st.sidebar:
        ui.sidebar_brand()
        page = st.radio(
            "Navigation", list(PAGES), key="nav", label_visibility="collapsed",
            format_func=lambda p: f":material/{PAGES[p][0]}:  {p}",
        )  # fmt: skip
        ui.sidebar_status(counts(storage.load_quotes(), storage.load_contracts()), storage.backend)
        if st.button("Abmelden", width="stretch", icon=":material/logout:"):
            auth.logout()
            st.rerun()
    PAGES[page][1](storage, storage.load_profile())
    ui.footer()


main()
