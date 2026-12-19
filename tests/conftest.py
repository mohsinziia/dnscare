"""Test setup: use a throwaway database and make project modules importable."""
import os
import sys
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_bootstrap = tempfile.TemporaryDirectory()
os.environ["DNSCARE_DB"] = os.path.join(_bootstrap.name, "test.db")


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    import db
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    db.init_db()
