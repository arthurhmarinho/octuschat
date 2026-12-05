"""Quanto de cada requisição é banco: header `Server-Timing` e aviso de rota lenta.

O middleware cria um objeto de estatísticas por requisição e os eventos do
engine só o alteram. Fora de uma requisição (o worker da fila) não há objeto, e
nada é contado.

O log usa o modelo da rota (`/auth/invites/{token}`), nunca o caminho recebido:
ele pode levar um token de convite ou uma query string.
"""

import logging
import time
from contextvars import ContextVar
from dataclasses import dataclass

from sqlalchemy import event
from sqlalchemy.engine import Engine

logger = logging.getLogger("inboxpilot.timing")

SLOW_MS = 1000


@dataclass
class Stats:
    queries: int = 0
    db_ms: float = 0.0
    # Resposta já entregue: as tarefas de fundo não entram na conta da rota.
    done: bool = False


_stats: ContextVar[Stats | None] = ContextVar("request_stats", default=None)
_STARTED = "octus_query_started"


def _active() -> Stats | None:
    stats = _stats.get()
    return None if stats is None or stats.done else stats


def _before(conn, cursor, statement, parameters, context, executemany):
    if _active() is not None:
        setattr(context, _STARTED, time.perf_counter())


def _after(conn, cursor, statement, parameters, context, executemany):
    stats = _active()
    started = getattr(context, _STARTED, None)
    if stats is not None and started is not None:
        stats.queries += 1
        stats.db_ms += (time.perf_counter() - started) * 1000


def instrument(engine: Engine) -> None:
    """Liga a contagem num engine síncrono (`AsyncEngine.sync_engine`)."""
    if not event.contains(engine, "before_cursor_execute", _before):
        event.listen(engine, "before_cursor_execute", _before)
        event.listen(engine, "after_cursor_execute", _after)


class ServerTimingMiddleware:
    """ASGI puro: a rota roda na mesma task e enxerga o mesmo `ContextVar`."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        stats = Stats()
        token = _stats.set(stats)
        started = time.perf_counter()

        def finish() -> None:
            if stats.done:
                return
            stats.done = True
            total = (time.perf_counter() - started) * 1000
            if total > SLOW_MS:
                route = getattr(scope.get("route"), "path", None) or "?"
                logger.warning(
                    "Rota lenta: %s %s total=%.0fms consultas=%d banco=%.0fms",
                    scope["method"], route, total, stats.queries, stats.db_ms,
                )

        async def timed_send(message):
            if message["type"] == "http.response.start":
                total = (time.perf_counter() - started) * 1000
                value = (
                    f"app;dur={total:.1f}, "
                    f'db;dur={stats.db_ms:.1f};desc="{stats.queries} consultas"'
                )
                headers = [*message.get("headers", []), (b"server-timing", value.encode())]
                message = {**message, "headers": headers}
            await send(message)
            if message["type"] == "http.response.body" and not message.get("more_body"):
                finish()

        try:
            await self.app(scope, receive, timed_send)
        finally:
            finish()
            _stats.reset(token)
