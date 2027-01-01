# Changelog

All notable changes to hunter-shared are documented here. The format
follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
See `RELEASING.md` for how a release is cut.

## [Unreleased]

### Fixed

- Changelog check: corrected the grep pattern so added `Unreleased`
  entries are detected.

### Changed

- Release automation documented: a monthly workflow prepares the
  release PR from the `Unreleased` changelog entries (merge to
  publish; nothing is auto-merged), and a changelog check requires
  every PR to add its `Unreleased` entry (`no-changelog` label for
  docs/CI-only changes). `RELEASING.md` and the PR template updated
  to match; `release.yml` already creates the tag and GitHub
  Release on merge.

## [0.3.0] - 2026-12-20

### Added

- Full-text search engine in `hunter_shared.bridge`: an FTS5 mirror of
  `search_items` (SQLite standard library, `unicode61
  remove_diacritics 2`) kept coherent by triggers, with automatic
  idempotent migration of existing indexes on connect (including a
  one-time `searchable` rebuild). `search_index()` v2 is backwards
  compatible and adds multi-term AND, `"phrase"` and `prefix*` queries,
  case/accent folding, BM25 ranking weighted to title/entities,
  `<mark>`-highlighted `snippet` and `score` on every row, plus optional
  `severities`/`kinds`/`entity_types`/`case_id`/`since`/`until` filters
  and `offset` pagination. Domains, IPs, CVEs and hashes keep matching
  as adjacency phrases. Without FTS5 in the system SQLite it falls back
  to literal substring AND matching.
- `search_count()` and `search_facets()` (producer/severity/kind/entity
  type/case counts within the current query/filter set) and
  `prune_search_items()` (drop a producer's indexed rows that no longer
  exist at the source, by keep-ids or keep-(id, case) pairs), for the
  suite search UI/CLI and per-tool refresh pruning.

### Changed

- The indexed `searchable` text now also includes entity type and label
  and bounded evidence keys/values, so e.g. a hash or CVE that only
  lives in evidence, or searching `domain`, finds the finding.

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
