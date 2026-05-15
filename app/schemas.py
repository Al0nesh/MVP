from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from .models import ApplicationStatus, UserRole


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserCreate(BaseModel):
    email: EmailStr
    # bcrypt truncates at 72 bytes; enforce to avoid surprises.
    password: str = Field(min_length=8, max_length=72)
    role: UserRole


class UserOut(BaseModel):
    id: int
    email: EmailStr
    role: UserRole
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=72)


class ApplicationCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    program: str = Field(min_length=2, max_length=200)


class ApplicationOut(BaseModel):
    id: int
    full_name: str
    email: EmailStr
    program: str
    status: ApplicationStatus
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class StudentCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    program: str = Field(min_length=2, max_length=200)


class StudentOut(BaseModel):
    id: int
    full_name: str
    email: EmailStr
    program: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CourseCreate(BaseModel):
    code: str = Field(min_length=2, max_length=50)
    title: str = Field(min_length=2, max_length=200)


class CourseOut(BaseModel):
    id: int
    code: str
    title: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class EnrollmentCreate(BaseModel):
    student_id: int


class EnrollmentOut(BaseModel):
    id: int
    student_id: int
    course_id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class EnrollmentWithCourseOut(BaseModel):
    id: int
    student_id: int
    course_id: int
    created_at: datetime
    course_code: str
    course_title: str


class StudentDetailOut(BaseModel):
    id: int
    full_name: str
    email: EmailStr
    program: str
    created_at: datetime
    application_id: int | None = None

    model_config = ConfigDict(from_attributes=True)


class GradeCreate(BaseModel):
    enrollment_id: int
    value: int = Field(ge=0, le=100)


class GradeUpdate(BaseModel):
    value: int = Field(ge=0, le=100)


class GradeOut(BaseModel):
    id: int
    enrollment_id: int
    value: int
    created_by_user_id: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

