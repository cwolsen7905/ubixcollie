# Releasing uBixCollie

GitHub, `github.com/ubixsys/ubixcollie`, is the public home. Development happens on a
GitLab instance that push-mirrors protected branches and tags to GitHub. Do not push to
GitHub directly.

## Cutting a release

1. On a `release/<version>` branch: set `version` in `pyproject.toml` (PEP 440 spelling:
   `0.1.0b1` for `v0.1.0-beta.1`) and turn the changelog's `[Unreleased]` entries into a
   `## [<version>] - <date>` section. Merge it to `dev` by merge request.
2. A maintainer tags the merge commit on `dev`, signed, and pushes the tag:
   `git tag -s v0.1.0-beta.1 -m "uBixCollie v0.1.0-beta.1"`. Agents never tag.
3. The mirror carries the tag to GitHub. A maintainer creates the GitHub Release from the
   tag with the changelog section as its notes, marked as a pre-release when the tag has a
   `-` suffix.

## Checks before tagging

- `make check` passes, and the `postgres-check` job passed on the commit.
- A clean install from the tag works:
  `pip install "git+https://github.com/ubixsys/ubixcollie@<tag>"`, then
  `ubixcollie --help`.
- `ubixcollie eval policy-docs` with a real embedding model; the changelog and
  `docs/search.md` quote the numbers it printed.

No package is published to PyPI yet; installing from the tag is the supported way.
