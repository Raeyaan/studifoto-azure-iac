import hashlib
import hmac
import json
import logging
import secrets
import sys
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from sqlalchemy import desc, text
from sqlalchemy.orm import Session

from app.cache import get_feed_cache
from app.config import settings
from app.database import Base, get_db, get_engine
from app.models import Comment, Follow, Like, Photo, User
from app.sessions import get_session_store
from app.storage import get_photo_store


class JsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON strings."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "git_sha": settings.git_sha,
            "instance": settings.instance_id,
            "session_backend": settings.session_backend,
        }
        for extra_key in ("method", "path", "status_code", "duration_ms", "user_id"):
            if hasattr(record, extra_key):
                payload[extra_key] = getattr(record, extra_key)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload)


def configure_logging() -> logging.Logger:
    logger = logging.getLogger("studifoto")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
    logger.propagate = False
    return logger


logger = configure_logging()

# Prometheus metrics
HTTP_REQUESTS_TOTAL = Counter(
    "studifoto_http_requests_total",
    "Total HTTP requests handled by StudiFoto",
    ["method", "endpoint", "status", "app_instance"],
)
HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "studifoto_http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "endpoint", "app_instance"],
)
PHOTOS_UPLOADED_TOTAL = Counter(
    "studifoto_photos_uploaded_total",
    "Total photos uploaded to StudiFoto",
)
USERS_REGISTERED_TOTAL = Counter(
    "studifoto_users_registered_total",
    "Total users registered on StudiFoto",
)
SESSION_MISSES_TOTAL = Counter(
    "studifoto_session_misses_total",
    "Requests carrying a session cookie that was not found in the session store (unexpected logout)",
    ["app_instance", "backend"],
)
LOGINS_TOTAL = Counter(
    "studifoto_logins_total",
    "Total successful logins and signups creating sessions",
    ["app_instance", "backend"],
)
PHOTO_READS_TOTAL = Counter(
    "studifoto_photo_reads_total",
    "Total photo image reads by storage backend (blob vs db)",
    ["source", "app_instance"],
)
FEED_CACHE_TOTAL = Counter(
    "studifoto_feed_cache_total",
    "Total feed cache lookups by result (hit, miss, bypass)",
    ["result", "app_instance"],
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        engine = get_engine()
        Base.metadata.create_all(bind=engine)
        logger.info("Database schema verified/initialized (Contract phase - Blob Storage only)")
    except Exception as exc:
        logger.error(f"Database initialization deferred: {exc}")
    yield


app = FastAPI(title="StudiFoto", version="1.0.0", lifespan=lifespan)

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

ALLOWED_MIME_TYPES = {"image/jpeg", "image/png"}
JPEG_MAGIC = b"\xff\xd8\xff"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def hash_password(password: str, salt: Optional[str] = None) -> str:
    if salt is None:
        salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return f"{salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt, _ = stored_hash.split("$", 1)
    except ValueError:
        return False
    expected = hash_password(password, salt=salt)
    return hmac.compare_digest(expected, stored_hash)


def get_current_user(request: Request, db: Session = Depends(get_db)) -> Optional[User]:
    sid = request.cookies.get("studifoto_session")
    if not sid:
        return None
    try:
        data = get_session_store().get(sid)
    except Exception as exc:
        logger.error(f"Session lookup error ({settings.session_backend}): {exc}")
        SESSION_MISSES_TOTAL.labels(
            app_instance=settings.instance_id, backend=settings.session_backend
        ).inc()
        return None
    if not data:
        SESSION_MISSES_TOTAL.labels(
            app_instance=settings.instance_id, backend=settings.session_backend
        ).inc()
        logger.warning(
            f"Session miss on {settings.instance_id} (backend={settings.session_backend})",
            extra={"path": request.url.path},
        )
        return None
    try:
        user_id = int(data.get("uid"))
    except (ValueError, TypeError):
        return None
    return db.query(User).filter(User.id == user_id).first()


def _wants_json(request: Request) -> bool:
    accept = request.headers.get("accept", "")
    return "application/json" in accept and "text/html" not in accept


@app.middleware("http")
async def metrics_and_logging_middleware(request: Request, call_next):
    start_time = time.perf_counter()
    response = await call_next(request)
    duration = time.perf_counter() - start_time
    path = request.url.path
    metric_path = path
    if path.startswith("/photos/") and path.endswith("/image"):
        metric_path = "/photos/{id}/image"
    elif path.startswith("/photos/") and path.endswith("/like"):
        metric_path = "/photos/{id}/like"
    elif path.startswith("/photos/") and path.endswith("/comments"):
        metric_path = "/photos/{id}/comments"
    elif path.startswith("/users/") and (path.endswith("/follow") or path.endswith("/unfollow")):
        metric_path = "/users/{id}/follow"

    inst = settings.instance_id
    HTTP_REQUESTS_TOTAL.labels(
        method=request.method, endpoint=metric_path, status=str(response.status_code), app_instance=inst
    ).inc()
    HTTP_REQUEST_DURATION_SECONDS.labels(
        method=request.method, endpoint=metric_path, app_instance=inst
    ).observe(duration)

    response.headers["X-App-Instance"] = inst
    response.headers["X-Session-Backend"] = settings.session_backend

    logger.info(
        f"{request.method} {path} -> {response.status_code}",
        extra={
            "method": request.method,
            "path": path,
            "status_code": response.status_code,
            "duration_ms": round(duration * 1000, 2),
        },
    )
    return response


# ---------------------------------------------------------------------------
# Observability Endpoints (App Contract)
# ---------------------------------------------------------------------------


@app.get("/healthz")
def healthz():
    return {
        "status": "ok",
        "git_sha": settings.git_sha,
        "commit": settings.git_sha,
        "instance": settings.instance_id,
        "session_backend": settings.session_backend,
    }


@app.get("/readyz")
def readyz(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        logger.error(f"Readiness check failed (database): {exc}")
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "database": "disconnected", "error": str(exc)},
        )

    redis_state = "not_configured"
    if settings.session_backend == "redis":
        try:
            if not get_session_store().ping():
                raise RuntimeError("Redis ping returned False")
            redis_state = "connected"
        except Exception as exc:
            logger.error(f"Readiness check failed (redis): {exc}")
            return JSONResponse(
                status_code=503,
                content={
                    "status": "not_ready",
                    "database": "connected",
                    "redis": "disconnected",
                    "error": str(exc),
                },
            )

    blob_state = "not_configured"
    if settings.storage_account_url:
        try:
            if not get_photo_store().ping():
                raise RuntimeError("Blob container not found")
            blob_state = "connected"
        except Exception as exc:
            logger.error(f"Readiness check failed (blob): {exc}")
            return JSONResponse(
                status_code=503,
                content={
                    "status": "not_ready",
                    "database": "connected",
                    "redis": redis_state,
                    "blob": "disconnected",
                    "error": str(exc),
                },
            )

    return {
        "status": "ready",
        "database": "connected",
        "redis": redis_state,
        "blob": blob_state,
        "session_backend": settings.session_backend,
        "instance": settings.instance_id,
        "git_sha": settings.git_sha,
    }


@app.get("/metrics")
def metrics():
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


# ---------------------------------------------------------------------------
# Authentication Endpoints
# ---------------------------------------------------------------------------


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request, error: Optional[str] = None, user: Optional[User] = Depends(get_current_user)):
    if user:
        return RedirectResponse(url="/", status_code=303)
    return templates.TemplateResponse(
        request,
        "login.html",
        {"error": error, "git_sha": settings.git_sha, "instance_id": settings.instance_id},
    )


@app.post("/signup")
def signup(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    clean_username = username.strip()
    if len(clean_username) < 2 or len(clean_username) > 64:
        if _wants_json(request):
            raise HTTPException(status_code=400, detail="Username must be 2-64 characters")
        return RedirectResponse(url="/login?error=Username+must+be+2-64+characters", status_code=303)
    if len(password) < 4:
        if _wants_json(request):
            raise HTTPException(status_code=400, detail="Password must be at least 4 characters")
        return RedirectResponse(url="/login?error=Password+too+short", status_code=303)

    existing = db.query(User).filter(User.username == clean_username).first()
    if existing:
        if _wants_json(request):
            raise HTTPException(status_code=409, detail="Username already taken")
        return RedirectResponse(url="/login?error=Username+already+taken", status_code=303)

    new_user = User(username=clean_username, password_hash=hash_password(password))
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    USERS_REGISTERED_TOTAL.inc()
    get_feed_cache().invalidate()

    sid = get_session_store().create({"uid": new_user.id, "username": new_user.username})
    LOGINS_TOTAL.labels(app_instance=settings.instance_id, backend=settings.session_backend).inc()
    if _wants_json(request):
        resp = JSONResponse(
            status_code=201,
            content={"id": new_user.id, "username": new_user.username},
        )
    else:
        resp = RedirectResponse(url="/", status_code=303)
    resp.set_cookie(
        "studifoto_session",
        sid,
        httponly=True,
        samesite="lax",
        max_age=settings.session_ttl_seconds,
    )
    return resp


@app.post("/login")
def login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    clean_username = username.strip()
    user = db.query(User).filter(User.username == clean_username).first()
    if not user or not verify_password(password, user.password_hash):
        if _wants_json(request):
            raise HTTPException(status_code=401, detail="Invalid credentials")
        return RedirectResponse(url="/login?error=Invalid+username+or+password", status_code=303)

    sid = get_session_store().create({"uid": user.id, "username": user.username})
    LOGINS_TOTAL.labels(app_instance=settings.instance_id, backend=settings.session_backend).inc()
    if _wants_json(request):
        resp = JSONResponse(content={"id": user.id, "username": user.username})
    else:
        resp = RedirectResponse(url="/", status_code=303)
    resp.set_cookie(
        "studifoto_session",
        sid,
        httponly=True,
        samesite="lax",
        max_age=settings.session_ttl_seconds,
    )
    return resp


@app.post("/logout")
def logout(request: Request):
    sid = request.cookies.get("studifoto_session")
    if sid:
        try:
            get_session_store().delete(sid)
        except Exception as exc:
            logger.warning(f"Session delete failed on logout: {exc}")
    resp = RedirectResponse(url="/login", status_code=303)
    resp.delete_cookie("studifoto_session")
    return resp


# ---------------------------------------------------------------------------
# Feed, Photos, Follow, Likes & Comments
# ---------------------------------------------------------------------------


@app.get("/", response_class=HTMLResponse)
def feed(
    request: Request,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user),
):
    if not current_user:
        if _wants_json(request):
            raise HTTPException(status_code=401, detail="Authentication required")
        return RedirectResponse(url="/login", status_code=303)

    cache = get_feed_cache()
    feed_data = cache.get(current_user.id) if cache.enabled else None
    if feed_data is not None:
        cache_status = "hit"
    else:
        cache_status = "miss" if cache.enabled else "bypass"
        followed_rows = (
            db.query(Follow.followee_id)
            .filter(Follow.follower_id == current_user.id)
            .all()
        )
        followed_ids = {row[0] for row in followed_rows}
        visible_author_ids = followed_ids | {current_user.id}

        photos = (
            db.query(Photo)
            .filter(Photo.user_id.in_(visible_author_ids))
            .order_by(desc(Photo.created_at), desc(Photo.id))
            .limit(50)
            .all()
        )

        all_users = (
            db.query(User)
            .filter(User.id != current_user.id)
            .order_by(User.username)
            .all()
        )

        liked_photo_ids = {
            row[0]
            for row in db.query(Like.photo_id).filter(Like.user_id == current_user.id).all()
        }

        feed_data = {
            "user": {"id": current_user.id, "username": current_user.username},
            "following_ids": sorted(followed_ids),
            "liked_photo_ids": sorted(liked_photo_ids),
            "all_users": [{"id": u.id, "username": u.username} for u in all_users],
            "photos": [
                {
                    "id": p.id,
                    "author": p.author.username,
                    "caption": p.caption or "",
                    "mime_type": p.mime_type,
                    "created_at_display": p.created_at.strftime("%Y-%m-%d %H:%M UTC"),
                    "likes_count": len(p.likes),
                    "liked_by_me": p.id in liked_photo_ids,
                    "comments": [
                        {"author": c.user.username, "content": c.content}
                        for c in p.comments
                    ],
                }
                for p in photos
            ],
        }
        if cache.enabled:
            cache.set(current_user.id, feed_data)

    FEED_CACHE_TOTAL.labels(result=cache_status, app_instance=settings.instance_id).inc()

    if _wants_json(request):
        return JSONResponse(
            content={
                "user": feed_data["user"],
                "following_ids": feed_data["following_ids"],
                "photos": [
                    {
                        "id": p["id"],
                        "author": p["author"],
                        "caption": p["caption"],
                        "mime_type": p["mime_type"],
                        "likes_count": p["likes_count"],
                        "liked_by_me": p["liked_by_me"],
                        "comments": p["comments"],
                    }
                    for p in feed_data["photos"]
                ],
            },
            headers={"X-Feed-Cache": cache_status},
        )

    resp = templates.TemplateResponse(
        request,
        "feed.html",
        {
            "current_user": current_user,
            "photos": feed_data["photos"],
            "all_users": feed_data["all_users"],
            "followed_ids": set(feed_data["following_ids"]),
            "liked_photo_ids": set(feed_data["liked_photo_ids"]),
            "git_sha": settings.git_sha,
            "instance_id": settings.instance_id,
        },
    )
    resp.headers["X-Feed-Cache"] = cache_status
    return resp


def _detect_mime(data: bytes, content_type: Optional[str]) -> Optional[str]:
    if data.startswith(JPEG_MAGIC):
        return "image/jpeg"
    if data.startswith(PNG_MAGIC):
        return "image/png"
    if content_type in ALLOWED_MIME_TYPES:
        return content_type
    return None


@app.post("/photos")
async def upload_photo(
    request: Request,
    file: UploadFile = File(...),
    caption: str = Form(""),
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user),
):
    if not current_user:
        raise HTTPException(status_code=401, detail="Authentication required")

    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Empty file uploaded")
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="Photo exceeds maximum size of 10 MB")

    mime_type = _detect_mime(data, file.content_type)
    if mime_type not in ALLOWED_MIME_TYPES:
        raise HTTPException(status_code=400, detail="Only JPEG and PNG images are allowed")

    ext = mime_type.split("/", 1)[1]
    blob_key = f"{uuid.uuid4().hex}.{ext}"
    try:
        get_photo_store().upload(blob_key, data, mime_type)
    except Exception as exc:
        logger.error(f"Blob upload failed for user {current_user.id}: {exc}")
        raise HTTPException(status_code=502, detail="Failed to store photo in Blob Storage")

    photo = Photo(
        user_id=current_user.id,
        caption=caption.strip(),
        mime_type=mime_type,
        image_key=blob_key,
    )
    db.add(photo)
    db.commit()
    db.refresh(photo)
    PHOTOS_UPLOADED_TOTAL.inc()
    get_feed_cache().invalidate()

    if _wants_json(request):
        return JSONResponse(
            status_code=201,
            content={
                "id": photo.id,
                "user_id": photo.user_id,
                "caption": photo.caption,
                "mime_type": photo.mime_type,
                "image_key": photo.image_key,
            },
        )
    return RedirectResponse(url="/", status_code=303)


@app.get("/photos/{photo_id}/image")
def get_photo_image(photo_id: int, db: Session = Depends(get_db)):
    photo = db.query(Photo).filter(Photo.id == photo_id).first()
    if not photo:
        raise HTTPException(status_code=404, detail="Photo not found")

    store = get_photo_store()
    PHOTO_READS_TOTAL.labels(source="blob", app_instance=settings.instance_id).inc()
    if settings.blob_serve_mode == "sas":
        sas_url = store.generate_read_sas_url(
            photo.image_key, ttl_minutes=settings.blob_sas_ttl_minutes
        )
        if sas_url:
            return RedirectResponse(
                url=sas_url,
                status_code=302,
                headers={
                    "X-Photo-Source": "blob",
                    "Cache-Control": "private, max-age=60",
                },
            )
    try:
        blob_bytes, content_type = store.download(photo.image_key)
    except Exception as exc:
        logger.error(f"Blob download failed for key {photo.image_key}: {exc}")
        raise HTTPException(status_code=502, detail="Failed to read photo from Blob Storage")
    return Response(
        content=blob_bytes,
        media_type=content_type or photo.mime_type,
        headers={
            "X-Photo-Source": "blob",
            "Cache-Control": "public, max-age=3600",
        },
    )


@app.post("/users/{target_user_id}/follow")
def follow_user(
    target_user_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user),
):
    if not current_user:
        raise HTTPException(status_code=401, detail="Authentication required")
    if target_user_id == current_user.id:
        raise HTTPException(status_code=400, detail="Cannot follow yourself")

    target = db.query(User).filter(User.id == target_user_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="User not found")

    existing = (
        db.query(Follow)
        .filter(Follow.follower_id == current_user.id, Follow.followee_id == target_user_id)
        .first()
    )
    if not existing:
        db.add(Follow(follower_id=current_user.id, followee_id=target_user_id))
        db.commit()
        get_feed_cache().invalidate()

    if _wants_json(request):
        return {"status": "following", "followee_id": target_user_id}
    return RedirectResponse(url="/", status_code=303)


@app.post("/users/{target_user_id}/unfollow")
def unfollow_user(
    target_user_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user),
):
    if not current_user:
        raise HTTPException(status_code=401, detail="Authentication required")

    (
        db.query(Follow)
        .filter(Follow.follower_id == current_user.id, Follow.followee_id == target_user_id)
        .delete()
    )
    db.commit()
    get_feed_cache().invalidate()

    if _wants_json(request):
        return {"status": "unfollowed", "followee_id": target_user_id}
    return RedirectResponse(url="/", status_code=303)


@app.post("/photos/{photo_id}/like")
def toggle_like(
    photo_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user),
):
    if not current_user:
        raise HTTPException(status_code=401, detail="Authentication required")

    photo = db.query(Photo).filter(Photo.id == photo_id).first()
    if not photo:
        raise HTTPException(status_code=404, detail="Photo not found")

    existing = (
        db.query(Like)
        .filter(Like.user_id == current_user.id, Like.photo_id == photo_id)
        .first()
    )
    if existing:
        db.delete(existing)
        liked = False
    else:
        db.add(Like(user_id=current_user.id, photo_id=photo_id))
        liked = True
    db.commit()
    get_feed_cache().invalidate()

    likes_count = db.query(Like).filter(Like.photo_id == photo_id).count()
    if _wants_json(request):
        return {"photo_id": photo_id, "liked": liked, "likes_count": likes_count}
    return RedirectResponse(url="/", status_code=303)


@app.post("/photos/{photo_id}/comments")
def add_comment(
    photo_id: int,
    request: Request,
    content: str = Form(...),
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user),
):
    if not current_user:
        raise HTTPException(status_code=401, detail="Authentication required")

    photo = db.query(Photo).filter(Photo.id == photo_id).first()
    if not photo:
        raise HTTPException(status_code=404, detail="Photo not found")

    clean_content = content.strip()
    if not clean_content:
        raise HTTPException(status_code=400, detail="Comment cannot be empty")

    comment = Comment(user_id=current_user.id, photo_id=photo_id, content=clean_content)
    db.add(comment)
    db.commit()
    db.refresh(comment)
    get_feed_cache().invalidate()

    if _wants_json(request):
        return JSONResponse(
            status_code=201,
            content={
                "id": comment.id,
                "photo_id": photo_id,
                "author": current_user.username,
                "content": comment.content,
            },
        )
    return RedirectResponse(url="/", status_code=303)
