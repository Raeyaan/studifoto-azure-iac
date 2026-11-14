import os
import sys
from pathlib import Path
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ["GIT_SHA"] = "a1b2c3d4"

from app.main import app


def test_healthz_returns_commit_sha():
    with TestClient(app) as client:
        resp = client.get("/healthz")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["git_sha"] == "a1b2c3d4"
        assert "a1b2c3d4" in resp.text
