# hunter-shared

Shared code for the [Hunter suite](https://github.com/feedphantom/HunterSuite):
the bundle contract, the local interchange/search index, the Streamlit
helpers and the report rendering. All seven Hunter repositories consume
this package pinned by full commit SHA; it replaces the
`hunter_common.py` / `hunter_bridge.py` / `ui_states.py` copies every tool used to vendor
and the old shared-code manifest that kept them in sync.

Local-first, like the rest of the suite: the core is standard-library
only, importing the package creates no data and makes no network
requests, and nothing here performs attribution. Prior-mentions is a
read-only local lookup that explicitly does not establish identity.

## Layout

| Module | Contents |
| --- | --- |
| `hunter_shared.common` | `hunter.bundle/v1` contract: `load_bundle`, `make_bundle`, `safe_web_url`, severities, suite app/port list |
| `hunter_shared.bridge` | Local interchange: `HUNTER_SUITE_DIR`, SQLite exchange/search index, case handoff queue, prior-mentions lookup |
| `hunter_shared.ui` | Streamlit helpers and suite branding (`setup_page`, `BRAND`, `brand_css`, header/footer, `t`, handoff/prior-mentions rendering); Streamlit imported lazily |
| `hunter_shared.ui_states` | UI states/accessibility: ES/EN message catalogue, contrast-checked palettes, density/shortcuts, state rendering; Streamlit imported lazily |
| `hunter_shared.reports` | One report template for every tool: printable HTML, Markdown and findings CSV, all with TLP marking |

## Install

Tools pin this package by full commit SHA (version in a comment), so
installation stays a single `pip install -r requirements.txt` and
adopting a shared change is a reviewed, per-tool decision:

```text
# hunter-shared v0.3.0
hunter-shared @ git+https://github.com/feedphantom/hunter-shared.git@<full-commit-sha>
```

Pin by full commit SHA, never by tag or branch: the `v0.3.0` tag is
for humans (release notes, changelog), the SHA is what pip installs.

For local development:

```bash
python -m pip install -e .
python -m unittest discover -s tests -v
```

The optional `hunter-shared[ui]` extra declares Streamlit/truststore;
the core never requires them.

## Suite branding

One visual system for all seven apps lives in `hunter_shared.ui`
(`BRAND`, `brand_css`, `render_brand_header`/`render_brand_footer`).
Each tool checkout ships only its own `assets/<slug>-icon.svg` and
`VERSION` file, so the helpers resolve them under a `base_dir` — the
tool checkout root, passed explicitly because the installed package
cannot know it (`Path(__file__)` would point into `site-packages`):

```python
from pathlib import Path

from hunter_shared.ui import render_brand_footer, setup_page

BASE_DIR = Path(__file__).resolve().parent  # tool checkout root
setup_page("DetectionHunter", subtitle, "🛡️", base_dir=BASE_DIR)
# … page body …
render_brand_footer("DetectionHunter", base_dir=BASE_DIR)
```

`base_dir` defaults to the working directory, and a missing icon or
`VERSION` simply renders without them, so a bare
`setup_page(name, subtitle)` keeps working.

## Search

`hunter_shared.bridge.search_index()` runs on an FTS5 mirror of the local
index (SQLite standard library, `unicode61 remove_diacritics 2`):
whitespace terms are ANDed, `"quoted text"` is a phrase, a trailing `*`
is a prefix, matching folds case and accents, and domains/IPs/CVEs/hashes
keep matching as adjacency phrases. Optional filters narrow by producer,
severity, kind, entity type, case and observed date; rows carry `score`
(BM25, title/entity weighted) and a `<mark>`-highlighted `snippet`.
`search_count()` / `search_facets()` give totals and facet counts for the
same query/filter set, and `prune_search_items()` drops a producer's rows
that no longer exist at the source. Existing indexes migrate
automatically on connect; without FTS5 in the system SQLite, search falls
back to literal substring matching.

## Compatibility contract

Versioned with the package: bundle schema `hunter.bundle/v1`, the
SQLite exchange/search schema, the `HUNTER_SUITE_DIR` environment
variable and the suite port list. Additive changes within a major
version; a breaking schema change bumps the major (minor while
`0.x`) and every tool's changelog records the pin it moved to.

`suite_data_dir()` honours `HUNTER_SUITE_DIR` first, then the
historical sibling-`HunterSuite/data` layout, and only then a
per-user data directory for standalone installs.

## Migration

The migration is complete: HunterSuite, APTHunter, InfoHunter,
WatchHunter, DetectionHunter, CaseHunter and ReverseHunter all install
this package pinned by full commit SHA (currently `v0.3.0`; the pin
SHA is the merge commit of the release PR, recorded in each tool). See
[docs/migration.md](docs/migration.md) for the record of how each tool
moved off the vendored copies and the old manifest, and for the pin-bump
procedure.

Part of the Hunter suite: HunterSuite · APTHunter · InfoHunter ·
WatchHunter · DetectionHunter · CaseHunter · ReverseHunter.
