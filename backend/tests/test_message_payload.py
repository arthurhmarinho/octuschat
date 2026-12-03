"""`messages.payload`: a estrutura de cada mensagem (precisa de TEST_DATABASE_URL)."""

import httpx
from httpx import ASGITransport
from sqlalchemy import select, text

from app import crud
from app.core.config import settings
from app.core.database import get_session
from app.main import app
from app.models.automation import TriggerType
from app.models.message import Message
from app.services import automation_engine as engine
from app.services import instagram_api
from tests.conftest import requires_pg
from tests.test_flow_engine_v3 import (  # noqa: F401  (fixtures)
    add_auto, comment, db, dm, g3, meta, msg, qr,
)

pytestmark = requires_pg

BUTTONS = [{"id": "b1", "type": "web_url", "label": "Pedir acesso", "url": "https://exemplo.com/a"}]
STORED = [{"label": "Pedir acesso", "url": "https://exemplo.com/a"}]


async def saved(db, direction="out"):
    rows = await db.execute(
        select(Message.text, Message.payload).where(Message.direction == direction).order_by(Message.id)
    )
    return [tuple(r) for r in rows]


def reject_templates(monkeypatch, meta):
    async def private(ig_user_id, comment_id, text, access_token, buttons=None):
        if buttons:
            raise instagram_api.InstagramAPIError("HTTP 400: template recusado", 400, 100)
        meta.calls.append(("private", comment_id, text))

    monkeypatch.setattr(instagram_api, "reply_privately_to_comment", private)


async def test_botoes_com_template_aceito(db, meta):
    await add_auto(db, g3([msg("m", "Segue", buttons=BUTTONS)], []))
    await comment(db)
    assert await saved(db) == [(
        "Segue\n\n[Pedir acesso] → https://exemplo.com/a",
        {"kind": "buttons", "text": "Segue", "buttons": STORED},
    )]


async def test_botoes_pela_send_api(db, meta):
    await add_auto(db, g3([msg("m", "Segue", buttons=BUTTONS)], []), trigger=TriggerType.DM_ANY)
    await dm(db, "oi", "m1")
    [(_, payload)] = await saved(db)
    assert payload == {"kind": "buttons", "text": "Segue", "buttons": STORED}


async def test_template_recusado_grava_o_fallback_com_o_texto_que_saiu(db, meta, monkeypatch):
    reject_templates(monkeypatch, meta)
    await add_auto(db, g3([msg("m", "Segue", buttons=BUTTONS)], []))
    await comment(db)
    sent = "Segue\n\n👉 Pedir acesso: https://exemplo.com/a"
    assert meta.sent() == [("private", "c1", sent)]
    assert await saved(db) == [(
        sent, {"kind": "text", "text": sent, "fallback": "buttons_as_text", "buttons": STORED},
    )]


async def test_texto_puro(db, meta):
    await add_auto(db, g3([msg("m", "Oi")], []))
    await comment(db)
    assert await saved(db) == [("Oi", {"kind": "text", "text": "Oi"})]


async def test_respostas_rapidas_aceitas(db, meta):
    await add_auto(db, g3([qr()], []))
    await comment(db)
    assert await saved(db) == [(
        "Quer o link?\n\n[Quero] [Agora não]",
        {"kind": "quick_replies", "text": "Quer o link?",
         "replies": [{"title": "Quero"}, {"title": "Agora não"}]},
    )]


async def test_respostas_rapidas_recusadas_na_private_reply(db, meta):
    meta.fail_quick_in_private = True
    await add_auto(db, g3([qr()], []))
    await comment(db)
    assert await saved(db) == [(
        "Quer o link?",
        {"kind": "text", "text": "Quer o link?", "fallback": "quick_replies_dropped",
         "replies": [{"title": "Quero"}, {"title": "Agora não"}]},
    )]


async def test_imagem(db, meta):
    url = "https://exemplo.com/foto.jpg"
    await add_auto(db, g3([{"id": "i", "type": "image", "url": url}], []), trigger=TriggerType.DM_ANY)
    await dm(db, "oi", "m1")
    assert await saved(db) == [(f"[imagem] {url}", {"kind": "image", "url": url})]
    assert await saved(db, "in") == [("oi", None)]
    # sem payload é NULL no banco, não o JSON `null`
    nulls = await db.execute(text("SELECT count(*) FROM messages WHERE payload IS NULL"))
    assert nulls.scalar() == 1


async def test_mencao_em_story(db, meta):
    await engine.process_inbound_message(
        db, "igid", "u1", "", mid="s1", attachments=[{"type": "story_mention"}]
    )
    assert await saved(db, "in") == [("Mencionou você em um story", {"kind": "story_mention"})]


async def test_api_de_conversas_devolve_payload_e_janela(db, meta, pg_sessions, monkeypatch):
    monkeypatch.setattr(settings, "api_secret", "s")
    user = await crud.user.create(db, "a@x.com", "A", "senha-do-usuario-a", must_change_password=False)
    account = await crud.account.get(db, "acc")
    account.owner_user_id = user.id
    await db.commit()
    await add_auto(db, g3([msg("m", "Segue", buttons=BUTTONS)], []), trigger=TriggerType.DM_ANY)
    await dm(db, "oi", "m1")

    async def override():
        async with pg_sessions() as s:
            yield s

    app.dependency_overrides[get_session] = override
    try:
        headers = {"X-Octus-Secret": "s", "X-Octus-User": str(user.id)}
        async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
            [convo] = (await c.get("/conversations?account_id=acc", headers=headers)).json()
    finally:
        app.dependency_overrides.clear()
    assert convo["contact"]["last_inbound_at"] and "avatar_pending" in convo["contact"]
    assert [m["payload"] for m in convo["messages"]] == [
        None, {"kind": "buttons", "text": "Segue", "buttons": STORED},
    ]
