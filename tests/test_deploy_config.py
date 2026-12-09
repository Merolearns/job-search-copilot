"""Deployment config: DB path from the environment, health endpoint."""
import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import db as dbmod
from app import create_app


def test_db_path_comes_from_env(monkeypatch, tmp_path):
    target = tmp_path / "volume" / "copilot.db"
    monkeypatch.setenv("JOB_COPILOT_DB", str(target))
    try:
        reloaded = importlib.reload(dbmod)
        assert reloaded.DB_PATH == target
    finally:
        monkeypatch.delenv("JOB_COPILOT_DB")
        importlib.reload(dbmod)


def test_healthz(tmp_path):
    app = create_app(db_path=str(tmp_path / "test.db"), testing=True)
    resp = app.test_client().get("/healthz")
    assert resp.status_code == 200
    assert resp.get_json() == {"status": "ok"}
