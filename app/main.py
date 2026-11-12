from fastapi import FastAPI
from app.config import settings

app = FastAPI(title="StudiFoto", version="0.1.0")


@app.get("/healthz")
def healthz():
    return {
        "status": "ok",
        "git_sha": settings.git_sha,
        "commit": settings.git_sha,
    }


@app.get("/")
def root():
    return {"service": "StudiFoto", "git_sha": settings.git_sha}
