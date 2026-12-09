"""Limitation simple en mémoire des tentatives de login (par IP / e-mail)."""

from __future__ import annotations

import time
from collections import defaultdict
from threading import Lock

_lock = Lock()
_attempts: dict[str, list[float]] = defaultdict(list)

WINDOW_SECONDS = 15 * 60
MAX_ATTEMPTS = 10


def check_login_rate_limit(key: str) -> None:
    """Lève ValueError si trop de tentatives."""
    now = time.monotonic()
    with _lock:
        stamps = [t for t in _attempts[key] if now - t < WINDOW_SECONDS]
        _attempts[key] = stamps
        if len(stamps) >= MAX_ATTEMPTS:
            raise ValueError(
                "Trop de tentatives de connexion. Réessayez dans quelques minutes."
            )


def record_login_failure(key: str) -> None:
    with _lock:
        _attempts[key].append(time.monotonic())


def clear_login_failures(key: str) -> None:
    with _lock:
        _attempts.pop(key, None)
