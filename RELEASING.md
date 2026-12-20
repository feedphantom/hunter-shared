# Releasing

This repository is versioned with [Semantic Versioning](https://semver.org/)
and its history is recorded in `CHANGELOG.md`
([Keep a Changelog](https://keepachangelog.com/) format). The current
version lives in the `VERSION` file, in `pyproject.toml` and in
`hunter_shared.__version__`; keep all three in sync.

Tools pin this package by full commit SHA, not by tag, so a release
is: bump the three version spots, move `Unreleased` into a dated
changelog section, and merge with CI green; the `release.yml`
workflow then creates tag `vX.Y.Z` on the merge commit and publishes
the GitHub Release from the changelog section verbatim. Each tool
then bumps its pin in its own reviewed PR (the weekly pin workflow
opens those PRs; they are never auto-merged).

## Monthly release PR (automatic)

On the 1st of each month the `monthly-release.yml` workflow checks
`Unreleased`: if it has entries, it opens the release PR (version
spots bumped, entries moved under a dated heading; minor bump when
there is an `Added`/`Removed` section, patch otherwise) ready for
review; if it is empty, it does nothing. Every PR must add its own
`Unreleased` entry (enforced by the changelog check; `no-changelog`
label for docs/CI-only changes), so the release mounts itself.
Nothing is merged or published without a human merging the release
PR. Note the PR is created with `GITHUB_TOKEN`, so Tests do not run
on it automatically: close and reopen it (or push a commit) to
trigger CI before merging.
