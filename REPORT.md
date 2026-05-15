# Отчёт по безопасности MVP (задания 1–4)

Проект: **Education MVP: enrollment & grades** (FastAPI + SQLAlchemy + SQLite)  
Бизнес-сценарий: **подача заявки → деканат одобряет → создаётся студент → курс → зачисление → преподаватель ставит оценку → просмотр**

---

## Структурная схема (структурная схема системы)

```mermaid
flowchart LR
  U[Пользователь/браузер] -->|HTTP| API[FastAPI приложение]
  API -->|JWT auth| AUTH[Auth/Deps]
  API -->|ORM| DB[(SQLite mvp.db)]
  API -->|write| LOG[(logs/app.log)]
  API -->|/static| STATIC[StaticFiles]
  API -->|Jinja2 templates| UI[UI страницы]
```

---

## Блок-схема сценария (end-to-end)

```mermaid
flowchart TD
  A[Публичная форма /apply] --> B[POST /applications]
  B --> C[Заявка stored в БД]
  D[Декан логин] --> E[GET /applications]
  E --> F[POST /applications/{id}/approve]
  F --> G[Создан Student]
  G --> H[POST /courses]
  H --> I[POST /courses/{course_id}/enroll]
  J[Преподаватель логин] --> K[POST /grades]
  K --> L[GET /grades/{grade_id}]
  L --> M[PUT /grades/{grade_id}]
```

---

## Матрица ролей и доступа

| API / действие | dean | teacher |
|---|---:|---:|
| `POST /auth/register` (первый пользователь) | ✅ (только dean) | ❌ |
| `POST /auth/users` (создать пользователя) | ✅ | ❌ |
| `POST /auth/login`, `GET /me` | ✅ | ✅ |
| `POST /applications` (публичная заявка) | ✅ | ✅ *(эндпоинт публичный)* |
| `GET /applications`, `POST /applications/{id}/approve` | ✅ | ❌ |
| `POST /students`, `GET /students`, `GET /students/{id}`, `GET /students/{id}/enrollments` | ✅ | ❌ |
| `POST /courses`, `POST /courses/{id}/enroll` | ✅ | ❌ |
| `GET /courses` | ✅ | ✅ |
| `POST /grades` | ✅ | ✅ |
| `GET /grades/{grade_id}`, `PUT /grades/{grade_id}` | ✅ | ✅ *(только свои оценки)* |
| `GET /students/{student_id}/grades` | ✅ | ✅ *(только свои оценки; фильтр в SQL)* |
| `GET /exports/applications.csv` | ✅ | ❌ |

---

## Задание 1 — аудит загрузки в память/ресурсов и усиление защиты

### Критичный сценарий: переполнение тела HTTP-запроса (OOM/DoS)

- **До** (уязвимо): middleware для chunked/no-length делал `await request.body()` и только потом сравнивал длину → мог загрузить огромный объект в RAM.  
- **После** (исправлено): лимит применяется **потоково** на уровне ASGI `receive()` с ранним `413`.

**CWE**: CWE-400 (Uncontrolled Resource Consumption)

---

## Задание 2 — secure code review (источники → sinks) + переработка

### Карта trust boundaries (границы доверия)

Ниже: что считается **недоверенным** (всё, что приходит извне приложения), где происходит **нормализация/валидация**, и куда данные попадают как **sinks** (БД, файлы логов, ответ клиенту).

```mermaid
flowchart TB
  subgraph untrusted["Недоверенная зона"]
    C[Клиент: браузер / curl / Postman]
  end

  subgraph boundary1["TB1: сеть и HTTP"]
    H[Запрос: path / query / headers / body]
  end

  subgraph boundary2["TB2: приложение FastAPI"]
    M[MaxBodySizeMiddleware — лимит размера тела]
    P[Pydantic-схемы — типы и границы полей]
    D[Depends: JWT + роли dean / teacher]
  end

  subgraph trusted["Доверенная зона приложения"]
    ORM[SQLAlchemy ORM — параметризованные запросы]
  end

  subgraph sinks["Sinks (куда уходят данные)"]
    DB[(SQLite)]
    LOGF[logs/app.log]
    RESP[HTTP-ответ JSON / CSV / HTML]
  end

  C --> H
  H --> M
  M --> P
  P --> D
  D --> ORM
  ORM --> DB
  ORM --> RESP
  P --> LOGF
```

**Текстовая расшифровка границ**

| Граница | Смысл | Примеры в MVP |
|---|---|---|
| **TB1** | Всё, что пересекает сетевой периметр | URL, query `limit`/`offset`, заголовки, тело JSON, multipart (если появится) |
| **TB2** | Валидация и политика доступа до бизнес-логики | `MaxBodySizeMiddleware`, `ApplicationCreate`, `require_dean`, `require_teacher_or_dean` |
| **TB3** | Доверенные операции над данными | ORM `select`/`add`/`commit`, формирование ответа, запись в лог |

---

### Таблица «источник данных — распространение — sink — мера защиты»

| Источник данных | Распространение (как движутся данные) | Sink | Мера защиты |
|---|---|---|---|
| Тело HTTP-запроса (JSON, любой размер) | ASGI `receive()` → чтение чанками → парсинг FastAPI/Pydantic | Память процесса / отказ в обслуживании | **`app/security_middleware.py`**: потоковый подсчёт байт, `413` при превышении `max_body_bytes` |
| Query-параметры `limit`, `offset` на list-эндпоинтах | FastAPI `Query(ge, le)` → SQLAlchemy `limit`/`offset` | Выборка из БД в RAM (`Result` / ORM-объекты) | **`app/main.py`**: верхние границы `le=500` / `le=1000`, смещение ограничено |
| Поля заявки `full_name`, `email`, `program` | `ApplicationCreate` → `POST /applications` → INSERT | Таблица `enrollment_applications` | **Pydantic** (`app/schemas.py`): длины и типы; дальше ORM без конкатенации SQL |
| Те же поля после сохранения | Экспорт деканом → итерация по строкам БД | Файл/ответ **`GET /exports/applications.csv`** | **`app/main.py`**: `_csv_safe_cell()`, `StreamingResponse`, allowlist `limit` |
| Пользовательские строки в `log.info(...)` | Форматирование лога → `FileHandler` / stdout | Файл **`logs/app.log`**, SIEM | **`app/main.py`**: `_log_safe()` для email/program/actor |
| Учётные данные `POST /auth/login` | `LoginIn` → проверка пароля → JWT | Ответ с токеном | **bcrypt** (`app/auth.py` + passlib); обязательный **`JWT_SECRET`** и allowlist TTL; **rate limiting + lockout** (`429`, `Retry-After`) |

---

### Подтверждение, что опасные точки устранены в коде

| Опасная точка (было) | Устранение в коде | Как проверить |
|---|---|---|
| Полная буферизация тела запроса до проверки лимита | `MaxBodySizeMiddleware` считает байты в `limited_receive()`, без `request.body()` на весь запрос | Запуск **`scripts/evidence_checks.py`** при работающем сервере: ожидается **`413 Request too large`** для тела > 1 MB |
| Неконтролируемый объём list-ответов из БД | Эндпоинты списков с `Query(..., ge=..., le=...)` и `.limit().offset()` | Просмотр сигнатур в **`app/main.py`** (`list_applications`, `list_students`, `list_courses`, …) |
| CSV formula injection при экспорте | `_csv_safe_cell()` + потоковый CSV | **`scripts/evidence_checks.py`**: строка с `=HYPERLINK` в БД → в экспорте префикс **`'`** перед формулой |
| Log forging через CR/LF в полях лога | `_log_safe()` во всех `log.info`, где есть пользовательский ввод | Поиск по **`app/main.py`**: `_log_safe(` рядом с email/program/actor |
| Слабый/дефолтный JWT-секрет | `jwt_secret()` без дефолта + минимальная длина; TTL в диапазоне | **`app/auth.py`**: при отсутствии `JWT_SECRET` — ошибка при выдаче токена |
| Админ-функция без проверки роли | `require_dean` на `/auth/users` | **`scripts/evidence_checks.py`**: teacher → **`403 Dean only`** |

**Итог:** перечисленные sinks (память, БД→RAM, CSV-ответ, лог-файл, выдача JWT) закрыты соответствующими мерами в репозитории; часть проверок воспроизводится автоматически скриптом `scripts/evidence_checks.py`, остальное — по ссылкам на модули выше.

#### Подтверждение ссылками на актуальный код (не только описание)

Ниже — фрагменты **текущего** репозитория; по ним видно, что мера защиты реально внедрена, а не задекларирована в отчёте.

1. **Лимит тела запроса без полной загрузки в память** — `limited_receive()`, накопление `received`, при превышении — `413`:

```24:58:c:\Users\Alish\Desktop\inv\app\security_middleware.py
    async def __call__(self, scope, receive, send) -> None:
        ...
        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            ...
            body = message.get("body", b"")
            received += len(body)
            if received > self.max_body_bytes:
                raise _MaxBodyExceeded
            return message

        try:
            await self.app(scope, limited_receive, send)
        except _MaxBodyExceeded:
            await PlainTextResponse("Request too large", status_code=413)(scope, receive, send)
```

2. **Пагинация list-эндпоинтов** — пример `GET /applications`: `Query(ge=..., le=...)` и `.limit().offset()`:

```194:204:c:\Users\Alish\Desktop\inv\app\main.py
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
```

3. **Объектная авторизация в SQL для списка оценок (teacher)** — фильтр `created_by_user_id` до выборки:

```443:467:c:\Users\Alish\Desktop\inv\app\main.py
@app.get("/students/{student_id}/grades", response_model=list[GradeOut])
def list_student_grades(
    ...
    if actor.role == UserRole.teacher:
        q = q.where(Grade.created_by_user_id == actor.id)

    grades = db.scalars(q).all()
```

4. **Санация логов и защита CSV при экспорте** — функции и их использование в экспорте:

```55:74:c:\Users\Alish\Desktop\inv\app\main.py
def _log_safe(value: object) -> str:
    ...
    return s.replace("\r", "\\r").replace("\n", "\\n").replace("\t", "\\t")

def _csv_safe_cell(value: object) -> str:
    ...
    if s and s[0] in ("=", "+", "-", "@"):
        return "'" + s
    return s
```

```495:511:c:\Users\Alish\Desktop\inv\app\main.py
        for a in db.scalars(q):
            w.writerow(
                [
                    a.id,
                    _csv_safe_cell(a.full_name),
                    _csv_safe_cell(a.email),
                    _csv_safe_cell(a.program),
                    ...
                ]
            )
    ...
    return StreamingResponse(_iter_rows(), media_type="text/csv; charset=utf-8", headers=headers)
```

5. **Криптографический контракт JWT** — отсутствие дефолтного секрета и allowlist TTL:

```23:43:c:\Users\Alish\Desktop\inv\app\auth.py
def jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET", "")
    if not secret:
        raise RuntimeError("JWT_SECRET is not set")
    if len(secret) < 32:
        raise RuntimeError("JWT_SECRET is too short (min 32 chars recommended)")
    return secret

def jwt_access_ttl_minutes() -> int:
    ...
    if ttl < 1 or ttl > 24 * 60:
        raise RuntimeError("JWT_ACCESS_TTL_MINUTES out of allowed range (1..1440)")
```

**Динамическое подтверждение (логи/скрипт):** при запущенном API с заданными `JWT_SECRET` и `JWT_ACCESS_TTL_MINUTES` выполните `python scripts/evidence_checks.py` — в выводе должны быть `413`, `CSV export ... True`, `403 Dean only`, `429` после серии неуспешных входов (см. раздел «Логи/скриншоты» ниже в этом файле).

---

## Задание 3 — аудит AuthN/AuthZ/Crypto + модернизация

### Матрица доступа по ролям

Полная матрица по HTTP-эндпоинтам приведена **выше** (раздел **«Матрица ролей и доступа»**). Ниже — сжатая матрица по **типам ресурсов** (для сдачи в одном месте).

| Ресурс / действие | dean | teacher | Публично (без JWT) |
|---|---|---|---|
| Пользователи (`/auth/users`, bootstrap `/auth/register`) | полный контроль создания | ❌ | только первый `register` при пустой БД |
| Заявки на зачисление | просмотр, одобрение | ❌ | подача `POST /applications` |
| Студенты, курсы, зачисления | CRUD по MVP | ❌ | ❌ |
| Оценки: создание | ✅ | ✅ | ❌ |
| Оценки: чтение/изменение конкретной `grade_id` | любые | только **свои** (`created_by_user_id`) | ❌ |
| Список оценок студента | все | только **свои** (фильтр в SQL) | ❌ |
| Экспорт заявок CSV | ✅ | ❌ | ❌ |

---

### Перечень криптографических рисков (выявленные → статус)

| № | Риск | Последствия | Статус в коде |
|---:|---|---|---|
| K1 | Слабый или **захардкоженный** секрет подписи JWT | подделка токенов, полный обход AuthZ | **Устранён**: `JWT_SECRET` обязателен, минимум 32 символа (`app/auth.py`) |
| K2 | Неконтролируемый срок жизни access-токена (ошибка конфигурации) | долгоживущие украденные токены | **Устранён**: allowlist TTL `1..1440` мин (`jwt_access_ttl_minutes`) |
| K3 | Хранение паролей в открытом виде | утечка БД = компрометация паролей | **Снят риск по дизайну**: bcrypt через passlib (`hash_password` / `verify_password`) |
| K4 | Утечка пароля в логи | компрометация учётки | **Снят риск по дизайну**: в `log.info` нет `payload.password` |
| K5 | Bruteforce `/auth/login` | подбор пароля dean/teacher | **Устранён**: in-memory limiter (окно попыток + lockout + `429`) |

---

### Перечень authorization-рисков (выявленные → статус)

| № | Риск | Последствия | Статус в коде |
|---:|---|---|---|
| A1 | Админ-функции без проверки роли | teacher создаёт пользователей | **Устранён**: `Depends(require_dean)` на `/auth/users` и др. (`app/deps.py`, `app/main.py`) |
| A2 | Доступ к оценке по `grade_id` без проверки «чья оценка» | teacher читает/меняет чужие оценки | **Устранён**: `_can_view_grade` / `_can_edit_grade` + `403` (`app/main.py`) |
| A3 | Список оценок студента: фильтр только в Python после выборки | лишние данные в памяти / логическая ошибка | **Устранён**: для teacher условие `created_by_user_id` в **SQL** (`list_student_grades`) |
| A4 | Доверие к полю `role` из JWT без сверки с БД | privilege escalation при компрометации секрета | **Частично снят**: `get_current_user` всегда грузит `User` из БД по `sub` (`app/deps.py`); роль в токене — вспомогательная, серверные проверки завязаны на `user.role` из БД |
| A5 | Публичная подача заявок | спам/DoS по контенту | **Частично**: лимит тела + Pydantic; отдельно — антиспам/captcha (не в MVP) |

---

### Исправленные фрагменты кода (задание 3)

**1) Роль и идентичность только после валидации JWT и загрузки пользователя из БД**

```15:35:c:\Users\Alish\Desktop\inv\app\deps.py
def get_current_user(db: Session = Depends(get_db), token: str = Depends(oauth2_scheme)) -> User:
    payload = decode_token(token)
    sub = payload.get("sub")
    if not sub:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")

    user = db.scalar(select(User).where(User.email == sub))
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Inactive user")
    return user


def require_dean(user: User = Depends(get_current_user)) -> User:
    if user.role != UserRole.dean:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Dean only")
    return user
```

**2) Криптография JWT: секрет и TTL**

```23:55:c:\Users\Alish\Desktop\inv\app\auth.py
def jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET", "")
    if not secret:
        raise RuntimeError("JWT_SECRET is not set")
    if len(secret) < 32:
        raise RuntimeError("JWT_SECRET is too short (min 32 chars recommended)")
    return secret

def jwt_access_ttl_minutes() -> int:
    ...
    if ttl < 1 or ttl > 24 * 60:
        raise RuntimeError("JWT_ACCESS_TTL_MINUTES out of allowed range (1..1440)")
    return ttl

def create_access_token(*, subject: str, role: UserRole) -> str:
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=jwt_access_ttl_minutes())
    payload = {"sub": subject, "role": role.value, "iat": int(now.timestamp()), "exp": int(exp.timestamp())}
    return jwt.encode(payload, jwt_secret(), algorithm="HS256")
```

**3) Объектная авторизация для оценок (чтение/изменение по `grade_id`)**

```98:108:c:\Users\Alish\Desktop\inv\app\main.py
def _can_view_grade(*, actor: User, grade: Grade) -> bool:
    if actor.role == UserRole.dean:
        return True
    if actor.role == UserRole.teacher:
        return grade.created_by_user_id == actor.id
    return False


def _can_edit_grade(*, actor: User, grade: Grade) -> bool:
    return _can_view_grade(actor=actor, grade=grade)
```

```395:416:c:\Users\Alish\Desktop\inv\app\main.py
@app.get("/grades/{grade_id}", response_model=GradeOut)
def get_grade(grade_id: int, db: Session = Depends(get_db), actor: User = Depends(require_teacher_or_dean)) -> GradeOut:
    g = db.get(Grade, grade_id)
    if not g:
        raise HTTPException(status_code=404, detail="Grade not found")
    if not _can_view_grade(actor=actor, grade=g):
        raise HTTPException(status_code=403, detail="Forbidden")
    return GradeOut.model_validate(g, from_attributes=True)
```

**4) Пример админ-эндпоинта: создание пользователя только деканом**

```136:137:c:\Users\Alish\Desktop\inv\app\main.py
@app.post("/auth/users", response_model=UserOut)
def create_user(payload: UserCreate, db: Session = Depends(get_db), dean: User = Depends(require_dean)) -> UserOut:
```

---

### Краткое архитектурное обоснование принятых мер

1. **Разделение слоёв**: аутентификация (`decode_token` + загрузка `User`) отделена от авторизации (`require_dean`, `require_teacher_or_dean`, `_can_*_grade`). Это упрощает аудит: каждый эндпоинт явно объявляет зависимости `Depends(...)`.

2. **Fail-closed для криптографии**: отсутствие `JWT_SECRET` не приводит к «тихому» небезопасному режиму — приложение не должно выдавать токены с известным ключом. TTL ограничен сверху, чтобы конфигурационная ошибка не превращалась в долгоживущие bearer-токены.

3. **Сервер — источник истины для роли**: даже если клиент подделает claims в JWT, операции с данными завязаны на объект `User`, полученный из БД после проверки подписи.

4. **Объектная авторизация в двух местах по необходимости**: для **одиночного** ресурса (`GET/PUT /grades/{id}`) — проверка после `db.get` (есть объект `Grade`); для **списка** оценок студента — условие в **SQL**, чтобы не выбирать лишние строки и не полагаться на пост-фильтрацию в Python.

5. **Пароли**: только хеш в БД; политика длины пароля на границе API (Pydantic) согласована с ограничением bcrypt (72 байта).

**CWE (исторический контекст крипто-дефолта):** CWE-798 / CWE-321 — относились к риску дефолтного секрета; в текущей версии закрыто обязательным `JWT_SECRET`.

---

## Задание 4 — 5 реальных уязвимостей проекта + CVSS v4.0

### Исключение пересечения с практикой №4

В **практической работе №4** в проекте разобраны отдельные демо-классы: SQLi, command injection, path traversal, XSS, hardcoded secret (файл `app/insecure_examples.py`).  
**Ниже — пять других, реально относящихся к боевому MVP** (`app/main.py`, `app/security_middleware.py`, `app/auth.py`, middleware, экспорт, логирование). Они **не дублируют** те демо-примеры.

---

### Официальный калькулятор CVSS v4.0

1. Откройте калькулятор FIRST: [https://www.first.org/cvss/calculator/4.0](https://www.first.org/cvss/calculator/4.0).
2. Вставьте в поле **Vector String** значение из колонки **CVSS v4.0 Vector** таблицы ниже.
3. Убедитесь, что **Base Score** и **Severity** совпадают с колонками **Score** и **Severity** (оценка в отчёте получена по той же спецификации v4.0, алгоритм проверен через пакет `cvss` 3.6 в локальном окружении).

---

### Таблица уязвимостей и CVSS v4.0

| № | Уязвимость | Модуль | Точка входа | Sink | Возможные последствия | CVSS v4.0 Vector | Score | Severity | Обоснование метрик (кратко) | Приоритет исправления |
|---:|---|---|---|---|---|---|---:|---|---|---|
| 1 | Нет rate limiting / блокировки при переборе пароля | `app/main.py` | `POST /auth/login` (JSON: `email`, `password`) | Проверка пароля + выдача JWT | компрометация учёток dean/teacher, полный обход AuthZ | `CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:N/VC:H/VI:H/VA:N/SC:N/SI:N/SA:N` | **9.3** | Critical | Сеть (`AV:N`), низкая сложность (`AC:L`), без привилегий (`PR:N`), без участия пользователя (`UI:N`); высокий ущерб **конфиденциальности и целостности** аккаунта (`VC:H`, `VI:H`), без прямого упора в доступность сервиса (`VA:N`) | **P0** (устранено: rate limiter + lockout + `429`) |
| 2 | DoS: полная буферизация тела HTTP до проверки лимита | `app/security_middleware.py` | Любой `POST`/`PUT` с большим телом (в т.ч. chunked) | Память процесса (буфер тела) | OOM, отказ в обслуживании | `CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:N/VC:N/VI:N/VA:H/SC:N/SI:N/SA:N` | **8.7** | High | Удалённо, просто, без прав; ущерб прежде всего **доступности** (`VA:H`), без C/I на данных приложения в классической модели | **P0** (устранено: потоковый лимит + `413`) |
| 3 | DoS: неконтролируемые list-выборки из БД | `app/main.py` | `GET /applications`, `/students`, `/courses`, … (JWT) | `db.scalars(...).all()` без верхней границы | перегрузка БД и RAM, задержки | `CVSS:4.0/AV:N/AC:L/AT:N/PR:L/UI:N/VC:N/VI:N/VA:L/SC:N/SI:N/SA:N` | **5.3** | Medium | Нужна **аутентификация** (`PR:L`); ущерб доступности умеренный (`VA:L`) — атака «тяжёлая», но обычно не мгновенный total outage | **P1** (устранено: `limit`/`offset` + `le`) |
| 4 | CSV injection (формулы) при экспорте заявок | `app/main.py` | `GET /exports/applications.csv` (Bearer dean) + ранее `POST /applications` | Ответ `text/csv` → открытие в Excel/Sheets | выполнение формул, утечки, фишинг | `CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:P/VC:N/VI:N/VA:N/SC:H/SI:H/SA:N` | **6.4** | Medium | Экспорт доступен после входа декана; для реализации часто нужно **открытие файла жертвой** (`UI:P`); ущерб переносится на **последующую систему** (`SC:H`, `SI:H`) | **P1** (устранено: `_csv_safe_cell` + streaming) |
| 5 | Log forging (CR/LF) в пользовательских полях | `app/main.py` | События после `POST` (заявки, логин, …) | `logging` → `logs/app.log` | подделка строк лога, срыв расследований | `CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:N/VC:N/VI:L/VA:N/SC:N/SI:N/SA:N` | **6.9** | Medium | Удалённо и просто; **целостность** журнала страдает ограниченно (`VI:L`), без прямого чтения чужих данных приложения | **P2** (устранено: `_log_safe`) |

**CWE (для справки в отчёте преподавателю):** №1 — CWE-307; №2,3 — CWE-400; №4 — CWE-1236; №5 — CWE-117.

---

### Вывод: совпадает ли высокий CVSS с реальным приоритетом в данном MVP?

**В целом да, но не всегда один в один.**

- Уязвимость **№1 (CVSS 9.3, Critical)** — для MVP «деканат + оценки» компрометация учётки **dean** даёт максимальный ущерб бизнесу (данные студентов, заявки, пользователи), поэтому **реальный приоритет P0** совпадает с высоким баллом, даже если формально «доступность» (VA) в векторе не максимальна.
- Уязвимость **№2 (8.7, High)** — для учебного стенда DoS может казаться «менее страшным», чем кража аккаунта, но при публичном `POST /applications` и общем API **реальный приоритет тоже P0**: сервис падает для всех.
- Уязвимость **№4 (6.4)** ниже №2 по баллу, но для сценария «декан качает CSV в Excel» **бизнес-риск может ощущаться выше**, чем у №5 (логи): поэтому в таблице приоритет **P1** у CSV и **P2** у log forging — это **намеренное расхождение** «CVSS vs операционный приоритет».
- **Итог для сдачи:** CVSS хорошо ранжирует *техническую тяжесть* и *типовой* exploitability, но **приоритет исправления** в MVP нужно согласовывать с **ролью данных** (ПДн/оценки) и **типичным сценарием использования** (Excel, многопользовательский доступ).

---

## “До/После” по уязвимостям (фрагменты + объяснение + подтверждение)

### 1) DoS: лимит тела запроса (CWE-400)
- **До**: `await request.body()` в middleware (полная буферизация).
- **После**: потоковый подсчёт байт в `receive()` и ранний `413`.
- **Подтверждение**: `scripts/evidence_checks.py` показывает `413 Request too large`.

### 2) DoS: неограниченные list-эндпоинты (CWE-400)
- **До**: `.all()` без `limit/offset`.
- **После**: `Query(ge/le)` + `.limit().offset()`.
- **Подтверждение**: параметры присутствуют в сигнатурах эндпоинтов (см. код), верхние границы ограничивают объём выдачи.

### 3) CSV injection (CWE-1236)
- **До**: экспорт без нейтрализации формул (концептуально).
- **После**: `_csv_safe_cell()` добавляет `'` перед `= + - @`, экспорт потоковый.
- **Подтверждение**: `scripts/evidence_checks.py` печатает `CSV export contains escaped formula ... True`.

### 4) Log forging (CWE-117)
- **До**: логирование сырых полей (email/program) могло включать CR/LF и “подделывать” строки лога.
- **После**: `_log_safe()` заменяет `\\r\\n\\t` на безопасные последовательности.
- **Подтверждение**: статический анализ кода (просмотр `log.info` вызовов) — пользовательские поля проходят через `_log_safe()`.

### 5) JWT secret default / TTL (crypto hardening)
- **До**: секрет мог быть предсказуемым/дефолтным; TTL без allowlist.
- **После**: `JWT_SECRET` обязателен, min length; TTL `1..1440`.
- **Подтверждение**: запуск без `JWT_SECRET` приводит к ошибке при попытке выдачи токена.

---

## Результаты SCA (pip-audit) и SAST

### pip-audit
Запуск: `python -m pip_audit -l -v`  
Результат: **No known vulnerabilities found** (после обновления `urllib3` до 2.7.0).

### Bandit (SAST)
Запуск: `bandit -r app scripts -f txt`  
Результат: предупреждения **в основном в `app/insecure_examples.py` (демо-уязвимости) и `scripts/seed.py` (тестовые пароли)**.  
Боевой код `app/main.py`, `app/auth.py`, `app/security_middleware.py` — без High/Medium находок Bandit.

### Semgrep (SAST)
Запуск: `semgrep --config auto app scripts`  
Результат: **нет находок**.

---

## Логи/скриншоты, подтверждающие исправления

Вывод проверки (см. `scripts/evidence_checks.py`):

```text
Max body size (expect 413): 413 Request too large
CSV export contains escaped formula (expect True): True
Teacher cannot call /auth/users (expect 403): 403 {"detail":"Dean only"}
Login with correct password after brute-force (expect 429): 429 {"detail":"Too many login attempts. Try again later."}
```

