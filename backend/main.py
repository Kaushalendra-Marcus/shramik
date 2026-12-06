"""FastAPI application entry point for Shramik Saathi AI."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.config import APP_NAME, APP_TAGLINE, APP_VERSION, CORS_ORIGINS, STATIC_DIR
from backend.middleware import (
    BodyLimitMiddleware,
    RateLimitMiddleware,
    RequestContextMiddleware,
    SecurityHeadersMiddleware,
    StaffAuditMiddleware,
)
from backend.migrations import assert_database_current
from backend.routers import (
    auth,
    chat,
    consents,
    data_rights,
    demo,
    integrations,
    schemes,
    search,
    staff,
    staff_data,
    whatsapp,
    workers,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    revision = assert_database_current()
    logger.info("Shramik Saathi AI ready (database %s)", revision)
    yield


app = FastAPI(
    title=APP_NAME,
    description=APP_TAGLINE,
    version=APP_VERSION,
    lifespan=lifespan,
)

app.add_middleware(StaffAuditMiddleware)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(BodyLimitMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RequestContextMiddleware)
# CORS is outermost so rate-limit and validation errors still carry CORS
# headers. The demo allows any origin; set CORS_ORIGINS to an allowlist.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin for origin in CORS_ORIGINS if origin != "*"],
    allow_origin_regex=".*" if "*" in CORS_ORIGINS else None,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID", "Retry-After", "Content-Disposition"],
)

for router in (
    auth.router,
    chat.router,
    workers.router,
    schemes.router,
    search.router,
    integrations.router,
    staff.router,
    staff_data.router,
    consents.router,
    data_rights.router,
    whatsapp.router,
    demo.router,
):
    app.include_router(router, prefix="/api")

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/{full_path:path}", include_in_schema=False)
def spa_fallback(full_path: str):
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="not found")
    candidate = (STATIC_DIR / full_path).resolve()
    try:
        candidate.relative_to(STATIC_DIR.resolve())
    except ValueError:
        raise HTTPException(status_code=404, detail="not found") from None
    if full_path and candidate.is_file():
        return FileResponse(candidate)
    return FileResponse(STATIC_DIR / "index.html")
