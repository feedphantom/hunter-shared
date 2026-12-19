"""Shared contract, interchange, UI and report code for the Hunter suite.

Importing this package is side-effect free and standard-library only:
Streamlit is imported lazily by ``hunter_shared.ui`` helpers.
"""
from .common import (
    MAX_BUNDLE_BYTES,
    MAX_FINDINGS,
    SCHEMA,
    SEVERITIES,
    SUITE_APPS,
    load_bundle,
    make_bundle,
    safe_web_url,
    utc_now,
)

__version__ = "0.2.0"

__all__ = [
    "__version__",
    "SCHEMA", "MAX_BUNDLE_BYTES", "MAX_FINDINGS", "SEVERITIES", "SUITE_APPS",
    "utc_now", "safe_web_url", "load_bundle", "make_bundle",
]
