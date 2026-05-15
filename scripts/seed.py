from __future__ import annotations

"""
Seed minimal test data for MVP.

Run (PowerShell):
  .venv\\Scripts\\python scripts\\seed.py
"""

import sys
from pathlib import Path

# Allow running as a script: make project root importable (so `import app...` works).
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import select

from app.auth import hash_password
from app.db import Base, SessionLocal, engine
from app.models import (
    ApplicationStatus,
    AuditAction,
    Course,
    Enrollment,
    EnrollmentApplication,
    Grade,
    GradeAudit,
    Student,
    User,
    UserRole,
)


def get_or_create_user(db, *, email: str, password: str, role: UserRole) -> User:
    email = email.lower()
    u = db.scalar(select(User).where(User.email == email))
    if u:
        return u
    u = User(email=email, hashed_password=hash_password(password), role=role)
    db.add(u)
    db.flush()
    return u


def main() -> None:
    Base.metadata.create_all(bind=engine)

    with SessionLocal() as db:
        dean = get_or_create_user(db, email="dean@example.com", password="StrongPass123", role=UserRole.dean)
        teacher = get_or_create_user(db, email="teacher@example.com", password="StrongPass123", role=UserRole.teacher)

        app = db.scalar(select(EnrollmentApplication).where(EnrollmentApplication.email == "student@example.com"))
        if not app:
            app = EnrollmentApplication(full_name="Иванов Иван", email="student@example.com", program="Информатика")
            db.add(app)
            db.flush()

        student = db.scalar(select(Student).where(Student.email == "student@example.com"))
        if not student:
            app.status = ApplicationStatus.approved
            student = Student(full_name=app.full_name, email=app.email, program=app.program, application=app)
            db.add(student)
            db.flush()

        course = db.scalar(select(Course).where(Course.code == "MATH101"))
        if not course:
            course = Course(code="MATH101", title="Математика")
            db.add(course)
            db.flush()

        enrollment = db.scalar(
            select(Enrollment).where(Enrollment.student_id == student.id, Enrollment.course_id == course.id)
        )
        if not enrollment:
            enrollment = Enrollment(student_id=student.id, course_id=course.id)
            db.add(enrollment)
            db.flush()

        grade = db.scalar(select(Grade).where(Grade.enrollment_id == enrollment.id))
        if not grade:
            grade = Grade(enrollment_id=enrollment.id, value=85, created_by_user_id=teacher.id)
            db.add(grade)
            db.flush()
            db.add(
                GradeAudit(
                    grade_id=grade.id,
                    action=AuditAction.create,
                    old_value=None,
                    new_value=str(grade.value),
                    actor_user_id=teacher.id,
                )
            )

        db.commit()

        print("Seed complete.")
        print(f"dean:    {dean.email} / StrongPass123")
        print(f"teacher: {teacher.email} / StrongPass123")
        print(f"student_id={student.id} course_id={course.id} enrollment_id={enrollment.id} grade_id={grade.id}")


if __name__ == "__main__":
    main()

