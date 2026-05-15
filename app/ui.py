from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

templates = Jinja2Templates(directory="templates")
router = APIRouter(include_in_schema=False)


@router.get("/", response_class=HTMLResponse)
def ui_home(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="home.html",
        context={
            "title": "Education MVP",
        },
    )


@router.get("/apply", response_class=HTMLResponse)
def ui_apply(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request=request, name="apply.html", context={"title": "Подача заявки"})


@router.get("/dean", response_class=HTMLResponse)
def ui_dean(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request=request, name="dean.html", context={"title": "Деканат"})


@router.get("/grades", response_class=HTMLResponse)
def ui_grades(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request=request, name="grades.html", context={"title": "Оценки"})


@router.get("/students/{student_id}", response_class=HTMLResponse)
def ui_student(student_id: int, request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="student.html",
        context={"title": f"Студент #{student_id}", "student_id": student_id},
    )

