from __future__ import annotations

import csv
import io
import logging

from dotenv import load_dotenv

load_dotenv()

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .auth import create_access_token, hash_password, verify_password
from .db import Base, engine, get_db
from .deps import get_current_user, require_dean, require_teacher_or_dean
from .login_protection import build_login_rate_limiter
from .logging_setup import setup_logging
from .security_middleware import MaxBodySizeMiddleware, SecurityHeadersMiddleware
from .models import (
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
from .schemas import (
    ApplicationCreate,
    ApplicationOut,
    CourseCreate,
    CourseOut,
    EnrollmentCreate,
    EnrollmentOut,
    EnrollmentWithCourseOut,
    GradeCreate,
    GradeOut,
    GradeUpdate,
    LoginIn,
    StudentCreate,
    StudentDetailOut,
    StudentOut,
    Token,
    UserCreate,
    UserOut,
)

app = FastAPI(title="Education MVP: enrollment & grades", docs_url=None)
log = logging.getLogger("mvp")
login_rate_limiter = build_login_rate_limiter()


@app.exception_handler(Exception)
def _unhandled_exception(request: Request, exc: Exception) -> JSONResponse:
    """Не раскрывать внутренние детали клиенту; зафиксировать исключение в журнале (OWASP)."""
    if isinstance(exc, (HTTPException, RequestValidationError)):
        raise exc
    log.exception("unhandled_exception path=%s", request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


def _log_safe(value: object) -> str:
    """
    Prevent log forging / control characters in user-controlled values.
    Keeps the log format one-line-per-event.
    """

    s = str(value)
    return s.replace("\r", "\\r").replace("\n", "\\n").replace("\t", "\\t")


def _csv_safe_cell(value: object) -> str:
    """
    Mitigate CSV injection in spreadsheet apps (Excel/Sheets):
    if a cell starts with = + - @, prefix it with a single quote.
    """

    s = str(value)
    if s and s[0] in ("=", "+", "-", "@"):
        return "'" + s
    return s


def _auth_rate_key(*, email: str, request: Request) -> str:
    client_ip = request.client.host if request.client else "unknown"
    return f"{email}|{client_ip}"

# Security middleware (MVP hardening)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(MaxBodySizeMiddleware, max_body_bytes=1_000_000)

# UI (minimal web panel)
app.mount("/static", StaticFiles(directory="static"), name="static")

from .ui import router as ui_router  # noqa: E402

app.include_router(ui_router)


@app.on_event("startup")
def _create_tables() -> None:
    setup_logging()
    Base.metadata.create_all(bind=engine)


def _user_out(u: User) -> UserOut:
    return UserOut(id=u.id, email=u.email, role=u.role, created_at=u.created_at)


def _can_view_grade(*, actor: User, grade: Grade) -> bool:
    if actor.role == UserRole.dean:
        return True
    if actor.role == UserRole.teacher:
        return grade.created_by_user_id == actor.id
    return False


def _can_edit_grade(*, actor: User, grade: Grade) -> bool:
    # MVP policy: teacher can edit only grades they created; dean can edit any.
    return _can_view_grade(actor=actor, grade=grade)


@app.post("/auth/register", response_model=UserOut)
def register(payload: UserCreate, db: Session = Depends(get_db)) -> UserOut:
    """
    MVP bootstrap:
    - If there are no users yet, allow creating the first dean.
    - Otherwise, block; use POST /auth/users as dean to create accounts.
    """
    users_count = db.scalar(select(func.count()).select_from(User))
    if users_count and users_count > 0:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Registration disabled")
    if payload.role != UserRole.dean:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="First user must be dean")

    user = User(email=str(payload.email).lower(), hashed_password=hash_password(payload.password), role=payload.role)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Email already exists")
    db.refresh(user)
    log.info("auth.register first_dean email=%s role=%s", _log_safe(user.email), user.role.value)
    return _user_out(user)


@app.post("/auth/users", response_model=UserOut)
def create_user(payload: UserCreate, db: Session = Depends(get_db), dean: User = Depends(require_dean)) -> UserOut:
    _ = dean
    user = User(email=str(payload.email).lower(), hashed_password=hash_password(payload.password), role=payload.role)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Email already exists")
    db.refresh(user)
    log.info(
        "auth.create_user actor=%s created=%s role=%s",
        _log_safe(dean.email),
        _log_safe(user.email),
        user.role.value,
    )
    return _user_out(user)


@app.post("/auth/login", response_model=Token)
def login(payload: LoginIn, request: Request, db: Session = Depends(get_db)) -> Token:
    email_key = str(payload.email).lower()
    rate_key = _auth_rate_key(email=email_key, request=request)

    limited, retry_after = login_rate_limiter.is_limited(rate_key)
    if limited:
        log.warning(
            "security.login_rate_limited email=%s ip=%s retry_after=%s",
            _log_safe(email_key),
            _log_safe(request.client.host if request.client else "unknown"),
            retry_after,
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    user = db.scalar(select(User).where(User.email == email_key))
    if not user or not user.is_active:
        login_rate_limiter.register_failure(rate_key)
        log.warning(
            "security.login_failed email=%s reason=%s",
            _log_safe(email_key),
            "inactive_or_unknown",
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Bad credentials")
    if not verify_password(payload.password, user.hashed_password):
        login_rate_limiter.register_failure(rate_key)
        log.warning("security.login_failed email=%s reason=%s", _log_safe(user.email), "bad_password")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Bad credentials")

    login_rate_limiter.register_success(rate_key)
    token = create_access_token(subject=user.email, role=user.role)
    log.info("auth.login email=%s role=%s", _log_safe(user.email), user.role.value)
    return Token(access_token=token)


@app.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> UserOut:
    return _user_out(user)


@app.post("/applications", response_model=ApplicationOut, status_code=201)
def submit_application(payload: ApplicationCreate, db: Session = Depends(get_db)) -> ApplicationOut:
    a = EnrollmentApplication(
        full_name=payload.full_name,
        email=str(payload.email).lower(),
        program=payload.program,
        status=ApplicationStatus.submitted,
    )
    db.add(a)
    db.commit()
    db.refresh(a)
    log.info(
        "application.submit email=%s program=%s application_id=%s",
        _log_safe(a.email),
        _log_safe(a.program),
        a.id,
    )
    return ApplicationOut.model_validate(a, from_attributes=True)


@app.get("/applications", response_model=list[ApplicationOut])
def list_applications(
    db: Session = Depends(get_db),
    dean: User = Depends(require_dean),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0, le=50_000),
) -> list[ApplicationOut]:
    _ = dean
    q = select(EnrollmentApplication).order_by(EnrollmentApplication.id.desc()).limit(limit).offset(offset)
    apps = db.scalars(q).all()
    return [ApplicationOut.model_validate(a, from_attributes=True) for a in apps]


@app.post("/applications/{application_id}/approve", response_model=StudentOut, status_code=201)
def approve_application(application_id: int, db: Session = Depends(get_db), dean: User = Depends(require_dean)) -> StudentOut:
    _ = dean
    a = db.get(EnrollmentApplication, application_id)
    if not a:
        raise HTTPException(status_code=404, detail="Application not found")
    if a.status != ApplicationStatus.submitted:
        raise HTTPException(status_code=400, detail="Application not in submitted status")

    s = Student(full_name=a.full_name, email=a.email, program=a.program, application=a)
    a.status = ApplicationStatus.approved
    db.add_all([s, a])
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Student email already exists")
    db.refresh(s)
    log.info("application.approve actor=%s application_id=%s student_id=%s", _log_safe(dean.email), a.id, s.id)
    return StudentOut.model_validate(s, from_attributes=True)


@app.post("/students", response_model=StudentOut, status_code=201)
def create_student(payload: StudentCreate, db: Session = Depends(get_db), dean: User = Depends(require_dean)) -> StudentOut:
    _ = dean
    s = Student(full_name=payload.full_name, email=str(payload.email).lower(), program=payload.program)
    db.add(s)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Student email already exists")
    db.refresh(s)
    log.info("student.create actor=%s student_id=%s email=%s", _log_safe(dean.email), s.id, _log_safe(s.email))
    return StudentOut.model_validate(s, from_attributes=True)


@app.get("/students", response_model=list[StudentOut])
def list_students(
    db: Session = Depends(get_db),
    dean: User = Depends(require_dean),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0, le=50_000),
) -> list[StudentOut]:
    _ = dean
    q = select(Student).order_by(Student.id.desc()).limit(limit).offset(offset)
    students = db.scalars(q).all()
    return [StudentOut.model_validate(s, from_attributes=True) for s in students]


@app.get("/students/{student_id}", response_model=StudentDetailOut)
def get_student(student_id: int, db: Session = Depends(get_db), dean: User = Depends(require_dean)) -> StudentDetailOut:
    _ = dean
    s = db.get(Student, student_id)
    if not s:
        raise HTTPException(status_code=404, detail="Student not found")
    return StudentDetailOut.model_validate(s, from_attributes=True)


@app.get("/students/{student_id}/enrollments", response_model=list[EnrollmentWithCourseOut])
def list_student_enrollments(
    student_id: int,
    db: Session = Depends(get_db),
    dean: User = Depends(require_dean),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0, le=50_000),
) -> list[EnrollmentWithCourseOut]:
    _ = dean
    student = db.get(Student, student_id)
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")

    q = (
        select(Enrollment, Course)
        .join(Course, Enrollment.course_id == Course.id)
        .where(Enrollment.student_id == student.id)
        .order_by(Enrollment.id.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = db.execute(q).all()
    return [
        EnrollmentWithCourseOut(
            id=e.id,
            student_id=e.student_id,
            course_id=e.course_id,
            created_at=e.created_at,
            course_code=c.code,
            course_title=c.title,
        )
        for (e, c) in rows
    ]


@app.post("/courses", response_model=CourseOut, status_code=201)
def create_course(payload: CourseCreate, db: Session = Depends(get_db), dean: User = Depends(require_dean)) -> CourseOut:
    _ = dean
    c = Course(code=payload.code.upper(), title=payload.title)
    db.add(c)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Course code already exists")
    db.refresh(c)
    log.info("course.create actor=%s course_id=%s code=%s", _log_safe(dean.email), c.id, _log_safe(c.code))
    return CourseOut.model_validate(c, from_attributes=True)


@app.get("/courses", response_model=list[CourseOut])
def list_courses(
    db: Session = Depends(get_db),
    user: User = Depends(require_teacher_or_dean),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0, le=50_000),
) -> list[CourseOut]:
    _ = user
    q = select(Course).order_by(Course.id.desc()).limit(limit).offset(offset)
    courses = db.scalars(q).all()
    return [CourseOut.model_validate(c, from_attributes=True) for c in courses]


@app.post("/courses/{course_id}/enroll", response_model=EnrollmentOut, status_code=201)
def enroll_student(
    course_id: int,
    payload: EnrollmentCreate,
    db: Session = Depends(get_db),
    dean: User = Depends(require_dean),
) -> EnrollmentOut:
    _ = dean
    course = db.get(Course, course_id)
    if not course:
        raise HTTPException(status_code=404, detail="Course not found")
    student = db.get(Student, payload.student_id)
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")

    e = Enrollment(student_id=student.id, course_id=course.id)
    db.add(e)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Already enrolled")
    db.refresh(e)
    log.info(
        "enrollment.create actor=%s enrollment_id=%s student_id=%s course_id=%s",
        _log_safe(dean.email),
        e.id,
        e.student_id,
        e.course_id,
    )
    return EnrollmentOut.model_validate(e, from_attributes=True)


@app.post("/grades", response_model=GradeOut, status_code=201)
def create_grade(payload: GradeCreate, db: Session = Depends(get_db), actor: User = Depends(require_teacher_or_dean)) -> GradeOut:
    enrollment = db.get(Enrollment, payload.enrollment_id)
    if not enrollment:
        raise HTTPException(status_code=404, detail="Enrollment not found")

    g = Grade(enrollment_id=enrollment.id, value=payload.value, created_by_user_id=actor.id)
    db.add(g)
    db.flush()  # get g.id for audit in same transaction
    audit = GradeAudit(
        grade_id=g.id,
        action=AuditAction.create,
        old_value=None,
        new_value=str(payload.value),
        actor_user_id=actor.id,
    )
    db.add(audit)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Grade already exists for this enrollment")
    db.refresh(g)
    log.info(
        "grade.create actor=%s grade_id=%s enrollment_id=%s value=%s",
        _log_safe(actor.email),
        g.id,
        g.enrollment_id,
        g.value,
    )
    return GradeOut.model_validate(g, from_attributes=True)


@app.get("/grades/{grade_id}", response_model=GradeOut)
def get_grade(grade_id: int, db: Session = Depends(get_db), actor: User = Depends(require_teacher_or_dean)) -> GradeOut:
    g = db.get(Grade, grade_id)
    if not g:
        raise HTTPException(status_code=404, detail="Grade not found")
    if not _can_view_grade(actor=actor, grade=g):
        raise HTTPException(status_code=403, detail="Forbidden")
    return GradeOut.model_validate(g, from_attributes=True)


@app.put("/grades/{grade_id}", response_model=GradeOut)
def update_grade(
    grade_id: int,
    payload: GradeUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_teacher_or_dean),
) -> GradeOut:
    g = db.get(Grade, grade_id)
    if not g:
        raise HTTPException(status_code=404, detail="Grade not found")
    if not _can_edit_grade(actor=actor, grade=g):
        raise HTTPException(status_code=403, detail="Forbidden")

    old = g.value
    g.value = payload.value
    db.add(g)
    db.flush()
    audit = GradeAudit(
        grade_id=g.id,
        action=AuditAction.update,
        old_value=str(old),
        new_value=str(payload.value),
        actor_user_id=actor.id,
    )
    db.add(audit)
    db.commit()
    db.refresh(g)
    log.info(
        "grade.update actor=%s grade_id=%s enrollment_id=%s old=%s new=%s",
        _log_safe(actor.email),
        g.id,
        g.enrollment_id,
        old,
        g.value,
    )
    return GradeOut.model_validate(g, from_attributes=True)


@app.get("/students/{student_id}/grades", response_model=list[GradeOut])
def list_student_grades(
    student_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(require_teacher_or_dean),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0, le=50_000),
) -> list[GradeOut]:
    student = db.get(Student, student_id)
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")

    q = (
        select(Grade)
        .join(Enrollment, Grade.enrollment_id == Enrollment.id)
        .where(Enrollment.student_id == student.id)
        .order_by(Grade.id.desc())
        .limit(limit)
        .offset(offset)
    )
    if actor.role == UserRole.teacher:
        q = q.where(Grade.created_by_user_id == actor.id)

    grades = db.scalars(q).all()
    return [GradeOut.model_validate(g, from_attributes=True) for g in grades]


@app.get("/exports/applications.csv")
def export_applications_csv(
    db: Session = Depends(get_db),
    dean: User = Depends(require_dean),
    limit: int = Query(default=500, ge=1, le=10_000),
) -> StreamingResponse:
    """
    Secure export:
    - ORM query (parameterized, no string SQL)
    - allowlisted limit
    - streaming response (no full materialization in memory)
    - CSV injection mitigation for spreadsheet clients
    """

    _ = dean
    q = select(EnrollmentApplication).order_by(EnrollmentApplication.id.desc()).limit(limit)

    def _iter_rows():
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["id", "full_name", "email", "program", "status", "created_at"])
        yield buf.getvalue()
        buf.seek(0)
        buf.truncate(0)

        for a in db.scalars(q):
            w.writerow(
                [
                    a.id,
                    _csv_safe_cell(a.full_name),
                    _csv_safe_cell(a.email),
                    _csv_safe_cell(a.program),
                    a.status.value,
                    a.created_at.isoformat(),
                ]
            )
            yield buf.getvalue()
            buf.seek(0)
            buf.truncate(0)

    headers = {"Content-Disposition": 'attachment; filename="applications.csv"'}
    return StreamingResponse(_iter_rows(), media_type="text/csv; charset=utf-8", headers=headers)

