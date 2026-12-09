"""FastAPI application entrypoint."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request, Response, status
from fastapi.exceptions import HTTPException as FastAPIHTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.api.admin import router as admin_router
from app.api.auth import router as auth_router
from app.api.chat import router as chat_router
from app.api.claims import router as claims_router
from app.api.demo import router as demo_router
from app.api.items import router as items_router
from app.api.matches import router as matches_router
from app.api.notifications import router as notifications_router
from app.core.config import CAMPUS_LOCATIONS, ITEM_CATEGORIES, get_settings
from app.core.database import get_db, init_db
from app.core.logging import logger
from app.models.item import ItemReport
from app.models.match import Match


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize database tables and upload directory on startup."""
    settings = get_settings()
    settings.upload_path.mkdir(parents=True, exist_ok=True)
    init_db()
    logger.info("Application started env=%s", settings.app_env)
    yield
    logger.info("Application shutting down")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()
    static_dir = Path(__file__).resolve().parent / "static"
    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description="AI-powered multi-agent campus lost-and-found platform.",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    def _attach_security_headers(response: Response) -> Response:
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "img-src 'self' data: blob:; "
            "style-src 'self'; "
            "script-src 'self'; "
            "object-src 'none'; "
            "base-uri 'self'; "
            "frame-ancestors 'none'"
        )
        return response

    @application.middleware("http")
    async def security_and_error_middleware(request: Request, call_next) -> Response:
        """Catch unhandled exceptions safely, log tracebacks server-side, and add headers."""
        try:
            response: Response = await call_next(request)
        except Exception:
            logger.exception("Unhandled error on %s %s", request.method, request.url.path)
            if request.url.path.startswith("/api/"):
                response = JSONResponse(
                    {"detail": "An unexpected error occurred. Please try again."},
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                )
            else:
                response = FileResponse(static_dir / "error.html", status_code=500)
        return _attach_security_headers(response)

    application.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @application.get("/", include_in_schema=False)
    def serve_frontend() -> FileResponse:
        """Serve the accessible single-page frontend."""
        return FileResponse(static_dir / "index.html")

    @application.exception_handler(404)
    async def custom_404_handler(request: Request, exc: FastAPIHTTPException):
        """Return JSON 404 for API paths and custom styled HTML 404 for browser pages."""
        if not request.url.path.startswith("/api/"):
            return FileResponse(static_dir / "404.html", status_code=404)
        return JSONResponse({"detail": exc.detail}, status_code=404)

    @application.exception_handler(500)
    async def custom_500_handler(request: Request, _exc: Exception):
        """Return JSON 500 for API paths and custom error page for browser routes."""
        if not request.url.path.startswith("/api/"):
            return FileResponse(static_dir / "error.html", status_code=500)
        return JSONResponse({"detail": "Internal server error."}, status_code=500)

    @application.get("/health", tags=["system"])
    def health_check(db: Session = Depends(get_db)) -> JSONResponse:
        """Verify database connectivity and return service health status."""
        try:
            db.execute(text("SELECT 1"))
        except Exception:
            logger.exception("Database health check failed")
            return JSONResponse(
                {"status": "unhealthy", "database": "error", "app": settings.app_name},
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return JSONResponse(
            {"status": "ok", "database": "ok", "app": settings.app_name},
            status_code=status.HTTP_200_OK,
        )

    @application.get("/api/meta", tags=["system"])
    def get_metadata() -> dict[str, object]:
        """Return configurable campus locations, item categories, and AI mode status."""
        current_settings = get_settings()
        ai_enhanced = bool(current_settings.gemini_api_key.strip())
        return {
            "locations": list(CAMPUS_LOCATIONS),
            "categories": list(ITEM_CATEGORIES),
            "ai_enhanced": ai_enhanced,
            "mode_label": "AI-enhanced" if ai_enhanced else "Local mode",
        }

    @application.get("/api/stats/public", tags=["system"])
    def get_public_stats(db: Session = Depends(get_db)) -> dict[str, int]:
        """Return live non-sensitive campus lost-and-found counters for the landing hero."""
        lost = int(
            db.scalar(
                select(func.count()).select_from(ItemReport).where(ItemReport.report_type == "lost")
            )
            or 0
        )
        found = int(
            db.scalar(
                select(func.count())
                .select_from(ItemReport)
                .where(ItemReport.report_type == "found")
            )
            or 0
        )
        matched = int(db.scalar(select(func.count()).select_from(Match)) or 0)
        recovered = int(
            db.scalar(
                select(func.count()).select_from(ItemReport).where(ItemReport.status == "RECOVERED")
            )
            or 0
        )
        return {"lost": lost, "found": found, "matched": matched, "recovered": recovered}

    application.include_router(auth_router)
    application.include_router(items_router)
    application.include_router(matches_router)
    application.include_router(claims_router)
    application.include_router(notifications_router)
    application.include_router(admin_router)
    application.include_router(demo_router)
    application.include_router(chat_router)

    return application


app = create_app()
