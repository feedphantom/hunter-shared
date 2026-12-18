"""Streamlit helpers shared by the Hunter suite.

Streamlit is imported lazily inside each function, so importing this
module (or ``hunter_shared``) never requires Streamlit. Install the
``hunter-shared[ui]`` extra to declare the dependency explicitly.

Suite branding (``BRAND``, ``brand_css``, ``setup_page`` …) also lives
here so all seven apps share one visual system. Each tool checkout
ships only its own ``assets/<slug>-icon.svg`` and ``VERSION`` file;
the helpers resolve them under ``base_dir``. Pass the tool checkout
root explicitly, e.g. from the tool's shim or ``app.py``::

    setup_page("DetectionHunter", subtitle, "🛡️",
               base_dir=Path(__file__).resolve().parent)

``Path(__file__)`` inside this package would point into
``site-packages`` once installed, not at the tool checkout, so it is
never used as a default. When ``base_dir`` is omitted the current
working directory is used (Streamlit is normally launched from the
checkout root); if the icon or ``VERSION`` is not found there, the
page simply renders without them, so ``setup_page(name, subtitle)``
keeps working unchanged.
"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from .bridge import deliveries, list_cases, queue_bundle
from .common import SUITE_APPS, safe_web_url

# --- Suite branding: one visual system for all seven apps.
# Each repository ships only its own assets/<slug>-icon.svg; the accent and
# letter differ per tool, the shape (rounded square + crosshair) is shared.
BRAND = {
    "HunterSuite": {"slug": "huntersuite", "accent": "#ff4b62"},
    "APTHunter": {"slug": "apthunter", "accent": "#a78bfa"},
    "InfoHunter": {"slug": "infohunter", "accent": "#38bdf8"},
    "WatchHunter": {"slug": "watchhunter", "accent": "#fbbf24"},
    "DetectionHunter": {"slug": "detectionhunter", "accent": "#34d399"},
    "CaseHunter": {"slug": "casehunter", "accent": "#fb7185"},
    "ReverseHunter": {"slug": "reversehunter", "accent": "#f97316"},
}
SUITE_URL = "https://github.com/feedphantom/HunterSuite"


def _base_path(base_dir: str | os.PathLike | None) -> Path:
    """Tool checkout root: explicit ``base_dir`` or the working directory."""
    return Path(base_dir).expanduser() if base_dir is not None else Path.cwd()


def brand_icon_path(name: str,
                    base_dir: str | os.PathLike | None = None) -> Path | None:
    """Path to ``<base_dir>/assets/<slug>-icon.svg``, or None if missing."""
    brand = BRAND.get(name)
    if not brand:
        return None
    path = _base_path(base_dir) / "assets" / f"{brand['slug']}-icon.svg"
    return path if path.is_file() else None


def app_version(base_dir: str | os.PathLike | None = None) -> str:
    """Version from ``<base_dir>/VERSION`` ('' if unreadable)."""
    try:
        return (_base_path(base_dir) / "VERSION").read_text(
            encoding="utf-8").strip()
    except OSError:
        return ""


def brand_css(name: str) -> str:
    accent = BRAND.get(name, {}).get("accent", "#ff4b62")
    return f"""<style>
      .block-container {{max-width:1450px;padding-top:4.25rem;padding-bottom:3rem;}}
      h1 {{letter-spacing:-.04em;}} h2 {{letter-spacing:-.02em;}}
      [data-testid="stMetric"] {{background:#25262f;border:1px solid #34363f;
        border-top:3px solid {accent};padding:1rem 1.15rem;border-radius:.85rem;}}
      [data-testid="stMetricLabel"],[data-testid="stMetricValue"] {{color:#f5f7fb!important;}}
      [data-testid="stMetricLabel"] {{font-size:.9rem;}}
      [data-testid="stSidebar"] [role="radiogroup"] {{gap:.15rem;}}
      [data-testid="stSidebar"] [data-testid="stRadio"] label {{border-radius:.5rem;padding:.3rem .5rem;}}
      [data-testid="stSidebar"] [data-testid="stRadio"] label:has(input:checked) {{
        background:rgba(248,75,92,.14);outline:1px solid rgba(248,75,92,.5);}}
      .hunter-eyebrow {{color:{accent};font-size:.78rem;letter-spacing:.15em;font-weight:650;}}
      .hunter-footer {{color:#9aa3b2;font-size:.82rem;border-top:1px solid #34363f;
        padding-top:.8rem;margin-top:2rem;}}
      @media(max-width:640px) {{.block-container{{padding:1rem .8rem 2rem;}}}}
    </style>"""


def t(spanish: str, english: str | None = None) -> str:
    import streamlit as st
    return (english or spanish) if st.session_state.get("ui_language", "es") == "en" else spanish


def render_brand_header(name: str, subtitle: str,
                        base_dir: str | os.PathLike | None = None) -> None:
    """Common header: eyebrow, title, subtitle, version + suite link."""
    import streamlit as st
    version = app_version(base_dir)
    st.markdown('<div class="hunter-eyebrow">HUNTER SUITE / LOCAL WORKSPACE</div>',
                unsafe_allow_html=True)
    st.title(name)
    if subtitle:
        st.caption(subtitle)
    meta = f"v{version} · " if version else ""
    st.caption(meta + t("Parte de la suite Hunter (siete herramientas locales).",
                        "Part of the Hunter suite (seven local-first tools).")
               + f" [HunterSuite]({SUITE_URL})")


def render_brand_footer(name: str,
                        base_dir: str | os.PathLike | None = None) -> None:
    """Common footer. Call once at the end of the page."""
    import streamlit as st
    version = app_version(base_dir)
    label = f"{name} v{version}" if version else name
    st.markdown(
        '<div class="hunter-footer">' + label + " · Hunter Suite · "
        + t("local-first · sin atribución automática · los datos de la demo son sintéticos",
            "local-first · no automatic attribution · demo data is synthetic")
        + "</div>", unsafe_allow_html=True)


def setup_page(name: str, subtitle: str, icon: str = "🔎",
               base_dir: str | os.PathLike | None = None) -> None:
    """Branded page setup: config, dark theme CSS, sidebar and header.

    ``icon`` is the fallback page icon (emoji) used when the tool's
    ``assets/<slug>-icon.svg`` is not found under ``base_dir`` (the
    tool checkout root; defaults to the working directory).
    """
    import streamlit as st
    # Trust the operating system CA store, including managed Windows roots.
    # TLS certificate validation stays enabled for every provider.
    try:
        import truststore
        truststore.inject_into_ssl()
    except ImportError:
        pass  # TLS verification still uses the default CA store.
    icon_path = brand_icon_path(name, base_dir)
    st.set_page_config(page_title=f"{name} · Hunter Suite",
                       page_icon=str(icon_path) if icon_path else icon,
                       layout="wide", initial_sidebar_state="expanded")
    st.markdown(brand_css(name), unsafe_allow_html=True)
    st.sidebar.selectbox("🌐 Idioma / Language", ["es", "en"], key="ui_language",
                         format_func=lambda value: "Español" if value == "es" else "English")
    if icon_path:
        st.sidebar.image(str(icon_path), width=56)
    st.sidebar.title(name)
    version = app_version(base_dir)
    st.sidebar.caption("Hunter Suite" + (f" · v{version}" if version else "") + " · "
                       + t("Espacio local de inteligencia", "Local intelligence workspace"))
    st.sidebar.divider()
    with st.sidebar.expander(t("Aplicaciones de la suite", "Suite applications")):
        for app, port in SUITE_APPS:
            if app != name:
                url = safe_web_url(os.environ.get(f"{app.upper()}_URL", f"http://localhost:{port}"))
                if url:
                    st.link_button(app, url, use_container_width=True)
        st.caption(t("Abre cada aplicación antes de seguir su enlace.", "Start each application before following its link."))
    st.sidebar.caption(t("local-first · datos sintéticos en la demo",
                         "local-first · synthetic demo data"))
    render_brand_header(name, subtitle, base_dir=base_dir)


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


__all__ = [
    "BRAND", "SUITE_URL", "brand_icon_path", "app_version", "brand_css",
    "render_brand_header", "render_brand_footer",
    "t", "setup_page", "render_prior_mentions", "render_case_handoff",
]
