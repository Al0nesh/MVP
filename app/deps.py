from __future__ import annotations

import logging

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .auth import decode_token
from .db import get_db
from .models import User, UserRole

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")
sec_log = logging.getLogger("mvp.security")


def _safe(value: object) -> str:
    s = str(value)
    return s.replace("\r", "\\r").replace("\n", "\\n").replace("\t", "\\t")


def get_current_user(db: Session = Depends(get_db), token: str = Depends(oauth2_scheme)) -> User:
    payload = decode_token(token)
    sub = payload.get("sub")
    if not sub:
        sec_log.warning("security.auth_failed reason=missing_sub")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")

    user = db.scalar(select(User).where(User.email == sub))
    if not user:
        sec_log.warning("security.auth_failed sub=%s reason=unknown_user", _safe(sub))
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
    if not user.is_active:
        sec_log.warning("security.auth_failed sub=%s reason=inactive_user", _safe(sub))
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
    return user


def require_dean(user: User = Depends(get_current_user)) -> User:
    if user.role != UserRole.dean:
        sec_log.warning(
            "security.access_denied policy=dean_only actor=%s role=%s",
            _safe(user.email),
            user.role.value,
        )
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Dean only")
    return user


def require_teacher_or_dean(user: User = Depends(get_current_user)) -> User:
    if user.role not in (UserRole.teacher, UserRole.dean):
        sec_log.warning(
            "security.access_denied policy=teacher_or_dean actor=%s role=%s",
            _safe(user.email),
            user.role.value,
        )
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
    return user

