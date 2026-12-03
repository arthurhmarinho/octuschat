"""Enriquecimento do perfil do contato: reconsulta a cada 24 h (precisa de TEST_DATABASE_URL)."""

from datetime import datetime, timedelta, timezone

import httpx
import pytest
from httpx import ASGITransport

from app import crud
from app.core.config import settings
from app.core.database import get_session
from app.main import app
from app.models.automation import Automation, TriggerType
from app.services import automation_engine as engine
from app.services import avatar, instagram_api, token_service
from tests.conftest import requires_pg

pytestmark = requires_pg


@pytest.fixture
async def setup(pg_sessions, monkeypatch, fernet_key):
    calls = {"n": 0, "result": {"username": "novo", "profile_pic": "https://cdn/x?sig=1"}}

    async def get_user_profile(_igsid, _tok):
        calls["n"] += 1
        r = calls["result"]
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(instagram_api, "get_user_profile", get_user_profile)
    async with pg_sessions() as db:
        await crud.account.upsert(db, "a1", token_service.encrypt_token("t"), username="conta")
        contact = await crud.contact.upsert(db, "a1", "555", username="velho", profile_pic="https://cdn/velha?sig=0")
        account = await crud.account.get(db, "a1")
        yield db, account, contact, calls


async def test_foto_antiga_e_sincronizada_ha_mais_de_24h_e_reconsultada(setup):
    db, account, contact, calls = setup
    contact.profile_synced_at = datetime.now(timezone.utc) - timedelta(hours=25)
    await db.commit()
    await engine._enrich_contact(db, account, contact, "t")
    assert calls["n"] == 1
    assert contact.username == "novo" and contact.profile_pic == "https://cdn/x?sig=1"
    assert datetime.now(timezone.utc) - contact.profile_synced_at < timedelta(minutes=1)


async def test_contato_legado_sem_synced_at_e_reconsultado_uma_vez(setup):
    db, account, contact, calls = setup
    await engine._enrich_contact(db, account, contact, "t")
    await engine._enrich_contact(db, account, contact, "t")
    assert calls["n"] == 1


async def test_sincronizado_ha_menos_de_24h_nao_e_reconsultado(setup):
    db, account, contact, calls = setup
    contact.profile_synced_at = datetime.now(timezone.utc) - timedelta(hours=23)
    await db.commit()
    await engine._enrich_contact(db, account, contact, "t")
    assert calls["n"] == 0 and contact.username == "velho"


async def test_erro_de_consentimento_grava_synced_at_e_nao_levanta(setup):
    db, account, contact, calls = setup
    calls["result"] = instagram_api.InstagramAPIError("User consent is required", 400, 230)
    await engine._enrich_contact(db, account, contact, "t")
    assert contact.profile_synced_at is not None
    assert contact.username == "velho" and contact.profile_pic == "https://cdn/velha?sig=0"
    await engine._enrich_contact(db, account, contact, "t")
    assert calls["n"] == 1  # não repete a cada mensagem


async def test_erro_190_marca_a_conta(setup):
    db, account, contact, calls = setup
    calls["result"] = instagram_api.InstagramAPIError("token", 400, 190)
    await engine._enrich_contact(db, account, contact, "t")
    assert account.token_invalid_at is not None


# ── Comentou primeiro, mandou DM depois ─────────────────────

CONSENT = instagram_api.InstagramAPIError("User consent is required", 400, 230)
PHOTO = "https://cdn/nova?sig=2"


@pytest.fixture
async def commenter(setup, monkeypatch):
    """Contato criado por um comentário, com a consulta de perfil recusada."""
    db, _account, _contact, calls = setup

    async def reply(*_a, **_k):
        return None

    async def valid_token(_db, _account):
        return "t"

    monkeypatch.setattr(instagram_api, "reply_privately_to_comment", reply)
    monkeypatch.setattr(token_service, "get_valid_token", valid_token)
    db.add(Automation(
        account_id="a1", name="auto", trigger=TriggerType.COMMENT_ANY,
        graph={"version": 3, "start": "m1", "edges": [],
               "nodes": [{"id": "m1", "type": "message", "text": "oi"}]},
    ))
    await db.commit()

    calls["result"] = CONSENT
    await engine.process_comment(db, "a1", "c1", "quero", "p1", "777", "comentou")
    contact = await crud.contact.find(db, "a1", "777")
    assert calls["n"] == 1
    assert contact.profile_synced_at is not None and contact.profile_pic is None
    calls["result"] = {"username": "comentou_novo", "profile_pic": PHOTO}
    return db, contact, calls


async def test_primeira_dm_logo_apos_o_comentario_reconsulta_o_perfil(commenter):
    db, contact, calls = commenter
    await engine.process_inbound_message(db, "a1", "777", "oi", mid="m1")
    await db.refresh(contact)
    assert calls["n"] == 2
    assert contact.profile_pic == PHOTO and contact.username == "comentou_novo"


async def test_segunda_dm_com_perfil_recem_sincronizado_nao_consulta(commenter):
    db, contact, calls = commenter
    calls["result"] = CONSENT  # a 1ª DM também falha: continua sem foto
    await engine.process_inbound_message(db, "a1", "777", "oi", mid="m1")
    assert calls["n"] == 2
    await engine.process_inbound_message(db, "a1", "777", "oi de novo", mid="m2")
    assert calls["n"] == 2


async def test_primeira_dm_de_quem_ja_tem_foto_e_arroba_respeita_o_ttl(setup):
    db, _account, contact, calls = setup
    contact.profile_synced_at = datetime.now(timezone.utc) - timedelta(hours=1)
    await db.commit()
    assert contact.last_inbound_at is None
    await engine.process_inbound_message(db, "a1", "555", "oi", mid="m1")
    assert calls["n"] == 0


# ── avatar_pending nas respostas da API ─────────────────────


@pytest.fixture
async def api(setup, pg_sessions, monkeypatch):
    db, _account, contact, calls = setup
    monkeypatch.setattr(settings, "api_secret", "s")
    user = await crud.user.create(db, "a@x.com", "A", "senha-do-usuario-a", must_change_password=False)
    account = await crud.account.get(db, "a1")
    account.owner_user_id = user.id
    await db.commit()

    async def override():
        async with pg_sessions() as s:
            yield s

    app.dependency_overrides[get_session] = override
    headers = {"X-Octus-Secret": "s", "X-Octus-User": str(user.id)}
    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://t", headers=headers) as c:
        yield db, contact, calls, c
    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "pic, synced, pending",
    [
        (None, False, True),
        (None, True, False),
        ("https://cdn/velha?sig=0", False, False),
        ("https://cdn/velha?sig=0", True, False),
    ],
)
async def test_avatar_pending_so_sem_foto_e_sem_consulta(api, pic, synced, pending):
    db, contact, _calls, c = api
    contact.profile_pic = pic
    contact.profile_synced_at = datetime.now(timezone.utc) if synced else None
    await db.commit()
    contacts = (await c.get("/contacts?account_id=a1")).json()
    convos = (await c.get("/conversations?account_id=a1")).json()
    assert contacts[0]["avatar_pending"] is pending
    assert convos[0]["contact"]["avatar_pending"] is pending


async def test_rota_do_avatar_de_um_contato_pendente_consulta_a_meta_uma_vez(api, monkeypatch):
    db, contact, calls, c = api
    contact.profile_pic = None
    contact.profile_synced_at = None
    await db.commit()
    calls["result"] = CONSENT

    def cdn(_request):
        return httpx.Response(200, content=b"png", headers={"content-type": "image/png"})

    monkeypatch.setattr(avatar, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(cdn)))
    r = await c.get(f"/contacts/{contact.id}/avatar")
    assert r.status_code == 404 and calls["n"] == 1
    assert (await c.get("/contacts?account_id=a1")).json()[0]["avatar_pending"] is False
    await c.get(f"/contacts/{contact.id}/avatar")
    assert calls["n"] == 1
