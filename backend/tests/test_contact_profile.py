"""Enriquecimento do perfil do contato: reconsulta a cada 24 h (precisa de TEST_DATABASE_URL)."""

from datetime import datetime, timedelta, timezone

import pytest

from app import crud
from app.services import automation_engine as engine
from app.services import instagram_api, token_service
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
