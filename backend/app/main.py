import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .api import auth, catalog, dashboard, narrators, public, recordings, review
from .cli import seed
from .config import get_settings
from .db import SessionLocal

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
settings = get_settings()
WEB_DIST = Path(__file__).resolve().parents[2] / "web" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.environment == "production" and settings.jwt_secret.startswith("dev-only"):
        raise RuntimeError("JWT_SECRET must be set in production")
    seed()
    with SessionLocal() as db:
        catalog.refresh_gazetteer(db)
    worker = None
    if settings.run_worker:
        from .pipeline.worker import Worker

        worker = Worker()
        worker.start()
    yield
    if worker:
        worker.stop()


app = FastAPI(title=settings.app_name, lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_credentials=True, allow_methods=["*"], allow_headers=["*"],
)

for r in (auth.router, catalog.router, narrators.router, recordings.router, review.router, public.router,
          dashboard.router):
    app.include_router(r, prefix="/api")


@app.get("/api/health")
def health():
    from .pipeline import llm
    from .pipeline.asr import get_asr
    from .pipeline.vad import _silero_model_path

    return {"ok": True, "asr_backend": settings.asr_backend, "asr_loaded": get_asr.cache_info().currsize > 0,
            "vad": "silero" if _silero_model_path() else "energy", "llm": llm.status()}


# Serve the built web app (web/dist) from the same origin when present.
if WEB_DIST.exists():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = WEB_DIST / path
        if path and f.is_file() and WEB_DIST in f.resolve().parents:
            return FileResponse(f)
        return FileResponse(WEB_DIST / "index.html")
