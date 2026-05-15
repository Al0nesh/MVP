from __future__ import annotations

import os
import sys
from typing import Any

import requests


BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8001")


def _print(title: str, value: Any) -> None:
    print(f"\n=== {title} ===")
    print(value)


def _post_json(path: str, payload: dict[str, Any], token: str | None = None) -> requests.Response:
    headers: dict[str, str] = {"content-type": "application/json"}
    if token:
        headers["authorization"] = f"Bearer {token}"
    return requests.post(f"{BASE_URL}{path}", json=payload, headers=headers, timeout=10)


def _get(path: str, token: str | None = None) -> requests.Response:
    headers: dict[str, str] = {}
    if token:
        headers["authorization"] = f"Bearer {token}"
    return requests.get(f"{BASE_URL}{path}", headers=headers, timeout=10)


def ensure_dean_token() -> str:
    # Try to login (seed defaults).
    r = _post_json("/auth/login", {"email": "dean@example.com", "password": "StrongPass123"})
    if r.status_code == 200:
        return r.json()["access_token"]

    # Try bootstrap register (only if no users).
    r = _post_json("/auth/register", {"email": "dean@example.com", "password": "StrongPass123", "role": "dean"})
    if r.status_code not in (200, 201):
        raise RuntimeError(f"Cannot get dean account: {r.status_code} {r.text}")

    r = _post_json("/auth/login", {"email": "dean@example.com", "password": "StrongPass123"})
    r.raise_for_status()
    return r.json()["access_token"]


def ensure_teacher_token(dean_token: str) -> str:
    r = _post_json("/auth/login", {"email": "teacher@example.com", "password": "StrongPass123"})
    if r.status_code == 200:
        return r.json()["access_token"]

    # Create teacher via dean.
    r = _post_json(
        "/auth/users",
        {"email": "teacher@example.com", "password": "StrongPass123", "role": "teacher"},
        token=dean_token,
    )
    if r.status_code not in (200, 201):
        raise RuntimeError(f"Cannot create teacher: {r.status_code} {r.text}")

    r = _post_json("/auth/login", {"email": "teacher@example.com", "password": "StrongPass123"})
    r.raise_for_status()
    return r.json()["access_token"]


def check_max_body_limit() -> None:
    # 2MB JSON payload should be rejected (limit is 1MB).
    big = "A" * (2 * 1024 * 1024)
    r = requests.post(
        f"{BASE_URL}/applications",
        json={"full_name": "Big Body", "email": "big@example.com", "program": big},
        timeout=10,
    )
    _print("Max body size (expect 413)", f"{r.status_code} {r.text[:200]}")


def check_csv_injection_mitigation(dean_token: str) -> None:
    # Submit an application with a formula-looking value.
    program = "=HYPERLINK(\"http://evil\", \"CLICK\")"
    r = _post_json("/applications", {"full_name": "CSV Victim", "email": "csv@example.com", "program": program})
    _print("Submit application (for CSV test)", f"{r.status_code} {r.text[:200]}")

    r = _get("/exports/applications.csv?limit=50", token=dean_token)
    r.raise_for_status()
    csv_text = r.text
    # Evidence: should contain a prefixed single quote before '='.
    found = "'=HYPERLINK" in csv_text
    _print("CSV export contains escaped formula (expect True)", found)


def check_forbidden_admin_function(teacher_token: str) -> None:
    r = _post_json(
        "/auth/users",
        {"email": "attacker@example.com", "password": "StrongPass123", "role": "teacher"},
        token=teacher_token,
    )
    _print("Teacher cannot call /auth/users (expect 403)", f"{r.status_code} {r.text[:200]}")


def check_login_rate_limit() -> None:
    # Trigger brute-force protection on a known account.
    statuses: list[int] = []
    for _ in range(10):
        r = _post_json("/auth/login", {"email": "teacher@example.com", "password": "WrongPass123"})
        statuses.append(r.status_code)
        if r.status_code == 429:
            break

    ok = _post_json("/auth/login", {"email": "teacher@example.com", "password": "StrongPass123"})
    _print("Login brute-force statuses", statuses)
    _print("Login with correct password after brute-force (expect 429)", f"{ok.status_code} {ok.text[:200]}")


def main() -> None:
    dean_token = ensure_dean_token()
    teacher_token = ensure_teacher_token(dean_token)
    _print("Dean token obtained", dean_token[:32] + "…")
    _print("Teacher token obtained", teacher_token[:32] + "…")

    check_max_body_limit()
    check_csv_injection_mitigation(dean_token)
    check_forbidden_admin_function(teacher_token)
    check_login_rate_limit()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("FAILED:", e, file=sys.stderr)
        raise

