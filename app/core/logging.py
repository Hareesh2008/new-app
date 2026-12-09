"""Structured logging setup for the application."""

from __future__ import annotations

import logging
import sys

from app.core.config import get_settings


def configure_logging() -> logging.Logger:
    """Configure root structured-style logger and return application logger."""
    settings = get_settings()
    level = getattr(logging, settings.log_level.upper(), logging.INFO)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )

    root_logger = logging.getLogger()
    if not root_logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(formatter)
        root_logger.addHandler(handler)
    root_logger.setLevel(level)

    app_logger = logging.getLogger("lost_found_detective")
    app_logger.setLevel(level)
    return app_logger


logger = configure_logging()
