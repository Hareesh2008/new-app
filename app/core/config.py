"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Canonical campus locations and symmetric proximity weights in [0, 1].
# Higher values indicate adjacent or frequently connected campus zones.
DEFAULT_CAMPUS_MAP: dict[str, dict[str, float]] = {
    "library": {
        "library": 1.0,
        "admin_block": 0.78,
        "canteen": 0.72,
        "labs": 0.68,
        "auditorium": 0.62,
        "parking": 0.45,
        "hostel": 0.40,
        "sports_complex": 0.35,
        "main_gate": 0.50,
    },
    "canteen": {
        "canteen": 1.0,
        "library": 0.72,
        "hostel": 0.75,
        "auditorium": 0.70,
        "labs": 0.58,
        "sports_complex": 0.62,
        "admin_block": 0.55,
        "parking": 0.50,
        "main_gate": 0.48,
    },
    "auditorium": {
        "auditorium": 1.0,
        "admin_block": 0.80,
        "canteen": 0.70,
        "library": 0.62,
        "main_gate": 0.66,
        "parking": 0.60,
        "labs": 0.48,
        "hostel": 0.42,
        "sports_complex": 0.45,
    },
    "hostel": {
        "hostel": 1.0,
        "canteen": 0.75,
        "sports_complex": 0.72,
        "parking": 0.55,
        "library": 0.40,
        "labs": 0.38,
        "auditorium": 0.42,
        "admin_block": 0.35,
        "main_gate": 0.45,
    },
    "labs": {
        "labs": 1.0,
        "library": 0.68,
        "admin_block": 0.64,
        "canteen": 0.58,
        "parking": 0.52,
        "auditorium": 0.48,
        "hostel": 0.38,
        "sports_complex": 0.32,
        "main_gate": 0.42,
    },
    "parking": {
        "parking": 1.0,
        "main_gate": 0.85,
        "auditorium": 0.60,
        "admin_block": 0.58,
        "hostel": 0.55,
        "labs": 0.52,
        "canteen": 0.50,
        "library": 0.45,
        "sports_complex": 0.50,
    },
    "sports_complex": {
        "sports_complex": 1.0,
        "hostel": 0.72,
        "canteen": 0.62,
        "parking": 0.50,
        "auditorium": 0.45,
        "main_gate": 0.42,
        "library": 0.35,
        "labs": 0.32,
        "admin_block": 0.30,
    },
    "admin_block": {
        "admin_block": 1.0,
        "auditorium": 0.80,
        "library": 0.78,
        "main_gate": 0.74,
        "labs": 0.64,
        "parking": 0.58,
        "canteen": 0.55,
        "hostel": 0.35,
        "sports_complex": 0.30,
    },
    "main_gate": {
        "main_gate": 1.0,
        "parking": 0.85,
        "admin_block": 0.74,
        "auditorium": 0.66,
        "library": 0.50,
        "canteen": 0.48,
        "hostel": 0.45,
        "labs": 0.42,
        "sports_complex": 0.42,
    },
}

CAMPUS_LOCATIONS: tuple[str, ...] = tuple(DEFAULT_CAMPUS_MAP.keys())

ITEM_CATEGORIES: tuple[str, ...] = (
    "wallet",
    "phone",
    "keys",
    "bag",
    "id_card",
    "electronics",
    "book",
    "accessories",
    "other",
)

ALLOWED_IMAGE_FORMATS: frozenset[str] = frozenset({"JPEG", "PNG", "WEBP"})
ALLOWED_IMAGE_EXTENSIONS: frozenset[str] = frozenset({".jpg", ".jpeg", ".png", ".webp"})
MAX_VERIFICATION_ATTEMPTS: int = 3

DEFAULT_PICKUP_POINTS: dict[str, str] = {
    "library": "Main Library Security Desk",
    "canteen": "Student Union Help Desk (Canteen)",
    "auditorium": "Auditorium Reception Desk",
    "hostel": "Hostel Warden Office",
    "labs": "Academic Labs Info Desk",
    "parking": "North Gate Security Post",
    "sports_complex": "Sports Complex Counter",
    "admin_block": "Admin Block Lost & Found Office",
    "main_gate": "Main Gate Security Desk",
}


class Settings(BaseSettings):
    """Typed application configuration backed by environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Lost & Found Detective"
    app_env: str = "development"
    log_level: str = "INFO"
    port: int = Field(default=8080, ge=1, le=65535)
    auto_seed_empty_db: bool = True

    # Ephemeral fallback ensures no secret is hardcoded while allowing local runs.
    secret_key: str = Field(default_factory=lambda: secrets.token_urlsafe(32))

    @model_validator(mode="after")
    def apply_production_tmp_defaults(self) -> Settings:
        """Use /tmp storage in production unless explicitly overridden via env vars."""
        is_prod = self.app_env.strip().lower() == "production" or bool(
            os.getenv("K_SERVICE", "").strip()
        )
        if is_prod:
            if not os.getenv("DATABASE_URL", "").strip():
                self.database_url = "sqlite:////tmp/lost_found.db"
            if not os.getenv("UPLOAD_DIR", "").strip():
                self.upload_dir = "/tmp/uploads"
        return self

    @model_validator(mode="after")
    def ensure_non_empty_secret(self) -> Settings:
        """Replace blank SECRET_KEY env var with an ephemeral runtime secret."""
        if not self.secret_key.strip():
            self.secret_key = secrets.token_urlsafe(32)
        return self

    access_token_expire_minutes: int = Field(default=60, ge=5, le=1440)
    cookie_secure: bool = False
    cookie_name: str = "lfd_session"
    cors_origins: str = "http://localhost:8000,http://127.0.0.1:8000"

    database_url: str = "sqlite:///./lost_found.db"
    upload_dir: str = "./uploads"
    max_upload_bytes: int = Field(default=2 * 1024 * 1024, ge=1024, le=10 * 1024 * 1024)
    image_analysis_size: int = Field(default=256, ge=64, le=1024)

    login_rate_limit_max: int = Field(default=10, ge=1, le=1000)
    login_rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)
    verify_rate_limit_max: int = Field(default=10, ge=1, le=1000)
    verify_rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)
    ai_rate_limit_max: int = Field(default=20, ge=1, le=1000)
    ai_rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)
    chat_rate_limit_max: int = Field(default=25, ge=1, le=1000)
    chat_rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)

    match_threshold: float = Field(default=0.60, ge=0.0, le=1.0)
    candidate_time_window_hours: int = Field(default=720, ge=1, le=8760)
    lost_reminder_days: int = Field(default=14, ge=1, le=365)
    found_expiry_days: int = Field(default=30, ge=1, le=365)
    weight_image: float = Field(default=0.35, ge=0.0, le=1.0)
    weight_description: float = Field(default=0.25, ge=0.0, le=1.0)
    weight_location: float = Field(default=0.20, ge=0.0, le=1.0)
    weight_time: float = Field(default=0.10, ge=0.0, le=1.0)
    weight_category: float = Field(default=0.10, ge=0.0, le=1.0)

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    @model_validator(mode="after")
    def default_blank_gemini_model(self) -> Settings:
        """Default blank GEMINI_MODEL env var to gemini-2.5-flash."""
        if not self.gemini_model.strip():
            self.gemini_model = "gemini-2.5-flash"
        return self

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""

    @model_validator(mode="after")
    def validate_weights_sum(self) -> Settings:
        """Ensure matching weights sum to 1.0."""
        total = (
            self.weight_image
            + self.weight_description
            + self.weight_location
            + self.weight_time
            + self.weight_category
        )
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"Matching weights must sum to 1.0 (got {total:.4f})")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a clean list."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def upload_path(self) -> Path:
        """Return resolved Path for uploaded images."""
        return Path(self.upload_dir).resolve()

    @property
    def matching_weights(self) -> dict[str, float]:
        """Return configured scoring weights per factor."""
        return {
            "image": self.weight_image,
            "description": self.weight_description,
            "location": self.weight_location,
            "time": self.weight_time,
            "category": self.weight_category,
        }


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
