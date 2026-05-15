# MVP: Зачисление студентов и учет успеваемости (FastAPI)

Практическая работа №6 (Secure SDLC, OWASP Top 10): отчёт по заданию 1 — **[docs/PRACTICE6_ZADANIE1.md](docs/PRACTICE6_ZADANIE1.md)**; задание 2 (AI-ассистированная версия) — **[docs/PRACTICE6_ZADANIE2.md](docs/PRACTICE6_ZADANIE2.md)**; расширенный аудит — **[REPORT.md](REPORT.md)**.

## Возможности (MVP)

- Пользовательский интерфейс (Jinja2): `/`, `/apply`, `/dean`, `/grades`, карточка студента
- Подача заявки на зачисление (публично)
- Деканат: заявки, студенты, курсы, зачисление, экспорт CSV
- Преподаватель: оценки (серверные ограничения по «своим» оценкам)
- Аудит оценок (`grade_audits`) + журналирование (`logs/app.log`, логгер `mvp.security`)

## Технологии

- Python 3.12+ (рекомендуется)
- FastAPI, Pydantic v2, SQLAlchemy 2.0, SQLite
- passlib (bcrypt), python-jose (JWT)
- python-dotenv — загрузка `.env`
- Проверки: bandit, pip-audit, semgrep (см. `requirements-dev.txt`)

## Установка и запуск (локально)

1. Клонировать репозиторий и создать окружение:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

2. Создать файл **`.env`** из примера (секреты **не** хранятся в коде):

```powershell
copy .env.example .env
# Отредактируйте JWT_SECRET — минимум 32 символа
```

3. Запуск API:

```powershell
$env:JWT_SECRET="минимум-32-символа-для-локального-запуска!!"
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- Описание API (ReDoc): `http://127.0.0.1:8000/redoc`
- UI: `http://127.0.0.1:8000/`

## Docker / Docker Compose (рекомендуется для сдачи)

```powershell
copy .env.example .env
# задать JWT_SECRET в .env
docker compose up --build
```

Приложение: `http://127.0.0.1:8000`. БД и логи — в именованных volumes (`mvp_data`, `mvp_logs`).

## Наполнение БД (требование ≥200 строк в таблицах)

```powershell
.\.venv\Scripts\python scripts\seed.py
.\.venv\Scripts\python scripts\seed_bulk.py
```

`seed_bulk.py` добавляет массовые заявки/студентов/курсы (итого **>200 строк** по ключевым сущностям).

## Реализованные механизмы безопасности (кратко)

| Область | Мера |
|---------|------|
| Секреты | Только `JWT_SECRET` / `DATABASE_URL` / `LOG_DIR` из окружения; `.env` в `.gitignore` |
| Пароли | bcrypt, в логах нет паролей |
| JWT | `exp`, обязательный секрет, TTL 1..1440 мин |
| AuthN | Rate limiting + lockout для `/auth/login` (`429` + `Retry-After`) |
| Доступ | RBAC + проверки по объектам для оценок |
| Ввод | Pydantic, лимит тела запроса, пагинация списков |
| Логи | Успешный вход, **неуспешный вход** (`security.login_failed`), неверный JWT, отказ в доступе (`security.access_denied`) — без утечки токенов/паролей |
| Исключения | Клиенту — общее `500` без стека; полный traceback в логе сервера |
| Цепочка поставок | `pip-audit`, фиксированные версии зависимостей |

## Проверки безопасности

```powershell
pip install -r requirements-dev.txt
bandit -r app scripts -f txt
python -m pip_audit -l -v
.\.venv\Scripts\semgrep --config auto app scripts
```

После правок — повторно те же команды и при необходимости `python scripts/evidence_checks.py` (нужен запущенный сервер с `JWT_SECRET`).

## Быстрый сценарий

1. `POST /auth/register` — первый пользователь с ролью `dean` (если БД пуста)  
2. `POST /auth/users` — создание `teacher` (как dean)  
3. `POST /applications` — заявка  
4. `POST /applications/{id}/approve` — студент  
5. Курс + зачисление + оценка  

## GitHub

Разместите проект в репозитории с **полной историей коммитов**. Убедитесь, что в репозиторий **не** попадают `.env`, `*.db`, `logs/`, `.venv/` (см. `.gitignore`).

## MVP-checklist (практика №6)

- UI, **>5** API-эндпоинтов, **≥3** сущности БД, **≥200** строк данных (`seed` + `seed_bulk`), **2** роли  
- Основной сценарий, валидация входа, хеш паролей, RBAC, журналирование без секретов  
- Анализ OWASP, таблица уязвимостей, повторное тестирование — см. **docs/PRACTICE6_ZADANIE1.md**
