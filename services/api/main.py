"""
AddaxAI Connect API

FastAPI backend providing REST API and WebSocket endpoints.
"""
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from shared import __version__
from shared.config import get_settings
from shared.database import get_async_session
from shared.logger import get_logger
from shared.storage import StorageObjectNotFound
from auth.routes import get_auth_router
from routers import admin, classification_models, logs, cameras, site_groups, camera_reference_images, service, images, image_admin, statistics, projects, devtools, ingestion_monitoring, project_images, project_taxonomy, project_documents, notifications, reminders, camera_alert_rules, detection_alert_rules, scheduled_reports, theft_watch_rules, users, export, species, bulk_upload, sites, deployments, live_feed, integrations
from routers import health as health_router, todo as todo_router, api_keys, activity
from v1 import v1_app
from middleware.logging import RequestLoggingMiddleware

# Enable PIL to load truncated images from camera traps
from PIL import ImageFile
ImageFile.LOAD_TRUNCATED_IMAGES = True

settings = get_settings()
logger = get_logger("api")


def _get_commit() -> str:
    """Commit hash baked into the image at build time (see the Dockerfile).
    Absent outside the container, e.g. in local test runs."""
    try:
        return Path("/app/COMMIT").read_text().strip() or "unknown"
    except OSError:
        return "unknown"


__commit__ = _get_commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan events"""
    # Startup
    logger.info("Starting AddaxAI Connect API", version=__version__, environment=settings.environment)

    yield

    # Shutdown
    logger.info("Shutting down AddaxAI Connect API")


app = FastAPI(
    title="AddaxAI Connect API",
    description="Camera trap image processing platform",
    version=__version__,
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)


# Middleware to inject database session into request state
@app.middleware("http")
async def db_session_middleware(request: Request, call_next):
    """
    Inject database session into request state.

    Required for FastAPI-Users UserManager to access database.
    """
    async for session in get_async_session():
        request.state.db = session
        response = await call_next(request)
        return response


@app.exception_handler(StorageObjectNotFound)
async def storage_object_not_found_handler(request: Request, exc: StorageObjectNotFound):
    """A row pointing at an object that is gone is a 404, not a 500.

    Handled here rather than at each call site, because the serve endpoints
    download from storage in several branches (thumbnail, full, annotated,
    blurred, whole-frame blurred) and wrapping each one would be four copies
    that drift. Every route gets this for free.

    The detail deliberately does not carry the storage message. It used to,
    which put the bucket name and key into a client response.
    """
    logger.warning(
        "Image object missing from storage",
        path=request.url.path,
        object=str(exc),
    )
    return JSONResponse(status_code=404, content={"detail": "Image file not found in storage"})


# Request logging middleware (must be added BEFORE CORS)
app.add_middleware(RequestLoggingMiddleware)

# CORS. Only the origins in CORS_ORIGINS, never a wildcard: the app itself
# talks to the API on its own origin and needs no CORS.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Health check endpoints
@app.get("/")
def root():
    """Root endpoint with version info"""
    return {
        "message": "AddaxAI Connect API",
        "status": "running",
        "version": __version__
    }


@app.get("/api/version")
def version():
    """Get API version and the commit the image was built from"""
    return {
        "version": __version__,
        "commit": __commit__,
    }


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.get("/api/demo-mode")
def demo_mode():
    return {"demo_mode": settings.demo_mode}


@app.post("/api/demo-login")
async def demo_login():
    """Issue a token for the demo user. Only works when DEMO_MODE is enabled."""
    if not settings.demo_mode:
        from fastapi import HTTPException
        raise HTTPException(status_code=404)

    from sqlalchemy import select
    from shared.models import User
    from auth.users import DEMO_USER_EMAIL, get_jwt_strategy

    async for session in get_async_session():
        result = await session.execute(
            select(User).where(User.email == DEMO_USER_EMAIL)
        )
        user = result.scalar_one_or_none()
        if not user:
            from fastapi import HTTPException
            raise HTTPException(status_code=404, detail="Demo user not found")

        strategy = get_jwt_strategy()
        token = await strategy.write_token(user)
        return {"access_token": token, "token_type": "bearer"}


# Include routers
app.include_router(get_auth_router())
app.include_router(admin.router)
app.include_router(users.router)
app.include_router(notifications.router)
app.include_router(reminders.router)
app.include_router(camera_alert_rules.router)
app.include_router(detection_alert_rules.router)
app.include_router(scheduled_reports.router)
app.include_router(theft_watch_rules.router)
app.include_router(logs.router, prefix="/api", tags=["logs"])
app.include_router(cameras.router)
app.include_router(site_groups.router)
app.include_router(camera_reference_images.router)
app.include_router(service.router)
app.include_router(images.router)
app.include_router(image_admin.router)
app.include_router(statistics.router)
app.include_router(projects.router)
app.include_router(project_images.router)
app.include_router(project_taxonomy.router)
app.include_router(project_documents.router)
app.include_router(devtools.router)
app.include_router(ingestion_monitoring.router)
app.include_router(export.router)
app.include_router(species.router)
app.include_router(classification_models.router)
app.include_router(bulk_upload.router)
app.include_router(sites.router)
app.include_router(deployments.router)
app.include_router(integrations.router)
app.include_router(live_feed.router)
app.include_router(health_router.router)
app.include_router(todo_router.router)
app.include_router(api_keys.project_router)
app.include_router(api_keys.server_router)
app.include_router(activity.project_router)
app.include_router(activity.server_router)

# The public API, for other platforms with an API key. An app of its own, so
# its reference (/api/v1/docs) lists only its routes. See v1.py.
app.mount("/api/v1", v1_app)
