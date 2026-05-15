"""
Практическая работа №4: демонстрационные примеры уязвимостей (не используются в MVP).

Требование: "исходный небезопасный фрагмент кода закомментировать, рядом привести исправленный".
"""

from __future__ import annotations

import html
import os
import subprocess
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session


# --- 1) SQL Injection ---------------------------------------------------------

def sql_injection_demo__unsafe(db: Session, username: str) -> list[tuple]:
    # НЕБЕЗОПАСНО: SQL Injection через конкатенацию строки
    # query = f"SELECT id, email, role FROM users WHERE email = '{username}'"
    # return db.execute(text(query)).all()

    # БЕЗОПАСНО: параметризованный запрос
    query = text("SELECT id, email, role FROM users WHERE email = :email")
    return db.execute(query, {"email": username}).all()


# --- 2) Command Injection -----------------------------------------------------

def command_injection_demo__unsafe(host: str) -> str:
    # НЕБЕЗОПАСНО: Command Injection через shell=True и подстановку
    # return subprocess.check_output(f"ping -n 1 {host}", shell=True, text=True)

    # БЕЗОПАСНО: передаем аргументы списком, без shell
    out = subprocess.check_output(["ping", "-n", "1", host], shell=False, text=True)
    return out


# --- 3) Path Traversal --------------------------------------------------------

def path_traversal_demo__unsafe(user_path: str) -> str:
    base = Path("./uploads").resolve()

    # НЕБЕЗОПАСНО: позволяет ../../.. выйти за пределы base
    # p = base / user_path
    # return p.read_text(encoding="utf-8")

    # БЕЗОПАСНО: нормализация + проверка, что путь внутри base
    p = (base / user_path).resolve()
    if not str(p).startswith(str(base) + os.sep):
        raise ValueError("Path traversal blocked")
    return p.read_text(encoding="utf-8")


# --- 4) XSS -------------------------------------------------------------------

def xss_demo__unsafe(user_html: str) -> str:
    # НЕБЕЗОПАСНО: возвращаем HTML без экранирования (XSS)
    # return f"<div>Комментарий: {user_html}</div>"

    # БЕЗОПАСНО: экранирование пользовательского ввода
    return f"<div>Комментарий: {html.escape(user_html)}</div>"


# --- 5) Hardcoded secret / insecure config -----------------------------------

# НЕБЕЗОПАСНО: жестко заданный секрет
# JWT_SECRET = "dev-insecure-secret-change-me"

# БЕЗОПАСНО: берем из окружения и/или fail-fast
JWT_SECRET = os.getenv("JWT_SECRET", "")
if not JWT_SECRET:
    JWT_SECRET = "(unset)"  # демонстрация для отчёта; в проде надо падать на старте

