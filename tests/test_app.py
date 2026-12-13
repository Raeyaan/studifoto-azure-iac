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
os.environ["SESSION_BACKEND"] = "memory"
os.environ["INSTANCE_ID"] = "app-test"

from app.cache import RedisFeedCache, reset_feed_cache, set_feed_cache
from app.database import Base, get_engine, get_session_factory, reset_engine
from app.main import app
from app.models import Photo, User
from app.sessions import RedisSessionStore, reset_session_store, set_session_store
from app.storage import MemoryBlobPhotoStore, reset_photo_store, set_photo_store

VALID_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
    b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


class FakeRedis:
    """In-memory fake Redis client for unit testing shared Redis sessions."""

    def __init__(self):
        self.data = {}
        self.alive = True

    def setex(self, key, ttl, value):
        self.data[key] = value

    def get(self, key):
        return self.data.get(key)

    def delete(self, key):
        self.data.pop(key, None)

    def incr(self, key):
        val = int(self.data.get(key, 0)) + 1
        self.data[key] = str(val)
        return val

    def ping(self):
        if not self.alive:
            raise ConnectionError("Redis unavailable")
        return True


@pytest.fixture(autouse=True)
def setup_test_db(tmp_path, monkeypatch):
    db_file = tmp_path / "studifoto_test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    monkeypatch.setenv("GIT_SHA", "a1b2c3d4")
    monkeypatch.setenv("SESSION_BACKEND", "memory")
    monkeypatch.setenv("INSTANCE_ID", "app-test")
    monkeypatch.setenv("STORAGE_ACCOUNT_URL", "")
    monkeypatch.setenv("BLOB_SERVE_MODE", "sas")
    reset_engine()
    reset_session_store()
    reset_feed_cache()
    reset_photo_store()
    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    yield
    reset_photo_store()
    reset_feed_cache()
    reset_session_store()
    reset_engine()


def test_healthz_returns_commit_sha():
    with TestClient(app) as client:
        resp = client.get("/healthz")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["git_sha"] == "a1b2c3d4"
        assert data["instance"] == "app-test"
        assert resp.headers["X-App-Instance"] == "app-test"
        assert "a1b2c3d4" in resp.text


def test_readyz_and_metrics():
    with TestClient(app) as client:
        ready = client.get("/readyz")
        assert ready.status_code == 200
        assert ready.json()["status"] == "ready"
        assert ready.json()["database"] == "connected"

        metrics = client.get("/metrics")
        assert metrics.status_code == 200
        assert "studifoto_http_requests_total" in metrics.text
        assert 'app_instance="app-test"' in metrics.text


def test_memory_session_miss_increments_metric():
    headers = {"Accept": "application/json"}
    with TestClient(app) as client:
        # Simulate cookie created on app-1 arriving at app-2 (empty in-RAM session dict)
        client.cookies.set("studifoto_session", "unknown-session-from-other-instance")
        resp = client.get("/", headers=headers)
        assert resp.status_code == 401

        metrics = client.get("/metrics").text
        assert 'studifoto_session_misses_total{app_instance="app-test",backend="memory"}' in metrics


def test_redis_session_backend_shared_across_instances(monkeypatch):
    fake_redis = FakeRedis()
    monkeypatch.setenv("SESSION_BACKEND", "redis")
    monkeypatch.setenv("INSTANCE_ID", "app-1")
    set_session_store(RedisSessionStore("redis://fake:6379/0", 3600, client=fake_redis))

    headers = {"Accept": "application/json"}
    with TestClient(app) as client:
        # Readyz checks Redis too
        ready = client.get("/readyz")
        assert ready.status_code == 200
        assert ready.json()["redis"] == "connected"

        # Sign up on app-1 -> stored in shared Redis
        r = client.post(
            "/signup", data={"username": "alan", "password": "password123"}, headers=headers
        )
        assert r.status_code == 201
        assert len(fake_redis.data) == 1

        # Switch to simulated app-2 sharing the same Redis store -> still logged in!
        monkeypatch.setenv("INSTANCE_ID", "app-2")
        set_session_store(RedisSessionStore("redis://fake:6379/0", 3600, client=fake_redis))
        feed_resp = client.get("/", headers=headers)
        assert feed_resp.status_code == 200
        assert feed_resp.headers["X-App-Instance"] == "app-2"
        assert feed_resp.json()["user"]["username"] == "alan"

        # Logout removes session from Redis
        client.post("/logout")
        assert len(fake_redis.data) == 0

        # If Redis goes down, /readyz returns 503
        fake_redis.alive = False
        not_ready = client.get("/readyz")
        assert not_ready.status_code == 503
        assert not_ready.json()["redis"] == "disconnected"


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


def test_contract_phase_blob_only_storage_and_sas_redirect():
    class FakeSasStore(MemoryBlobPhotoStore):
        def generate_read_sas_url(self, key: str, ttl_minutes: int = 5):
            return f"https://studifotoshahid.blob.core.windows.net/photos/{key}?sig=fakesas"

    # Contract invariant: image_data removed from ORM model, image_key strictly non-null
    assert not hasattr(Photo, "image_data")
    assert Photo.image_key.nullable is False

    store = FakeSasStore()
    set_photo_store(store)
    headers = {"Accept": "application/json"}

    with TestClient(app) as client:
        r = client.post(
            "/signup", data={"username": "charlie", "password": "password123"}, headers=headers
        )
        assert r.status_code == 201

        # Upload a photo -> uploaded to Blob Storage first, then metadata row inserted with image_key
        up = client.post(
            "/photos",
            data={"caption": "Contract blob photo"},
            files={"file": ("new.png", io.BytesIO(VALID_PNG), "image/png")},
            headers=headers,
        )
        assert up.status_code == 201
        new_id = up.json()["id"]
        image_key = up.json()["image_key"]
        assert image_key.endswith(".png")
        assert len(image_key) > 4

        # Reading photo returns 302 User Delegation SAS redirect with X-Photo-Source: blob
        blob_resp = client.get(f"/photos/{new_id}/image", follow_redirects=False)
        assert blob_resp.status_code == 302
        assert blob_resp.headers["X-Photo-Source"] == "blob"
        assert f"/photos/{image_key}?sig=fakesas" in blob_resp.headers["location"]

        # Verify Prometheus records blob reads
        metrics = client.get("/metrics").text
        assert 'studifoto_photo_reads_total{app_instance="app-test",source="blob"}' in metrics


def test_redis_feed_cache_hit_and_read_your_own_writes_invalidation(monkeypatch):
    fake_redis = FakeRedis()
    monkeypatch.setenv("SESSION_BACKEND", "redis")
    monkeypatch.setenv("FEED_CACHE_ENABLED", "true")
    monkeypatch.setenv("INSTANCE_ID", "app-1")
    set_session_store(RedisSessionStore("redis://fake:6379/0", 3600, client=fake_redis))
    set_feed_cache(RedisFeedCache("redis://fake:6379/0", 60, client=fake_redis))

    headers = {"Accept": "application/json"}
    with TestClient(app) as client:
        r = client.post(
            "/signup", data={"username": "diana", "password": "password123"}, headers=headers
        )
        assert r.status_code == 201

        # 1. First feed read -> cache MISS, populates shared Redis cache
        r1 = client.get("/", headers=headers)
        assert r1.status_code == 200
        assert r1.headers["X-Feed-Cache"] == "miss"
        assert len(r1.json()["photos"]) == 0

        # 2. Second feed read from simulated app-2 -> cache HIT from shared Redis!
        monkeypatch.setenv("INSTANCE_ID", "app-2")
        r2 = client.get("/", headers=headers)
        assert r2.status_code == 200
        assert r2.headers["X-Feed-Cache"] == "hit"
        assert r2.headers["X-App-Instance"] == "app-2"

        # 3. HTML feed also hits the exact same shared Redis cache cleanly
        r_html = client.get("/", headers={"Accept": "text/html"})
        assert r_html.status_code == 200
        assert r_html.headers["X-Feed-Cache"] == "hit"
        assert "@diana" in r_html.text

        # 4. Upload a photo -> atomically increments generation counter (read-your-own-writes!)
        up = client.post(
            "/photos",
            data={"caption": "Fresh upload"},
            files={"file": ("fresh.png", io.BytesIO(VALID_PNG), "image/png")},
            headers=headers,
        )
        assert up.status_code == 201
        photo_id = up.json()["id"]

        r3 = client.get("/", headers=headers)
        assert r3.status_code == 200
        assert r3.headers["X-Feed-Cache"] == "miss"
        assert len(r3.json()["photos"]) == 1
        assert r3.json()["photos"][0]["caption"] == "Fresh upload"

        # 5. Next read is a cache HIT again, then a like invalidates immediately
        assert client.get("/", headers=headers).headers["X-Feed-Cache"] == "hit"
        assert client.post(f"/photos/{photo_id}/like", headers=headers).status_code == 200
        r4 = client.get("/", headers=headers)
        assert r4.headers["X-Feed-Cache"] == "miss"
        assert r4.json()["photos"][0]["likes_count"] == 1

        # 6. Verify Prometheus exposes hit and miss counters
        metrics = client.get("/metrics").text
        assert 'studifoto_feed_cache_total{app_instance="app-1",result="miss"}' in metrics
        assert 'studifoto_feed_cache_total{app_instance="app-2",result="hit"}' in metrics

        # 7. Cold-start regression: if studifoto:feed:ver does not exist yet in Redis,
        # the very first mutation's INCR must immediately move from version 0 -> 1.
        fake_redis.data.clear()
        set_session_store(RedisSessionStore("redis://fake:6379/0", 3600, client=fake_redis))
        client.post("/login", data={"username": "diana", "password": "password123"}, headers=headers)
        cold_r1 = client.get("/", headers=headers)
        assert cold_r1.headers["X-Feed-Cache"] == "miss"
        assert client.get("/", headers=headers).headers["X-Feed-Cache"] == "hit"
        assert client.post(f"/photos/{photo_id}/like", headers=headers).status_code == 200
        cold_r2 = client.get("/", headers=headers)
        assert cold_r2.headers["X-Feed-Cache"] == "miss"
        assert cold_r2.json()["photos"][0]["likes_count"] == 0
