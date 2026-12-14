import tempfile
from pathlib import Path

import pytest

from src.storage_v2 import load_chain


def test_storage_rejects_duplicate_json_keys():
    raw_json = '{"format_version":3,"format_version":3}'

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "duplicate.json"
        path.write_text(raw_json, encoding="utf-8")

        with pytest.raises(ValueError):
            load_chain(path)


def test_storage_rejects_nonstandard_json_constants():
    raw_json = '{"format_version":NaN}'

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "nonstandard.json"
        path.write_text(raw_json, encoding="utf-8")

        with pytest.raises(ValueError):
            load_chain(path)
