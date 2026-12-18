# hunter-shared

Shared code for the [Hunter suite](https://github.com/feedphantom/HunterSuite):
the bundle contract, the local interchange/search index, the Streamlit
helpers and the report rendering that every tool used to vendor as
`hunter_common.py` / `hunter_bridge.py` copies.

Local-first, like the rest of the suite: the core is standard-library
only, importing the package creates no data and makes no network
requests, and nothing here performs attribution. Prior-mentions is a
read-only local lookup that explicitly does not establish identity.

## Layout

| Module | Contents |
| --- | --- |
| `hunter_shared.common` | `hunter.bundle/v1` contract: `load_bundle`, `make_bundle`, `safe_web_url`, severities, suite app/port list |
| `hunter_shared.bridge` | Local interchange: `HUNTER_SUITE_DIR`, SQLite exchange/search index, case handoff queue, prior-mentions lookup |
| `hunter_shared.ui` | Streamlit helpers (`setup_page`, `t`, handoff/prior-mentions rendering); Streamlit imported lazily |
| `hunter_shared.reports` | One report template for every tool: printable HTML, Markdown and findings CSV, all with TLP marking |

## Install

Tools pin this package by full commit SHA (version in a comment), so
installation stays a single `pip install -r requirements.txt` and
adopting a shared change is a reviewed, per-tool decision:

```text
# hunter-shared v0.1.0
hunter-shared @ git+https://github.com/feedphantom/hunter-shared.git@<full-commit-sha>
```

For local development:

```bash
python -m pip install -e .
python -m unittest discover -s tests -v
```

The optional `hunter-shared[ui]` extra declares Streamlit/truststore;
the core never requires them.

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

See [docs/migration.md](docs/migration.md) for the phased plan
(pilot: DetectionHunter, behind compatibility shims).

Part of the Hunter suite: HunterSuite · APTHunter · InfoHunter ·
WatchHunter · DetectionHunter · CaseHunter · ReverseHunter.
