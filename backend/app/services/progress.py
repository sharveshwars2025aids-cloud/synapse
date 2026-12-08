import threading
from datetime import datetime, timezone
from typing import Literal

from fastapi import WebSocket
from pydantic import BaseModel, Field

ProgressEventType = Literal[
    "session_snapshot",
    "round_started",
    "agent_started",
    "agent_completed",
    "awaiting_confirmation",
    "synthesis_started",
    "completed",
    "ended_early",
    "failed",
]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def is_allowed_ws_origin(origin: str | None, allowed_origins: list[str]) -> bool:
    """Validate WebSocket Origin header against configured CORS origins."""
    if origin is None:
        return True
    normalized = origin.strip().rstrip("/")
    if not normalized:
        return False
    allowed = {
        item.strip().rstrip("/")
        for item in allowed_origins
        if item.strip() and item.strip() != "*"
    }
    return normalized in allowed


class ProgressEvent(BaseModel):
    type: ProgressEventType
    session_id: str
    status: str
    round_number: int | None = None
    step_name: str | None = None
    agent_role: str | None = None
    sequence_number: int | None = None
    message: str
    error_code: str | None = None
    confirmation_question: str | None = None
    timestamp: str = Field(default_factory=_utc_now_iso)


class SessionProgressHub:
    """In-memory per-session WebSocket fan-out and active-run concurrency guard."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: dict[str, set[WebSocket]] = {}
        self._active_runs: set[str] = set()

    def try_acquire_run(self, session_id: str) -> bool:
        with self._lock:
            if session_id in self._active_runs:
                return False
            self._active_runs.add(session_id)
            return True

    def release_run(self, session_id: str) -> None:
        with self._lock:
            self._active_runs.discard(session_id)

    def is_run_active(self, session_id: str) -> bool:
        with self._lock:
            return session_id in self._active_runs

    def register(self, session_id: str, websocket: WebSocket) -> None:
        with self._lock:
            self._subscribers.setdefault(session_id, set()).add(websocket)

    def unregister(self, session_id: str, websocket: WebSocket) -> None:
        with self._lock:
            sockets = self._subscribers.get(session_id)
            if not sockets:
                return
            sockets.discard(websocket)
            if not sockets:
                self._subscribers.pop(session_id, None)

    async def publish(self, event: ProgressEvent) -> None:
        with self._lock:
            targets = list(self._subscribers.get(event.session_id, ()))

        if not targets:
            return

        payload = event.model_dump()
        dead: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)

        if dead:
            with self._lock:
                sockets = self._subscribers.get(event.session_id)
                if sockets:
                    for ws in dead:
                        sockets.discard(ws)
                    if not sockets:
                        self._subscribers.pop(event.session_id, None)
