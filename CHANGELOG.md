# Changelog

All notable changes to hunter-shared are documented here. The format
follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
See `RELEASING.md` for how a release is cut.

## [Unreleased]

## [0.2.0] - 2026-12-19

### Added

- `hunter_shared.ui_states`: the shared UI states, accessibility and
  appearance helpers (message catalogue ES/EN, contrast-checked
  palettes, density and shortcut conventions, Streamlit state
  rendering), moved from the identical `ui_states.py` copy every tool
  still vendored. Each tool keeps a thin `ui_states.py` shim
  re-exporting this module, so existing imports keep working.
  Streamlit stays lazily imported inside the rendering helpers.

## [0.1.1] - 2026-12-18

### Added

- Suite branding in `hunter_shared.ui`, moved from the copy that had
  stayed local in DetectionHunter's shim: `BRAND` (per-tool slug and
  accent), `SUITE_URL`, `brand_css`, `brand_icon_path`, `app_version`,
  `render_brand_header` and `render_brand_footer`. Each tool resolves
  its own `assets/<slug>-icon.svg` and `VERSION` from its checkout:
  the helpers take an optional `base_dir` (the tool checkout root;
  defaults to the working directory, never to the installed package
  location), and missing assets/version degrade gracefully.

### Changed

- `setup_page(name, subtitle, icon="🔎", base_dir=None)` now renders
  the branded dark theme: accent-coloured eyebrow/metrics, sidebar
  icon and version, suite links, and the common header. The previous
  light theme is gone. Existing calls keep working unchanged;
  `render_brand_footer(name, base_dir=...)` adds the common footer.

## [0.1.0] - 2026-12-18

### Added

- Initial package extracted from the canonical vendored copies
  (`hunter_common.py` / `hunter_bridge.py`, unified across the seven
  Hunter repositories on 2026-12-17), split into
  `hunter_shared.common`, `hunter_shared.bridge` and
  `hunter_shared.ui` (lazy Streamlit import; core stays
  standard-library only).
- `hunter_shared.reports`: shared printable-HTML, Markdown and
  findings-CSV rendering with TLP marking and an explicit
  unverified/no-attribution notice.
- `suite_data_dir()` keeps `HUNTER_SUITE_DIR` and the
  sibling-`HunterSuite/data` layout, with a per-user data directory
  fallback for standalone installs.
