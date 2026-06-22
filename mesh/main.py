import logging
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.middleware.sessions import SessionMiddleware

from mesh.api.auth_routes import router as auth_router
from mesh.api.catalog import router as catalog_router
from mesh.api.config import router as config_router
from mesh.api.dashboard import router as web_router
from mesh.api.devices import router as devices_router
from mesh.api.discovery import router as discovery_router
from mesh.api.groups import router as groups_router
from mesh.api.jobs import router as jobs_router
from mesh.api.profiles import router as profiles_router
from mesh.config import get_settings
from mesh.db.session import engine, init_db
from mesh.redis_client import ping_redis
from mesh.security.auth import LoginRequired, require_auth

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / "web" / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    logger.info("Database initialized")
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Mesh Wi-Fi Controller",
        description="Multi-vendor home Wi-Fi profile manager",
        version="0.3.0",
        lifespan=lifespan,
    )

    app.add_middleware(SessionMiddleware, secret_key=settings.mesh_secret_key, max_age=86400 * 7)

    @app.exception_handler(LoginRequired)
    async def login_required_handler(request: Request, exc: LoginRequired):
        return RedirectResponse(url="/login", status_code=303)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/health/ready")
    async def health_ready():
        db_ok = False
        redis_ok = await ping_redis()
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            db_ok = True
        except Exception:
            db_ok = False
        status = "ok" if db_ok and redis_ok else "degraded"
        code = 200 if db_ok else 503
        return JSONResponse(
            status_code=code,
            content={"status": status, "database": db_ok, "redis": redis_ok},
        )

    app.include_router(auth_router)
    protected = [Depends(require_auth)]
    app.include_router(devices_router, dependencies=protected)
    app.include_router(profiles_router, dependencies=protected)
    app.include_router(discovery_router, dependencies=protected)
    app.include_router(groups_router, dependencies=protected)
    app.include_router(config_router, dependencies=protected)
    app.include_router(catalog_router, dependencies=protected)
    app.include_router(jobs_router, dependencies=protected)
    app.include_router(web_router, dependencies=protected)

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    return app


app = create_app()


def run() -> None:
    settings = get_settings()
    uvicorn.run(
        "mesh.main:app",
        host=settings.mesh_bind_host,
        port=settings.mesh_bind_port,
        reload=False,
    )


if __name__ == "__main__":
    run()
