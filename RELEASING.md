# Releasing

This repository is versioned with [Semantic Versioning](https://semver.org/)
and its history is recorded in `CHANGELOG.md`
([Keep a Changelog](https://keepachangelog.com/) format). The current
version lives in the `VERSION` file, in `pyproject.toml` and in
`hunter_shared.__version__`; keep all three in sync.

Tools pin this package by full commit SHA, not by tag, so a release
is: bump the three version spots, move `Unreleased` into a dated
changelog section, merge with CI green, then tag `vX.Y.Z` on the
merge commit and publish the GitHub Release. Record the merge commit
SHA before tagging and verify the tag points at it afterwards; each
tool then bumps its pin in its own reviewed PR.
