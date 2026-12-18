# Changelog

All notable changes to hunter-shared are documented here. The format
follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
See `RELEASING.md` for how a release is cut.

## [Unreleased]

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
