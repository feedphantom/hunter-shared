# Migrating a tool to hunter-shared

Phased plan from the shared-package proposal
(HunterSuite `docs/shared-package-proposal.md`). Phase 0 (unifying the
vendored copies) and Phase 1 (this package) are done; what remains is
per-tool, one PR each, in any order. Tools on the package and tools
still vendoring interoperate because the bundle/index contract is
unchanged. Rollback at any phase is reverting that tool's PR.

## Pilot: DetectionHunter

1. Publish this repository and note the full commit SHA of `main`
   (the pin; the `v0.1.1` tag is for humans — always pin the full
   40-hex SHA, never the tag).
2. In DetectionHunter, add to `requirements.txt`:

   ```text
   # hunter-shared v0.1.1
   hunter-shared @ git+https://github.com/feedphantom/hunter-shared.git@<full-commit-sha>
   ```

   and the same line to `requirements-lock.txt` (regenerate the lock
   in a clean venv so the transitive set stays honest).
3. Replace `hunter_common.py` / `hunter_bridge.py` with the thin
   compatibility shims (explicit re-exports from `hunter_shared.*`),
   so existing imports keep working unchanged. Since v0.1.1 the
   suite branding (`BRAND`, `brand_css`, `render_brand_header` /
   `render_brand_footer`, branded `setup_page`) also comes from
   `hunter_shared.ui`, so no branding code stays local in the shim.
   The shim passes its own checkout root as `base_dir` so the tool
   resolves its `assets/<slug>-icon.svg` and `VERSION`:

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

## Rollout

Repeat per tool (suggested order after the pilot: WatchHunter,
CaseHunter, ReverseHunter, HunterSuite, APTHunter, InfoHunter —
smallest entanglement first). Once every tool imports
`hunter_shared` directly, remove the shims and revisit the `[ui]`
extra and PyPI with real usage data.

Note: Dependabot's pip ecosystem is not expected to propose bumps
for a git-SHA pin; budget a manual, reviewed pin bump per shared
release. That is the point: adopting a shared change becomes a
per-tool decision instead of a seven-repository propagation round.
