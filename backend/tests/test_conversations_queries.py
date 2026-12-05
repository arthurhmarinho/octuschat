"""`GET /conversations` sem uma consulta por contato (precisa de TEST_DATABASE_URL)."""

import re
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.encoders import jsonable_encoder
from httpx import ASGITransport

from app import crud
from app.core import timing
from app.core.config import settings
from app.core.database import get_session
from app.main import app
from app.models.message import Message
from tests.conftest import requires_pg

pytestmark = requires_pg

SECRET = "segredo-de-teste"
BASE = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)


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
        await crud.account.upsert(db, "a1", "enc", username="a", owner_user_id=user.id)
        await crud.account.upsert(db, "a2", "enc", username="outra", owner_user_id=user.id)
    headers = {"X-Octus-Secret": SECRET, "X-Octus-User": str(user.id)}
    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://t", headers=headers) as c:
        yield {"c": c, "s": pg_sessions}
    app.dependency_overrides.clear()


async def _contact(db, account_id: str, ig: str, minutes: list[int]) -> None:
    """Contato com uma mensagem em cada minuto, gravadas na ordem recebida."""
    contact = await crud.contact.upsert(db, account_id, ig, username=f"u{ig}", inbound=bool(minutes))
    for i, m in enumerate(minutes):
        db.add(
            Message(
                account_id=account_id,
                contact_id=contact.id,
                direction="in" if i % 2 == 0 else "out",
                text=f"{ig}-{m}",
                payload={"buttons": [{"title": "Ver", "url": "https://x.exemplo"}]} if i == 1 else None,
                source="dm",
                created_at=BASE + timedelta(minutes=m),
            )
        )
    await db.commit()


async def _old_implementation(db, account_id: str) -> list[dict]:
    """Cópia da rota anterior (uma consulta por contato): a referência da resposta."""
    contacts = await crud.contact.list_by_account(db, account_id)
    out = []
    for c in contacts:
        messages = await crud.message.list_by_contact(db, c.id)
        out.append(
            {
                "contact": {
                    "id": c.id,
                    "ig_user_id": c.ig_user_id,
                    "username": c.username,
                    "has_avatar": bool(c.profile_pic),
                    "avatar_pending": c.avatar_pending,
                    "profile_synced_at": c.profile_synced_at,
                    "last_message_at": c.last_message_at,
                    "last_inbound_at": c.last_inbound_at,
                },
                "messages": [
                    {
                        "id": m.id,
                        "direction": m.direction,
                        "text": m.text,
                        "payload": m.payload,
                        "source": m.source,
                        "created_at": m.created_at,
                    }
                    for m in messages
                ],
            }
        )
    return out


async def test_resposta_igual_a_da_implementacao_antiga(world):
    async with world["s"]() as db:
        await _contact(db, "a1", "100", [30, 5, 20, 1])
        await _contact(db, "a1", "200", [])
        await _contact(db, "a1", "300", [15, 2, 40])
        await _contact(db, "a2", "900", [3])  # outra conta: fica de fora
    r = await world["c"].get("/conversations?account_id=a1")
    assert r.status_code == 200
    async with world["s"]() as db:
        expected = jsonable_encoder(await _old_implementation(db, "a1"))
    assert r.json() == expected
    by_user = {c["contact"]["ig_user_id"]: [m["text"] for m in c["messages"]] for c in r.json()}
    assert by_user == {
        "100": ["100-1", "100-5", "100-20", "100-30"],
        "200": [],
        "300": ["300-2", "300-15", "300-40"],
    }
    assert [c["contact"]["ig_user_id"] for c in r.json()] == ["300", "200", "100"]


async def test_numero_de_consultas_nao_cresce_com_os_contatos(world):
    def count(response) -> int:
        return int(re.search(r'desc="(\d+) consultas"', response.headers["server-timing"])[1])

    async with world["s"]() as db:
        await _contact(db, "a1", "100", [1, 2])
    one = await world["c"].get("/conversations?account_id=a1")
    async with world["s"]() as db:
        for i in range(24):
            await _contact(db, "a1", str(1000 + i), [1, 2])
    many = await world["c"].get("/conversations?account_id=a1")
    assert len(one.json()) == 1 and len(many.json()) == 25
    # usuário, conta, contatos e mensagens
    assert count(one) == count(many) == 4
