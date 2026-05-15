from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import select  # noqa: E402

from app.auth import hash_password  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import User  # noqa: E402


def main() -> None:
    email = "dean@example.com"
    new_password = "StrongPass123"
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.email == email))
        if not u:
            raise SystemExit(f"user not found: {email}")
        u.hashed_password = hash_password(new_password)
        db.add(u)
        db.commit()
    print(f"Password reset: {email} / {new_password}")


if __name__ == "__main__":
    main()

