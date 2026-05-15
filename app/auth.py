from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from jose import JWTError, jwt
from passlib.context import CryptContext

from .models import UserRole

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
sec_log = logging.getLogger("mvp.security")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return pwd_context.verify(password, hashed)


def jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET", "")
    if not secret:
        # Fail-safe default: do not run with a known/static secret.
        raise RuntimeError("JWT_SECRET is not set")
    if len(secret) < 32:
        # Practical baseline for HS256 secret strength.
        raise RuntimeError("JWT_SECRET is too short (min 32 chars recommended)")
    return secret


def jwt_access_ttl_minutes() -> int:
    raw = os.getenv("JWT_ACCESS_TTL_MINUTES", "15")
    try:
        ttl = int(raw)
    except ValueError as e:
        raise RuntimeError("JWT_ACCESS_TTL_MINUTES must be an integer") from e
    # Allowlist bounds to prevent accidentally issuing near-permanent tokens.
    if ttl < 1 or ttl > 24 * 60:
        raise RuntimeError("JWT_ACCESS_TTL_MINUTES out of allowed range (1..1440)")
    return ttl


def create_access_token(*, subject: str, role: UserRole) -> str:
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=jwt_access_ttl_minutes())
    payload = {
        "sub": subject,
        "role": role.value,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    return jwt.encode(payload, jwt_secret(), algorithm="HS256")


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, jwt_secret(), algorithms=["HS256"])
    except JWTError as e:
        sec_log.warning("security.jwt_decode_failed")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token") from e


def require_role(user_role: UserRole, allowed: set[UserRole]) -> None:
    if user_role not in allowed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

