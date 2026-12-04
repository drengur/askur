# Askur Distribution Guide

## Overview

Askur is a pure Python package. It has no compiled extensions and one runtime
dependency (`psutil`), so a build produces just two files that work on every
platform and Python version Askur supports (3.10+):

| File | What it is |
| --- | --- |
| `askur-<version>-py3-none-any.whl` | Wheel: installs by copying files, no build step |
| `askur-<version>.tar.gz` | Source distribution (sdist): the source plus packaging metadata |

You don't need cibuildwheel, compilers or per-platform wheels. (An earlier version had a Cython
extension; it and its `setup.py` have been removed.)

## Project Layout

```
askur/
├── pyproject.toml            # metadata, dependencies, entry points, build backend, pytest config
├── uv.lock                   # locked dependency versions (used by CI with --locked)
├── MANIFEST.in               # extra files to include in / exclude from the sdist
├── src/askur/                # the package (everything here ships in the wheel)
├── tests/                    # pytest suite (not shipped)
└── .github/workflows/
    └── tests.yml             # runs the test suite on push to main and on pull requests
```

The build backend is setuptools, declared in `pyproject.toml`:

```toml
[build-system]
requires = ["setuptools>=77"]   # 77+ understands the SPDX `license = "MIT"` string
build-backend = "setuptools.build_meta"
```

uv needs this table. Without it uv treats the project as a virtual project and never installs
`askur`, so in a fresh environment `uv run pytest` fails with `No module named 'askur'`.

## Development Setup

```bash
git clone https://github.com/drengur/askur.git
cd askur
uv sync              # creates .venv, installs askur (editable) and the dev dependency group
uv run pytest        # 199 tests, about 10 seconds
```

Hypothesis property tests run 40 examples each by default. For a deeper run before a release:

```bash
HYPOTHESIS_PROFILE=thorough uv run pytest tests/test_properties.py
```

## Building

```bash
uv build                       # writes dist/askur-<version>.tar.gz and dist/askur-<version>-py3-none-any.whl
uvx twine check dist/*         # optional: validate metadata and README rendering
```

`uv build` first builds the sdist, then builds the wheel *from the sdist*, so a file missing from the
sdist causes a build failure rather than a broken release.

### What gets included

- **Wheel:** `src/askur/*.py`, the license, and metadata including the console scripts
  (`askur-search`, `askur-build`, `askur-get_id`, `askur-remove`, `askur-rename`,
  `askur-list_collections`, `askur-list_config`).
- **sdist:** the same source plus `README.md`, `LICENSE`, `pyproject.toml` and `MANIFEST.in`.
- **Never included:** `tests/`, data files, build output (`dist/`, `build/`), caches.

To check what a build contains:

```bash
unzip -l dist/askur-*.whl
tar tzf dist/askur-*.tar.gz
```

### Testing a build in a clean environment

Install the wheel into a throwaway environment, not the project's `.venv`, so you test exactly what
users will get:

```bash
uv venv /tmp/askur-check
uv pip install --python /tmp/askur-check dist/askur-*.whl
/tmp/askur-check/bin/python -c "import askur; print('ok')"
/tmp/askur-check/bin/askur-search --help
```

Importing askur has no side effects. The config file (`~/.config/askur/config.env`) is created on
first use, for example by a build, a search or `askur-list_config`, not on import.

## Continuous Integration

`.github/workflows/tests.yml` runs `uv sync --locked` and `uv run --locked pytest` on:

- Ubuntu, Python 3.10, 3.11, 3.12, 3.13, 3.14
- macOS, Python 3.14

It runs on pushes to `main`, on pull requests, and manually from the Actions tab. `--locked` makes
the run fail if `uv.lock` is out of date with `pyproject.toml`; run `uv lock` and commit the result.

Windows is not tested in CI. The test suite's query timeouts use `SIGALRM`, which Windows lacks;
the package itself is plain Python and is expected to work there.

There is no build or publish workflow; releases are built and uploaded by hand (see below).

## Releasing

Askur is installed from GitHub (`uv pip install git+https://github.com/drengur/askur.git`) and is
not yet published on PyPI. Steps for a release:

1. Bump the version. `uv version` updates both `pyproject.toml` and `uv.lock`:
   ```bash
   uv version --bump patch        # or minor / major, or: uv version 0.3.0
   ```
2. Make sure everything passes and builds:
   ```bash
   uv run pytest
   rm -rf dist && uv build
   ```
3. Commit, tag and push:
   ```bash
   git commit -am "Release v$(uv version --short)"
   git tag "v$(uv version --short)"
   git push origin main --tags
   ```
4. Optionally create a GitHub release from the tag and attach the files in `dist/`.

### Publishing to PyPI (when ready)

Create an API token on [pypi.org](https://pypi.org) (and on [test.pypi.org](https://test.pypi.org)
for a trial run), then:

```bash
# Trial run on Test PyPI
uv publish --publish-url https://test.pypi.org/legacy/ --token <test-pypi-token>
uv pip install --index-url https://test.pypi.org/simple/ --extra-index-url https://pypi.org/simple/ askur

# Real release
uv publish --token <pypi-token>      # or set UV_PUBLISH_TOKEN
```

PyPI never accepts the same version twice, so bump the version for every upload, including failed
attempts on Test PyPI. To automate this later, use PyPI trusted publishing from a GitHub Actions
workflow triggered by tags or releases (`uv publish --trusted-publishing always`), so no token needs
to be stored.

## Pre-release Checklist

- [ ] `uv run pytest` passes, and CI is green on `main`
- [ ] `HYPOTHESIS_PROFILE=thorough uv run pytest tests/test_properties.py` passes
- [ ] Version bumped with `uv version`, and `uv.lock` committed
- [ ] `uv build` succeeds; wheel installs and imports in a clean environment
- [ ] Console scripts run (`askur-search --help`, `askur-build --help`)
- [ ] README reflects any changed behaviour or options

## Troubleshooting

- **`No module named 'askur'` under `uv run`:** the `[build-system]` table is missing from
  `pyproject.toml` (see above), or the environment is stale; run `uv sync`.
- **Old version shown after a version bump:** an earlier editable install is still in `.venv`;
  `uv sync` reinstalls it.
- **CI fails at `uv sync --locked`:** `uv.lock` doesn't match `pyproject.toml`; run `uv lock` and
  commit `uv.lock`.
- **File missing from a build:** files under `src/askur/` are picked up automatically; anything
  else the sdist needs must be listed in `MANIFEST.in`.
