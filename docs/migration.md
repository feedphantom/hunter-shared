# Migrating a tool to hunter-shared

Status: **complete**. All seven Hunter repositories — HunterSuite,
APTHunter, InfoHunter, WatchHunter, DetectionHunter, CaseHunter and
ReverseHunter — consume this package pinned by full commit SHA
(currently `v0.1.1`,
`62ebe1f09471c4fc8911aa2d5ef6e0464d0f6cd8`). The vendored
`hunter_common.py` / `hunter_bridge.py` copies and the old
`shared_code_manifest.json` (with its
`tests/test_shared_code_manifest.py` check) are gone; this package is
the single source of the shared code. This document is kept as the
record of the migration and as the checklist for onboarding a future
tool or bumping a pin.

The migration followed the shared-package proposal (HunterSuite
`docs/shared-package-proposal.md`): Phase 0 unified the vendored
copies, Phase 1 published this package, and each tool then moved over
in its own reviewed PR (pilot: DetectionHunter). Rollback at any phase
was reverting that tool's PR.

## How each tool moved over

1. Note the full commit SHA of the release to adopt (the pin; the
   `v0.1.1` tag is for humans — always pin the full 40-hex SHA, never
   the tag).
2. Add to `requirements.txt`:

   ```text
   # hunter-shared v0.1.1
   hunter-shared @ git+https://github.com/feedphantom/hunter-shared.git@62ebe1f09471c4fc8911aa2d5ef6e0464d0f6cd8
   ```

   and the same line to `requirements-lock.txt` (regenerate the lock
   in a clean venv so the transitive set stays honest).
3. Replace `hunter_common.py` / `hunter_bridge.py` with imports from
   `hunter_shared.*` (thin compatibility shims with explicit
   re-exports where existing imports had to keep working unchanged).
   Since v0.1.1 the suite branding (`BRAND`, `brand_css`,
   `render_brand_header` / `render_brand_footer`, branded
   `setup_page`) also comes from `hunter_shared.ui`, so no branding
   code stays local in a shim. A shim passes its own checkout root as
   `base_dir` so the tool resolves its `assets/<slug>-icon.svg` and
   `VERSION`:

   ```python
   from pathlib import Path

   from hunter_shared.ui import setup_page as _setup_page

   BASE_DIR = Path(__file__).resolve().parent

   def setup_page(name, subtitle, icon="🔎"):
       _setup_page(name, subtitle, icon, base_dir=BASE_DIR)
   ```

   (Same pattern for `render_brand_footer` / `app_version` /
   `brand_icon_path` if the tool calls them.)
4. Delete `shared_code_manifest.json` and replace
   `tests/test_shared_code_manifest.py` with a pin test: the
   installed `hunter_shared.__version__` equals the pinned version
   and the requirements pin is a full 40-hex SHA.
5. Prove a clean-clone install (`pip install -r requirements.txt`,
   needs `git` on the machine) and the full test suite on Ubuntu and
   Windows in the existing CI matrix before merging.
6. Record the pin in the tool's `CHANGELOG.md` under `Unreleased`.

## Bumping a pin

Adopting a new shared release is a manual, reviewed pin bump per
tool: update the SHA (and the version comment) in `requirements.txt`
and `requirements-lock.txt`, run the pin test and the full suite, and
record the new pin in the tool's changelog. Dependabot's pip
ecosystem is not expected to propose bumps for a git-SHA pin. That is
the point: adopting a shared change is a per-tool decision instead of
a seven-repository propagation round.
