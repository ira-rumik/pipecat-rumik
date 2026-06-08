# Releasing pipecat-rumik

Use this checklist for TestPyPI and PyPI releases. Do not commit API tokens,
`.pypirc`, generated `dist/` artifacts, or smoke-test audio files.

## Prerequisites

- `main` is clean and pushed.
- GitHub Actions is green on the commit being released.
- The repository is public-ready: no secrets, local paths, private app names, or
  internal migration notes in the tracked tree.
- Before making a previously private repository public, delete old workflow
  runs/logs or publish from a fresh public repository created from the clean
  tree.
- Live HTTP, WebSocket, and interactive interruption tests have been run.
- A TestPyPI account exists.
- A PyPI account exists before the real release.

For a new package, the first TestPyPI upload usually needs an account-level API
token because the project does not exist yet. After the first upload, prefer a
project-scoped token.

## Build and Check

Build from a clean checkout:

```bash
git status --short --branch
rm -rf dist
uv build
uv run --with twine twine check dist/*
```

Inspect package contents:

```bash
tar -tzf dist/*.tar.gz | sort
python -m zipfile -l dist/*.whl
```

Expected result:

- `LICENSE`, `README.md`, `pyproject.toml`, `src/pipecat_rumik`, examples, and
  tests are present in the source distribution.
- The wheel contains only the importable package and `.dist-info` metadata.
- `.env`, `.venv`, caches, generated WAV files, and `dist/` contents are absent
  from the source distribution.

## Upload to TestPyPI

Set the TestPyPI API token in the shell session only:

```bash
export TWINE_USERNAME=__token__
export TWINE_PASSWORD=...
```

Upload:

```bash
uv run --with twine twine upload \
  --repository-url https://test.pypi.org/legacy/ \
  dist/*
```

If TestPyPI rejects the upload because the version already exists, bump
`version` in `pyproject.toml`, rebuild, and upload the new version. Package
versions are immutable once uploaded.

## Install From TestPyPI

Use a clean environment. The extra PyPI index is required because dependencies
such as `pipecat-ai` may not exist on TestPyPI.

```bash
python3 -m venv /tmp/pipecat-rumik-testpypi
/tmp/pipecat-rumik-testpypi/bin/python -m pip install --upgrade pip
/tmp/pipecat-rumik-testpypi/bin/python -m pip install \
  --index-url https://test.pypi.org/simple/ \
  --extra-index-url https://pypi.org/simple/ \
  pipecat-rumik==0.1.1
/tmp/pipecat-rumik-testpypi/bin/python -c "from pipecat_rumik import RumikTTSService, RumikHttpTTSService, RumikTTSSettings; print(RumikTTSService.__name__, RumikHttpTTSService.__name__, RumikTTSSettings.__name__)"
/tmp/pipecat-rumik-testpypi/bin/python -m pip check
```

Then run the unit tests against the installed package:

```bash
/tmp/pipecat-rumik-testpypi/bin/python -m pip install pytest
/tmp/pipecat-rumik-testpypi/bin/python -m unittest discover -s tests
```

## Upload to PyPI

Only do this after TestPyPI install verification and live provider testing pass.

Set the real PyPI API token in the shell session only:

```bash
export TWINE_USERNAME=__token__
export TWINE_PASSWORD=...
```

Upload:

```bash
uv run --with twine twine upload dist/*
```

Verify from a fresh environment:

```bash
python3 -m venv /tmp/pipecat-rumik-pypi
/tmp/pipecat-rumik-pypi/bin/python -m pip install --upgrade pip
/tmp/pipecat-rumik-pypi/bin/python -m pip install pipecat-rumik==0.1.1
/tmp/pipecat-rumik-pypi/bin/python -c "from pipecat_rumik import RumikTTSService; print(RumikTTSService.__name__)"
/tmp/pipecat-rumik-pypi/bin/python -m pip check
```

## Tag the Release

After the PyPI package is verified:

```bash
git tag v0.1.1
git push origin v0.1.1
```

If the release fails after uploading to PyPI, do not reuse the same version.
Bump to a new patch version and release again.

## References

- Python Packaging User Guide: https://packaging.python.org/en/latest/tutorials/packaging-projects/
- PyPI upload API: https://docs.pypi.org/api/upload/
- PyPI API token help: https://pypi.org/help/#apitoken
