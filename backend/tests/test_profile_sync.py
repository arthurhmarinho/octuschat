"""Sincronização de @ e foto da conta (precisa de TEST_DATABASE_URL)."""

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from httpx import ASGITransport

from app import crud
from app.core.config import settings
from app.core.database import get_session
from app.main import app
from app.services import instagram_api, profile_sync, token_service
from tests.conftest import requires_pg

pytestmark = requires_pg

SECRET = "segredo-de-teste"
PIC = "https://cdn.exemplo/foto-assinada?sig=abc"


def hdr(user_id):
    return {"X-Octus-Secret": SECRET, "X-Octus-User": str(user_id)}


@pytest.fixture
async def world(pg_sessions, monkeypatch, fernet_key):
    monkeypatch.setattr(settings, "api_secret", SECRET)
    profile_sync._failed_at.clear()
    profile_sync._in_progress.clear()
    calls = {"n": 0, "profile": {"user_id": "wh1", "username": "novo_arroba", "profile_picture_url": PIC}, "error": None}

    async def get_profile(_uid, _tok):
        calls["n"] += 1
        if calls["error"]:
            raise calls["error"]
        return calls["profile"]

    monkeypatch.setattr(instagram_api, "get_profile", get_profile)

    requests = []

    async def override():
        async with pg_sessions() as s:
            requests.append(s)
            yield s

    app.dependency_overrides[get_session] = override
    async with pg_sessions() as db:
        a = await crud.user.create(db, "a@x.com", "A", "senha-do-usuario-a", must_change_password=False)
        b = await crud.user.create(db, "b@x.com", "B", "senha-do-usuario-b")
        enc = token_service.encrypt_token("tok")
        await crud.account.upsert(db, "a1", enc, username="antigo", owner_user_id=a.id)
        await crud.account.upsert(db, "b1", enc, username="conta_b", owner_user_id=b.id)
    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        yield {"c": c, "s": pg_sessions, "a": a, "b": b, "calls": calls, "requests": requests}
    app.dependency_overrides.clear()


async def _set_synced(world, ig, when):
    async with world["s"]() as db:
        acc = await crud.account.get(db, ig)
        acc.profile_synced_at = when
        await db.commit()


async def test_sync_troca_o_arroba_e_guarda_a_foto(world):
    async with world["s"]() as db:
        acc = await crud.account.get(db, "a1")
        assert await profile_sync.sync_account_profile(db, acc) is True
    async with world["s"]() as db:
        acc = await crud.account.get(db, "a1")
        assert acc.username == "novo_arroba"
        assert acc.ig_id == "wh1"
        assert acc.profile_picture_url == PIC
        assert acc.profile_synced_at is not None


async def test_erro_190_marca_token_invalido_sem_levantar(world):
    world["calls"]["error"] = instagram_api.InstagramAPIError("token", status_code=400, code=190)
    async with world["s"]() as db:
        acc = await crud.account.get(db, "a1")
        assert await profile_sync.sync_account_profile(db, acc) is False
        assert acc.token_invalid_at is not None
        assert acc.username == "antigo"


async def test_token_ilegivel_nao_levanta(world):
    async with world["s"]() as db:
        acc = await crud.account.get(db, "a1")
        acc.access_token_enc = "lixo"
        assert await profile_sync.sync_account_profile(db, acc) is False


async def _username(world, ig) -> str:
    async with world["s"]() as db:
        return (await crud.account.get(db, ig)).username


async def test_listagem_com_perfil_velho_responde_na_hora_e_sincroniza_depois(world):
    r = await world["c"].get("/instagram/accounts", headers=hdr(world["a"].id))
    assert r.status_code == 200
    # a resposta não esperou a Meta...
    assert r.json()[0]["username"] == "antigo"
    assert r.json()[0]["profile_synced_at"] is None
    assert "profile_picture_url" not in r.json()[0]
    assert PIC not in r.text
    # ...e o cliente de teste espera a tarefa de fundo: o banco já tem o novo
    assert await _username(world, "a1") == "novo_arroba"
    assert world["calls"]["n"] == 1
    r = await world["c"].get("/instagram/accounts", headers=hdr(world["a"].id))
    assert r.json()[0]["username"] == "novo_arroba" and r.json()[0]["profile_synced_at"]
    assert world["calls"]["n"] == 1
    assert not profile_sync._in_progress


async def test_listagem_com_perfil_novo_nao_chama_a_api(world):
    await _set_synced(world, "a1", datetime.now(timezone.utc) - timedelta(hours=1))
    r = await world["c"].get("/instagram/accounts", headers=hdr(world["a"].id))
    assert r.json()[0]["username"] == "antigo"
    assert world["calls"]["n"] == 0
    await _set_synced(world, "a1", datetime.now(timezone.utc) - timedelta(hours=7))
    r = await world["c"].get("/instagram/accounts", headers=hdr(world["a"].id))
    assert r.json()[0]["username"] == "antigo"
    assert await _username(world, "a1") == "novo_arroba"


async def test_sincronizacao_de_fundo_nao_prende_a_conexao_do_pedido(world, monkeypatch):
    seen = []

    async def get_profile(_u, _t):
        seen.append(world["requests"][-1].in_transaction())
        return world["calls"]["profile"]

    monkeypatch.setattr(instagram_api, "get_profile", get_profile)
    await world["c"].get("/instagram/accounts", headers=hdr(world["a"].id))
    assert seen == [False]


async def test_tarefa_de_fundo_nao_prende_conexao_durante_a_meta(world, monkeypatch):
    mine, seen = [], []

    def factory():
        mine.append(world["s"]())
        return mine[-1]

    async def get_profile(_u, _t):
        seen.append(mine[-1].in_transaction())
        return world["calls"]["profile"]

    monkeypatch.setattr(profile_sync, "SessionLocal", factory)
    monkeypatch.setattr(instagram_api, "get_profile", get_profile)
    await profile_sync.refresh_in_background(["a1", "b1"])
    assert seen == [False, False]


async def test_duas_listagens_juntas_sincronizam_uma_vez(world, monkeypatch):
    calls = []

    async def slow(_u, _t):
        calls.append(1)
        await asyncio.sleep(0.2)
        return world["calls"]["profile"]

    monkeypatch.setattr(instagram_api, "get_profile", slow)
    await asyncio.gather(
        profile_sync.refresh_in_background(["a1"]),
        profile_sync.refresh_in_background(["a1"]),
    )
    assert len(calls) == 1 and not profile_sync._in_progress


async def test_falha_da_tarefa_de_fundo_nao_sobe_e_libera_a_conta(world, monkeypatch):
    def sem_banco():
        raise RuntimeError("banco fora")

    monkeypatch.setattr(profile_sync, "SessionLocal", sem_banco)
    await profile_sync.refresh_in_background(["a1"])
    assert not profile_sync._in_progress


async def test_falha_na_sincronizacao_nao_quebra_a_listagem_e_respeita_cooldown(world):
    world["calls"]["error"] = RuntimeError("Meta fora do ar")
    r = await world["c"].get("/instagram/accounts", headers=hdr(world["a"].id))
    assert r.status_code == 200 and r.json()[0]["username"] == "antigo"
    await world["c"].get("/instagram/accounts", headers=hdr(world["a"].id))
    assert world["calls"]["n"] == 1  # a 2ª listagem não repete a chamada


async def test_listagem_pula_conta_com_token_recusado(world):
    async with world["s"]() as db:
        acc = await crud.account.get(db, "a1")
        acc.token_invalid_at = datetime.now(timezone.utc)
        await db.commit()
    r = await world["c"].get("/instagram/accounts", headers=hdr(world["a"].id))
    assert r.status_code == 200 and world["calls"]["n"] == 0


async def test_sincronizacao_de_fundo_tem_timeout(world, monkeypatch):
    async def slow(_u, _t):
        await asyncio.sleep(5)

    monkeypatch.setattr(instagram_api, "get_profile", slow)
    monkeypatch.setattr(profile_sync, "REQUEST_TIMEOUT", 0.05)
    r = await world["c"].get("/instagram/accounts", headers=hdr(world["a"].id))
    assert r.status_code == 200
    assert "a1" in profile_sync._failed_at and not profile_sync._in_progress


async def test_sync_profile_forca_e_respeita_o_dono(world):
    await _set_synced(world, "a1", datetime.now(timezone.utc))
    r = await world["c"].post("/instagram/accounts/a1/sync-profile", headers=hdr(world["a"].id))
    assert r.status_code == 200 and r.json()["username"] == "novo_arroba"
    r = await world["c"].post("/instagram/accounts/b1/sync-profile", headers=hdr(world["a"].id))
    assert r.status_code == 404
    world["calls"]["error"] = RuntimeError("x")
    r = await world["c"].post("/instagram/accounts/a1/sync-profile", headers=hdr(world["a"].id))
    assert r.status_code == 502


async def test_worker_sincroniza_so_contas_validas(world):
    async with world["s"]() as db:
        b = await crud.account.get(db, "b1")
        b.token_invalid_at = datetime.now(timezone.utc)
        await db.commit()
        counts = await profile_sync.sync_all(db, await crud.account.list_syncable(db))
    assert counts == {"synced": 1, "failed": 0}
