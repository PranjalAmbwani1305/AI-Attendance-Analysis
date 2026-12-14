"""Password hashing (bcrypt) and JWT access tokens."""
import re
import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.core.config import Settings
from app.core.errors import AuthenticationError, ValidationFailed

_DUMMY_HASH = bcrypt.hashpw(b"dummy-password-for-timing", bcrypt.gensalt(rounds=12)).decode()


def validate_password_strength(password: str, min_length: int) -> None:
    if len(password.encode()) > 72:
        raise ValidationFailed("password must be at most 72 bytes")  # bcrypt limit
    problems = []
    if len(password) < min_length:
        problems.append(f"at least {min_length} characters")
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        problems.append("letters and digits")
    if len(set(password)) < 5:
        problems.append("more variety")
    if problems:
        raise ValidationFailed("password too weak: needs " + ", ".join(problems))


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12)).decode()


def verify_password(password: str, password_hash: str | None) -> bool:
    """Always performs a bcrypt check (even for unknown users) to avoid timing leaks."""
    try:
        return bcrypt.checkpw(password.encode()[:72], (password_hash or _DUMMY_HASH).encode()) and password_hash is not None
    except ValueError:
        return False


def create_access_token(user_id: int, settings: Settings) -> tuple[str, int]:
    now = datetime.now(timezone.utc)
    ttl = settings.access_token_minutes * 60
    payload = {"sub": str(user_id), "iss": settings.jwt_issuer, "iat": now,
               "exp": now + timedelta(seconds=ttl), "jti": uuid.uuid4().hex}
    return jwt.encode(payload, settings.secret_key, algorithm="HS256"), ttl


def decode_access_token(token: str, settings: Settings) -> int:
    try:
        data = jwt.decode(token, settings.secret_key, algorithms=["HS256"], issuer=settings.jwt_issuer,
                          options={"require": ["exp", "sub", "iss"]})
        return int(data["sub"])
    except (jwt.PyJWTError, ValueError) as exc:
        raise AuthenticationError("Invalid or expired token") from exc
