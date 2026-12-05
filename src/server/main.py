"""PwnCortex API.

Served behind nginx at /api (the prefix is stripped by the proxy). Every route
except /health and /auth/* requires the operator session.
"""

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src.data import database
from src.data.migrate import upgrade_database
from src.domain import auth, jobs
from src.domain.reports.service import seed_builtins
from src.server.routers import ai, assets, findings, imports, library, notes, projects, report, settings, triage
from src.server.routers import auth as auth_router
from src.server.routers import jobs as jobs_router

logging.basicConfig(
    level=os.environ.get("PWNCORTEX_LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)
_log = logging.getLogger("pwncortex")


def startup() -> None:
    upgrade_database(database.engine)
    db = database.SessionLocal()
    try:
        seed_builtins(db)
        n = jobs.fail_interrupted(db)
        if n:
            _log.warning("Marked %d interrupted job(s) as failed.", n)
        auth.ensure_setup(db)
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    startup()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="PwnCortex API",
        version="2.0.0",
        lifespan=lifespan,
        docs_url="/docs" if os.environ.get("PWNCORTEX_ENABLE_DOCS") == "1" else None,
        redoc_url=None,
    )

    origins = [o.strip() for o in os.environ.get("PWNCORTEX_CORS_ORIGINS", "").split(",") if o.strip()]
    if origins:  # development only: the production UI is same-origin behind nginx
        app.add_middleware(
            CORSMiddleware, allow_origins=origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"]
        )

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        _log.exception("Unhandled error at %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Erro interno. Veja os logs da API."})

    @app.get("/health")
    def health():
        return {"status": "ok"}

    for r in (
        auth_router,
        projects,
        assets,
        findings,
        notes,
        report,
        library,
        imports,
        triage,
        ai,
        settings,
        jobs_router,
    ):
        app.include_router(r.router)
    return app


app = create_app()
