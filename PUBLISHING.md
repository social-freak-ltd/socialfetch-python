# Publishing `socialfetch` to PyPI

Run these commands from `integrations/python-sdk/`.

## Prerequisites

- Python `>=3.9` with `build` and `twine` installed:
  ```bash
  pip install --upgrade build twine
  ```
- A PyPI API token (`pypi-...`) from <https://pypi.org/manage/account/token/>.
  Set it as `TWINE_USERNAME=__token__` and `TWINE_PASSWORD=<your-pypi-token>` (or enter it when prompted).

## 3-Command Release

```bash
python -m build
twine check dist/*
twine upload dist/*
```

## Optional: Dry-Run on TestPyPI First

```bash
twine upload --repository testpypi dist/*
pip install --index-url https://test.pypi.org/simple/ --extra-index-url https://pypi.org/simple/ socialfetch
```

## Pre-Release Checklist

1. Bump `version` in `pyproject.toml` and `__version__` in `src/socialfetch/__init__.py`.
2. Clean old build artifacts before building (`rm -rf dist/ build/`).
3. Run the unit tests:
   ```bash
   PYTHONPATH=src python -m unittest discover -s tests -v
   ```
4. Build, validate metadata/README rendering with `twine check dist/*`, and upload.
