"""
Bulk seed: >= 200 rows across core tables (Практика №6 — объём данных в БД).

Run after seed.py (or standalone — creates tables).
  .venv\\Scripts\\python scripts\\seed_bulk.py

Creates ~70 applications + ~70 students + ~70 courses = 210+ rows (plus enrollments optional).
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import func, select

from app.db import Base, SessionLocal, engine
from app.models import ApplicationStatus, Course, EnrollmentApplication, Student

BULK_N = 70  # 70*3 = 210 rows minimum across 3 entity types


def main() -> None:
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        existing = db.scalar(select(func.count()).select_from(Student).where(Student.email.like("bulk%@example.edu")))
        if existing and existing >= BULK_N:
            print(f"Bulk data already present (~{existing} bulk students). Skip.")
            return

        for i in range(1, BULK_N + 1):
            email = f"bulk{i:03d}@example.edu"
            if db.scalar(select(Student).where(Student.email == email)):
                continue
            app = EnrollmentApplication(
                full_name=f"Студент Тестовый {i:03d}",
                email=email,
                program="Прикладная информатика",
                status=ApplicationStatus.submitted,
            )
            db.add(app)
            db.flush()
            app.status = ApplicationStatus.approved
            st = Student(full_name=app.full_name, email=app.email, program=app.program, application=app)
            db.add(st)
            code = f"BULK{i:03d}"
            if not db.scalar(select(Course).where(Course.code == code)):
                db.add(Course(code=code, title=f"Курс массового сида {i:03d}"))

        db.commit()
        apps = db.scalar(select(func.count()).select_from(EnrollmentApplication))
        studs = db.scalar(select(func.count()).select_from(Student))
        crs = db.scalar(select(func.count()).select_from(Course))
        print(f"Bulk seed complete. counts: applications={apps} students={studs} courses={crs}")


if __name__ == "__main__":
    main()
