"""Streamlit helpers shared by the Hunter suite.

Streamlit is imported lazily inside each function, so importing this
module (or ``hunter_shared``) never requires Streamlit. Install the
``hunter-shared[ui]`` extra to declare the dependency explicitly.
"""
from __future__ import annotations

import os
import sqlite3

from .bridge import deliveries, list_cases, queue_bundle
from .common import SUITE_APPS, safe_web_url


def t(spanish: str, english: str | None = None) -> str:
    import streamlit as st
    return (english or spanish) if st.session_state.get("ui_language", "es") == "en" else spanish


def setup_page(name: str, subtitle: str, icon: str = "🔎") -> None:
    import streamlit as st
    # Trust the operating system CA store, including managed Windows roots.
    # TLS certificate validation stays enabled for every provider.
    try:
        import truststore
        truststore.inject_into_ssl()
    except ImportError:
        pass  # TLS verification still uses the default CA store.
    st.set_page_config(page_title=f"{name} · Hunter Suite", page_icon=icon,
                       layout="wide", initial_sidebar_state="expanded")
    st.markdown("""<style>
      .block-container {max-width:1450px;padding-top:2rem;padding-bottom:3rem;}
      h1 {letter-spacing:-.04em;} h2 {letter-spacing:-.02em;}
      [data-testid="stMetric"] {background:#f5f7fb;border:1px solid #e6eaf2;
        padding:1rem 1.15rem;border-radius:.85rem;}
      [data-testid="stMetricLabel"],[data-testid="stMetricValue"] {color:#172033!important;}
      [data-testid="stMetricLabel"] {font-size:.9rem;}
      [data-testid="stSidebar"] [role="radiogroup"] {gap:.15rem;}
      [data-testid="stSidebar"] [data-testid="stRadio"] label {border-radius:.5rem;padding:.3rem .5rem;}
      [data-testid="stSidebar"] [data-testid="stRadio"] label:has(input:checked) {
        background:rgba(248,75,92,.14);outline:1px solid rgba(248,75,92,.5);}
      .hunter-eyebrow {color:#ff7584;font-size:.78rem;letter-spacing:.15em;font-weight:650;}
      @media(max-width:640px) {.block-container{padding:1rem .8rem 2rem;}}
    </style>""", unsafe_allow_html=True)
    st.sidebar.selectbox("🌐 Idioma / Language", ["es", "en"], key="ui_language",
                         format_func=lambda value: "Español" if value == "es" else "English")
    st.sidebar.title(f"{icon} {name}")
    st.sidebar.caption("Hunter Suite · " + t("Espacio local de inteligencia", "Local intelligence workspace"))
    st.sidebar.divider()
    with st.sidebar.expander(t("Aplicaciones de la suite", "Suite applications")):
        for app, port in SUITE_APPS:
            if app != name:
                url = safe_web_url(os.environ.get(f"{app.upper()}_URL", f"http://localhost:{port}"))
                if url:
                    st.link_button(app, url, use_container_width=True)
        st.caption(t("Abre cada aplicación antes de seguir su enlace.", "Start each application before following its link."))
    st.markdown('<div class="hunter-eyebrow">HUNTER SUITE / LOCAL WORKSPACE</div>', unsafe_allow_html=True)
    st.title(f"{icon} {name}")
    st.caption(subtitle)


def render_prior_mentions(entity: str, mentions: list[dict],
                          language: str = "es") -> None:
    """Warn in the UI when an entity already appears in the local index."""
    import streamlit as st
    tr = lambda es, en: en if language == "en" else es  # noqa: E731
    if not mentions:
        st.caption(tr(
            f"Sin menciones previas de «{entity}» en el índice compartido local.",
            f"No prior mentions of “{entity}” in the local shared index."))
        return
    st.warning(tr(
        f"«{entity}» ya aparece en {len(mentions)} caso(s)/hallazgo(s) "
        "previos del índice compartido local:",
        f"“{entity}” already appears in {len(mentions)} prior case(s)/"
        "finding(s) in the local shared index:"))
    st.dataframe([{
        tr("Herramienta", "Tool"): row["producer"],
        tr("Caso", "Case"): row["case_label"] or row["case_id"] or "—",
        tr("Hallazgo", "Finding"): row["title"],
        tr("Fuente", "Source"): row["source"] or "—",
        tr("Fecha", "Date"): (row["observed_at"] or row["updated_at"] or "")[:10] or "—",
    } for row in mentions], hide_index=True, width="stretch")
    st.caption(tr(
        "Consulta solo local, sin red. Una coincidencia previa no establece "
        "identidad ni atribución; verifica el contexto original.",
        "Local-only lookup, no network. A prior match does not establish "
        "identity or attribution; verify the original context."))


def render_case_handoff(bundle: dict, key: str = "hunter_handoff", language: str = "es") -> None:
    import streamlit as st
    tr = lambda es, en: en if language == "en" else es
    with st.expander(tr("Añadir al expediente", "Add to case")):
        try:
            cases = list_cases()
            if not cases:
                st.info(tr("Abre CaseHunter y crea un expediente para recibir estos hallazgos.",
                           "Open CaseHunter and create a case to receive these findings."))
                st.link_button("CaseHunter ↗", safe_web_url(os.environ.get("CASEHUNTER_URL", "http://127.0.0.1:8512")) or "http://127.0.0.1:8512")
                return
            names = {case["id"]: case["title"] for case in cases}
            selected = st.selectbox(tr("Expediente de destino", "Destination case"), list(names),
                                    format_func=names.get, key=key + "_case")
            st.caption(tr("El envío queda guardado y se incorpora cuando CaseHunter está abierto. Conserva fuente, fecha e identificadores.",
                          "Delivery is saved and imported while CaseHunter is open. Source, date and identifiers are preserved."))
            if st.button(tr("Enviar a CaseHunter", "Send to CaseHunter"), key=key + "_send", type="primary"):
                delivery_id = queue_bundle(bundle, selected)
                st.success(tr("Envío guardado: ", "Delivery saved: ") + delivery_id[:10])
            latest = deliveries(bundle.get("producer", ""), 3)
            if latest:
                st.dataframe([{tr("Expediente", "Case"): names.get(row["case_id"], row["case_id"]),
                               tr("Estado", "Status"): row["status"], tr("Detalle", "Detail"): row["detail"]}
                              for row in latest], hide_index=True, width="stretch")
        except (ValueError, sqlite3.Error, OSError) as error:
            st.warning(tr("Intercambio no disponible: ", "Interchange unavailable: ") + str(error)[:250])


__all__ = ["t", "setup_page", "render_prior_mentions", "render_case_handoff"]
