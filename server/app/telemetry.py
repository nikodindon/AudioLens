"""Optional local timing diagnostics; never records audio, text or credentials."""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

logger = logging.getLogger("audiolens.metrics")
_session: ContextVar[str | None] = ContextVar("metrics_session", default=None)


@contextmanager
def session_scope(session_id: str) -> Iterator[None]:
    """Correlate a server-generated session across tasks and threads."""
    token = _session.set(session_id)
    try:
        yield
    finally:
        _session.reset(token)


def event(stage: str, value: int) -> None:
    """Record numeric measurements without audio or transcript data."""
    if enabled():
        logger.info(
            "stage=%s value=%d monotonic_ms=%.3f session_id=%s",
            stage,
            value,
            time.monotonic() * 1000,
            _session.get() or "none",
        )


def enabled() -> bool:
    return os.environ.get("AUDIO_LENS_METRICS") == "1"


@contextmanager
def measure(stage: str) -> Iterator[None]:
    if not enabled():
        yield
        return
    started = time.monotonic()
    try:
        yield
    finally:
        logger.info(
            "stage=%s duration_ms=%.3f monotonic_ms=%.3f session_id=%s",
            stage,
            (time.monotonic() - started) * 1000,
            time.monotonic() * 1000,
            _session.get() or "none",
        )
