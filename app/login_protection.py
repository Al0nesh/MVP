from __future__ import annotations

import os
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from threading import Lock


def _env_int(name: str, default: int, min_value: int, max_value: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as e:
        raise RuntimeError(f"{name} must be an integer") from e
    if value < min_value or value > max_value:
        raise RuntimeError(f"{name} must be in range {min_value}..{max_value}")
    return value


@dataclass
class _AttemptState:
    failures: deque[datetime] = field(default_factory=deque)
    locked_until: datetime | None = None
    last_seen: datetime | None = None


class LoginRateLimiter:
    """
    In-memory protection against brute-force attempts.
    Suitable for MVP/single-process deployment.
    """

    def __init__(
        self,
        *,
        max_attempts: int = 5,
        window_seconds: int = 60,
        lockout_seconds: int = 300,
        max_keys: int = 10_000,
    ) -> None:
        self.max_attempts = max_attempts
        self.window = timedelta(seconds=window_seconds)
        self.lockout = timedelta(seconds=lockout_seconds)
        self.max_keys = max_keys
        self._states: dict[str, _AttemptState] = {}
        self._lock = Lock()

    def is_limited(self, key: str) -> tuple[bool, int]:
        now = datetime.now(timezone.utc)
        with self._lock:
            self._gc(now)
            state = self._states.get(key)
            if not state:
                return False, 0
            state.last_seen = now
            if state.locked_until and state.locked_until > now:
                retry_after = int((state.locked_until - now).total_seconds())
                return True, max(1, retry_after)
            return False, 0

    def register_failure(self, key: str) -> None:
        now = datetime.now(timezone.utc)
        with self._lock:
            self._gc(now)
            state = self._states.get(key)
            if not state:
                if len(self._states) >= self.max_keys:
                    self._evict_oldest()
                state = _AttemptState()
                self._states[key] = state
            state.last_seen = now
            state.failures.append(now)
            self._drop_old_failures(state, now)
            if len(state.failures) >= self.max_attempts:
                state.locked_until = now + self.lockout
                state.failures.clear()

    def register_success(self, key: str) -> None:
        with self._lock:
            self._states.pop(key, None)

    def _drop_old_failures(self, state: _AttemptState, now: datetime) -> None:
        cutoff = now - self.window
        while state.failures and state.failures[0] < cutoff:
            state.failures.popleft()

    def _gc(self, now: datetime) -> None:
        stale_before = now - max(self.window, self.lockout) - timedelta(minutes=5)
        stale_keys: list[str] = []
        for key, state in self._states.items():
            self._drop_old_failures(state, now)
            lock_expired = not state.locked_until or state.locked_until <= now
            no_recent_activity = not state.last_seen or state.last_seen < stale_before
            if lock_expired and not state.failures and no_recent_activity:
                stale_keys.append(key)
        for key in stale_keys:
            self._states.pop(key, None)

    def _evict_oldest(self) -> None:
        oldest_key: str | None = None
        oldest_seen: datetime | None = None
        for key, state in self._states.items():
            seen = state.last_seen
            if seen is None:
                oldest_key = key
                break
            if oldest_seen is None or seen < oldest_seen:
                oldest_seen = seen
                oldest_key = key
        if oldest_key is not None:
            self._states.pop(oldest_key, None)


def build_login_rate_limiter() -> LoginRateLimiter:
    return LoginRateLimiter(
        max_attempts=_env_int("LOGIN_MAX_ATTEMPTS", default=5, min_value=1, max_value=20),
        window_seconds=_env_int("LOGIN_WINDOW_SECONDS", default=60, min_value=5, max_value=3600),
        lockout_seconds=_env_int("LOGIN_LOCKOUT_SECONDS", default=300, min_value=5, max_value=86_400),
        max_keys=_env_int("LOGIN_RATE_LIMIT_MAX_KEYS", default=10_000, min_value=100, max_value=200_000),
    )
