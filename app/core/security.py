"""Password hashing, JWT session handling, and FastAPI auth dependencies."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.models.user import User

ALGORITHM = "HS256"


def is_safe_redirect_target(target: str | None) -> bool:
    """Allow only internal relative paths (prevents open redirects)."""
    if not target or not isinstance(target, str):
        return False
    cleaned = target.strip()
    if not cleaned.startswith("/") or cleaned.startswith("//") or cleaned.startswith("/\\"):
        return False
    if "\\" in cleaned or "@" in cleaned or any(ord(ch) < 32 for ch in cleaned):
        return False
    parsed = urlparse(cleaned)
    return parsed.scheme == "" and parsed.netloc == ""


def sanitize_redirect_target(target: str | None, default: str = "/dashboard") -> str:
    """Return target if it is a safe internal path, otherwise return default."""
    if is_safe_redirect_target(target):
        return target.strip()  # type: ignore[union-attr]
    return default


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against its stored bcrypt hash."""
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(
    user_id: int,
    username: str,
    role: str,
    expires_minutes: int | None = None,
) -> str:
    """Create a signed JWT access token for the authenticated user."""
    settings = get_settings()
    now = datetime.now(UTC)
    ttl_minutes = (
        expires_minutes
        if expires_minutes is not None
        else settings.access_token_expire_minutes
    )
    expire = now + timedelta(minutes=ttl_minutes)
    payload = {
        "sub": str(user_id),
        "username": username,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict:
    """Decode and validate a JWT access token."""
    settings = get_settings()
    try:
        return jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication credentials.",
        ) from exc


def set_auth_cookie(
    response: Response,
    token: str,
    max_age_seconds: int | None = None,
) -> None:
    """Attach the signed session token as an HttpOnly cookie."""
    settings = get_settings()
    max_age = (
        max_age_seconds
        if max_age_seconds is not None
        else settings.access_token_expire_minutes * 60
    )
    response.set_cookie(
        key=settings.cookie_name,
        value=token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=max_age,
        path="/",
    )


def clear_auth_cookie(response: Response) -> None:
    """Clear the session cookie on logout."""
    settings = get_settings()
    response.delete_cookie(key=settings.cookie_name, path="/")


def extract_token_from_request(request: Request) -> str | None:
    """Extract JWT from Authorization Bearer header or HttpOnly session cookie."""
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            return token
    settings = get_settings()
    cookie_token = request.cookies.get(settings.cookie_name)
    return cookie_token or None


def get_optional_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User | None:
    """Return authenticated active user if valid session exists, otherwise None."""
    token = extract_token_from_request(request)
    if not token:
        return None
    try:
        payload = decode_access_token(token)
    except HTTPException:
        return None
    subject = payload.get("sub")
    if not subject or not str(subject).isdigit():
        return None
    user = db.scalar(select(User).where(User.id == int(subject)))
    if user is None or not user.is_active:
        return None
    return user


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    """Resolve and return the currently authenticated active user."""
    token = extract_token_from_request(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    payload = decode_access_token(token)
    subject = payload.get("sub")
    if not subject or not str(subject).isdigit():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token subject.",
        )
    user = db.scalar(select(User).where(User.id == int(subject)))
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found or inactive.",
        )
    return user


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """Ensure the authenticated user holds the admin role."""
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privileges required.",
        )
    return current_user
