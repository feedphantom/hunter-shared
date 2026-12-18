# Migrating a tool to hunter-shared

Phased plan from the shared-package proposal
(HunterSuite `docs/shared-package-proposal.md`). Phase 0 (unifying the
vendored copies) and Phase 1 (this package) are done; what remains is
per-tool, one PR each, in any order. Tools on the package and tools
still vendoring interoperate because the bundle/index contract is
unchanged. Rollback at any phase is reverting that tool's PR.

## Pilot: DetectionHunter

1. Publish this repository and note the full commit SHA of `main`
   (the pin; the `v0.1.0` tag is for humans).
2. In DetectionHunter, add to `requirements.txt`:

   ```text
   # hunter-shared v0.1.0
   hunter-shared @ git+https://github.com/feedphantom/hunter-shared.git@<full-commit-sha>
   ```

   and the same line to `requirements-lock.txt` (regenerate the lock
   in a clean venv so the transitive set stays honest).
3. Replace `hunter_common.py` / `hunter_bridge.py` with the thin
   compatibility shims (explicit re-exports from `hunter_shared.*`),
   so existing imports keep working unchanged.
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
