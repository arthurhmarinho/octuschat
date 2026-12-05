"""`Server-Timing` e o aviso de rota lenta (parte precisa de TEST_DATABASE_URL)."""

import logging
import re

import httpx
import pytest
from httpx import ASGITransport

from app import crud
from app.core import timing
from app.core.config import settings
from app.core.database import get_session
from app.main import app
from tests.conftest import requires_pg

SECRET = "segredo-de-teste"
HEADER = re.compile(r'^app;dur=[\d.]+, db;dur=[\d.]+;desc="(\d+) consultas"$')


def queries(response) -> int:
    match = HEADER.match(response.headers["server-timing"])
    assert match, response.headers["server-timing"]
    return int(match[1])


def client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://t")


@pytest.fixture
async def world(pg_sessions, monkeypatch):
    monkeypatch.setattr(settings, "api_secret", SECRET)
    timing.instrument(pg_sessions.kw["bind"].sync_engine)

    async def override():
        async with pg_sessions() as s:
            yield s

    app.dependency_overrides[get_session] = override
    async with pg_sessions() as db:
        user = await crud.user.create(db, "a@x.com", "A", "senha-do-usuario-a", must_change_password=False)
    async with client() as c:
        yield {"c": c, "uid": user.id}
    app.dependency_overrides.clear()


@requires_pg
async def test_rota_autenticada_traz_o_header_com_as_consultas(world):
    r = await world["c"].get(
        "/instagram/accounts",
        headers={"X-Octus-Secret": SECRET, "X-Octus-User": str(world["uid"])},
    )
    assert r.status_code == 200
    assert queries(r) > 0


async def test_health_responde_com_zero_consultas():
    async with client() as c:
        r = await c.get("/health")
    assert queries(r) == 0


@requires_pg
async def test_log_de_lentidao_usa_o_modelo_da_rota_sem_query_string(world, monkeypatch, caplog):
    monkeypatch.setattr(timing, "SLOW_MS", -1)
    # Os testes de migração chamam `fileConfig`, que desliga os loggers já criados.
    monkeypatch.setattr(timing.logger, "disabled", False)
    caplog.set_level(logging.WARNING, logger="inboxpilot.timing")
    await world["c"].get("/auth/invites/token-super-secreto?x=segredo-na-query", headers={"X-Octus-Secret": SECRET})
    await world["c"].get("/conversations?account_id=conta-na-query", headers={"X-Octus-Secret": SECRET})
    await world["c"].get("/nao-existe/abc?sig=1")
    lines = [r.getMessage() for r in caplog.records if r.name == "inboxpilot.timing"]
    assert len(lines) == 3
    assert "GET /auth/invites/{token} " in lines[0]
    assert "GET /conversations " in lines[1]
    assert "GET ? " in lines[2]
    for line in lines:
        assert not re.search(r"secreto|segredo|conta-na-query|abc|sig=|account_id", line)


async def test_requisicao_rapida_nao_gera_aviso(caplog):
    caplog.set_level(logging.WARNING, logger="inboxpilot.timing")
    async with client() as c:
        await c.get("/health")
    assert not [r for r in caplog.records if r.name == "inboxpilot.timing"]
