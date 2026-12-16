# Releasing uBixCollie

GitHub, `github.com/ubixsys/ubixcollie`, is the public home and where releases are
published. Development happens on a GitLab instance that push-mirrors `dev` and tags to
GitHub. Do not push to GitHub directly.

## Cutting a release

1. On a `release/<version>` branch: set `version` in `pyproject.toml` (PEP 440 spelling:
   `0.1.0b1` for `v0.1.0-beta.1`) and turn the changelog's `[Unreleased]` entries into a
   `## [<version>] - <date>` section. Merge it to `dev` by merge request, with the
   maintainer's approval.
2. Tag the merge commit on `dev` and push the tag to GitLab:
   `git tag -a v0.1.0-beta.1 -m "uBixCollie v0.1.0-beta.1" && git push origin v0.1.0-beta.1`.
   The maintainer tags, or an agent the maintainer has asked to.
3. The mirror carries the tag to GitHub, and the
   [release workflow](../.github/workflows/release.yml) publishes the release. If the tag
   push event does not fire for a mirrored tag, run it by hand:
   `gh workflow run Release --repo ubixsys/ubixcollie --ref v0.1.0-beta.1`.

## What the workflow checks and publishes

| Step | Fails when |
|---|---|
| The tag is on `dev` | the tagged commit is not on GitHub's `dev` (re-run once the mirror catches up) |
| The version matches | `pyproject.toml` does not spell the tag's version |
| Release notes | the changelog has no section for the version, or it still says unreleased |
| `make check` | any part of the gate fails (the PostgreSQL tests skip there; GitLab's `postgres-check` runs them) |
| Build and install | the wheel does not build, install or run `ubixcollie --help` |

It publishes a GitHub Release named `uBixCollie <tag>` with the wheel and the source archive
attached, marked as a pre-release when the tag has a `-` suffix. Only `ubixsys/ubixcollie`
publishes; other GitHub copies of the repository skip the workflow.

No package is published to PyPI yet. Installing from the tag is the supported way:
`pip install "git+https://github.com/ubixsys/ubixcollie@<tag>"`.
