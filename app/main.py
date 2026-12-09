"""FastAPI application entrypoint."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

from fastapi import Depends, FastAPI, Request, Response, status
from fastapi.exceptions import HTTPException as FastAPIHTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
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
from app.core.database import SessionLocal, get_db, init_db
from app.core.logging import logger
from app.core.security import get_optional_user, sanitize_redirect_target
from app.models.item import ItemReport
from app.models.match import Match
from app.models.user import User
from app.services.demo_seed import seed_black_wallet_demo


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize upload directory, database tables, and demo seed if empty."""
    settings = get_settings()
    settings.upload_path.mkdir(parents=True, exist_ok=True)
    init_db()
    if settings.auto_seed_empty_db:
        with SessionLocal() as db:
            user_count = int(db.scalar(select(func.count()).select_from(User)) or 0)
            if user_count == 0:
                seed_black_wallet_demo(db)
                logger.info("Auto-seeded demo users and black-wallet scenario on empty DB")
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
    @application.get("/login", include_in_schema=False)
    @application.get("/register", include_in_schema=False)
    def serve_auth_entry(
        current_user: User | None = Depends(get_optional_user),
    ) -> Response:
        """Show Login/Register first when logged out; redirect authenticated users to app."""
        if current_user is not None:
            target = "/admin" if current_user.role == "admin" else "/dashboard"
            return RedirectResponse(url=target, status_code=status.HTTP_303_SEE_OTHER)
        return FileResponse(static_dir / "index.html")

    def _serve_protected_page(
        target_path: str,
        prompt_msg: str,
        current_user: User | None,
        admin_only: bool = False,
    ) -> Response:
        if current_user is None:
            safe_next = sanitize_redirect_target(target_path)
            return RedirectResponse(
                url=f"/login?next={quote(safe_next)}&msg={quote(prompt_msg)}",
                status_code=status.HTTP_303_SEE_OTHER,
            )
        if admin_only and current_user.role != "admin":
            return JSONResponse(
                {"detail": "Administrator privileges required."},
                status_code=status.HTTP_403_FORBIDDEN,
            )
        return FileResponse(static_dir / "index.html")

    @application.get("/gallery", include_in_schema=False)
    def serve_gallery_page(
        current_user: User | None = Depends(get_optional_user),
    ) -> Response:
        """Serve campus found gallery or redirect unauthenticated users to /login."""
        return _serve_protected_page(
            "/gallery", "Please log in to browse found campus items", current_user
        )

    @application.get("/about", include_in_schema=False)
    @application.get("/how-it-works", include_in_schema=False)
    def serve_about_page(
        current_user: User | None = Depends(get_optional_user),
    ) -> Response:
        """Serve authenticated overview or redirect unauthenticated users to /login."""
        return _serve_protected_page(
            "/dashboard", "Please log in to access Lost & Found Detective", current_user
        )

    @application.get("/dashboard", include_in_schema=False)
    def serve_dashboard_page(
        current_user: User | None = Depends(get_optional_user),
    ) -> Response:
        """Serve user dashboard or redirect unauthenticated users to /login."""
        return _serve_protected_page(
            "/dashboard", "Please log in to view your dashboard", current_user
        )

    @application.get("/report/lost", include_in_schema=False)
    def serve_report_lost_page(
        current_user: User | None = Depends(get_optional_user),
    ) -> Response:
        """Serve lost report page or redirect unauthenticated users to /login."""
        return _serve_protected_page(
            "/report/lost", "Please log in to report an item", current_user
        )

    @application.get("/report/found", include_in_schema=False)
    def serve_report_found_page(
        current_user: User | None = Depends(get_optional_user),
    ) -> Response:
        """Serve found report page or redirect unauthenticated users to /login."""
        return _serve_protected_page(
            "/report/found", "Please log in to report an item", current_user
        )

    @application.get("/matches", include_in_schema=False)
    def serve_matches_page(
        current_user: User | None = Depends(get_optional_user),
    ) -> Response:
        """Serve matches page or redirect unauthenticated users to /login."""
        return _serve_protected_page("/matches", "Please log in to view matches", current_user)

    @application.get("/notifications", include_in_schema=False)
    def serve_notifications_page(
        current_user: User | None = Depends(get_optional_user),
    ) -> Response:
        """Serve notifications page or redirect unauthenticated users to /login."""
        return _serve_protected_page(
            "/notifications", "Please log in to view notifications", current_user
        )

    @application.get("/admin", include_in_schema=False)
    def serve_admin_page(
        current_user: User | None = Depends(get_optional_user),
    ) -> Response:
        """Serve admin page (admin-only) or redirect unauthenticated users to /login."""
        return _serve_protected_page(
            "/admin", "Please log in as an administrator", current_user, admin_only=True
        )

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
