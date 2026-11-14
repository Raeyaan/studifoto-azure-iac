import io
import os
import sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Configure test environment before importing app modules
os.environ["DATABASE_URL"] = "sqlite:///./test_studifoto.db"
os.environ["GIT_SHA"] = "a1b2c3d4"
os.environ["SESSION_SECRET"] = "test-secret-key"

from app.database import Base, get_engine, reset_engine
from app.main import app

VALID_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
    b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


@pytest.fixture(autouse=True)
def setup_test_db(tmp_path, monkeypatch):
    db_file = tmp_path / "studifoto_test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    monkeypatch.setenv("GIT_SHA", "a1b2c3d4")
    reset_engine()
    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    yield
    reset_engine()


def test_healthz_returns_commit_sha():
    with TestClient(app) as client:
        resp = client.get("/healthz")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["git_sha"] == "a1b2c3d4"
        assert "a1b2c3d4" in resp.text


def test_readyz_and_metrics():
    with TestClient(app) as client:
        ready = client.get("/readyz")
        assert ready.status_code == 200
        assert ready.json()["status"] == "ready"

        metrics = client.get("/metrics")
        assert metrics.status_code == 200
        assert "studifoto_http_requests_total" in metrics.text


def test_full_social_photo_workflow():
    headers = {"Accept": "application/json"}

    with TestClient(app) as alice_client, TestClient(app) as bob_client:
        # 1. Sign up Alice and Bob
        r_alice = alice_client.post(
            "/signup", data={"username": "alice", "password": "password123"}, headers=headers
        )
        assert r_alice.status_code == 201
        alice_id = r_alice.json()["id"]

        r_bob = bob_client.post(
            "/signup", data={"username": "bob", "password": "password123"}, headers=headers
        )
        assert r_bob.status_code == 201

        # 2. Alice uploads a PNG photo -> immediately visible in Alice's own feed
        up = alice_client.post(
            "/photos",
            data={"caption": "Hello from Graz!"},
            files={"file": ("graz.png", io.BytesIO(VALID_PNG), "image/png")},
            headers=headers,
        )
        assert up.status_code == 201
        photo_id = up.json()["id"]

        alice_feed = alice_client.get("/", headers=headers).json()
        assert len(alice_feed["photos"]) == 1
        assert alice_feed["photos"][0]["caption"] == "Hello from Graz!"

        # Verify raw image retrieval
        img_resp = alice_client.get(f"/photos/{photo_id}/image")
        assert img_resp.status_code == 200
        assert img_resp.headers["content-type"] == "image/png"
        assert img_resp.content == VALID_PNG

        # 3. Bob has not followed Alice yet -> Bob's feed is empty
        bob_feed_before = bob_client.get("/", headers=headers).json()
        assert len(bob_feed_before["photos"]) == 0

        # 4. Bob follows Alice -> Alice's photo appears in Bob's feed
        follow_resp = bob_client.post(f"/users/{alice_id}/follow", headers=headers)
        assert follow_resp.status_code == 200

        bob_feed_after = bob_client.get("/", headers=headers).json()
        assert len(bob_feed_after["photos"]) == 1
        assert bob_feed_after["photos"][0]["id"] == photo_id

        # 5. Bob likes and comments on Alice's photo
        like_resp = bob_client.post(f"/photos/{photo_id}/like", headers=headers)
        assert like_resp.status_code == 200
        assert like_resp.json()["likes_count"] == 1

        comment_resp = bob_client.post(
            f"/photos/{photo_id}/comments",
            data={"content": "Awesome shot!"},
            headers=headers,
        )
        assert comment_resp.status_code == 201

        bob_feed_final = bob_client.get("/", headers=headers).json()
        photo_entry = bob_feed_final["photos"][0]
        assert photo_entry["likes_count"] == 1
        assert photo_entry["liked_by_me"] is True
        assert photo_entry["comments"] == [{"author": "bob", "content": "Awesome shot!"}]

        # 6. Bob unfollows Alice -> Alice's photo no longer in Bob's feed
        unfollow_resp = bob_client.post(f"/users/{alice_id}/unfollow", headers=headers)
        assert unfollow_resp.status_code == 200
        assert len(bob_client.get("/", headers=headers).json()["photos"]) == 0


def test_rejects_non_image_upload():
    headers = {"Accept": "application/json"}
    with TestClient(app) as client:
        client.post("/signup", data={"username": "eve", "password": "password123"}, headers=headers)
        bad = client.post(
            "/photos",
            data={"caption": "not an image"},
            files={"file": ("hack.txt", io.BytesIO(b"hello world"), "text/plain")},
            headers=headers,
        )
        assert bad.status_code == 400

