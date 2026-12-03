"""Regressão: uma DM disparava a mesma resposta três vezes.

A chave de idempotência (o `mid`, com mais de 100 caracteres) não cabia em
`message_logs`; o log era gravado depois do envio, o commit estourava e o worker
reenviava a cada tentativa. Aqui o evento passa pelo worker de verdade
(Postgres + Meta falsa), com chaves do tamanho das reais.
"""

import pytest
from sqlalchemy import select, text

from app import crud
from app.models.automation import TriggerType
from app.models.flow_run import FlowRun
from app.models.message import Message
from app.models.message_log import MessageLog
from app.models.webhook_event import DONE, PENDING, WebhookEvent
from app.services import automation_engine as engine
from app.services import token_service
from app.services.webhook_events import extract_events
from app.workers.webhook_worker import WebhookWorker
from tests.conftest import LONG_MID, requires_pg
from tests.test_engine_graph import add_auto, add_contact, db, graph, meta, msg  # noqa: F401

pytestmark = requires_pg

START_MID = LONG_MID + "-inicio"


def dm_body(text_: str, mid: str = LONG_MID) -> dict:
    return {"object": "instagram", "entry": [{"id": "igid", "messaging": [
        {"sender": {"id": "u1"}, "message": {"mid": mid, "text": text_}}]}]}


def comment_body(comment_id: str = LONG_MID) -> dict:
    return {"object": "instagram", "entry": [{"id": "igid", "changes": [
        {"field": "comments", "value": {
            "id": comment_id, "text": "quero", "media": {"id": "p1"},
            "from": {"id": "u1", "username": "fulano"}}}]}]}


async def deliver(pg_sessions, body: dict) -> int:
    async with pg_sessions() as s:
        return await crud.webhook_event.enqueue(s, extract_events(body))


async def work(pg_sessions) -> int:
    """Um ciclo do worker, pulando o backoff."""
    async with pg_sessions() as s:
        await s.execute(text("UPDATE webhook_events SET available_at = now()"))
        await s.commit()
    return await WebhookWorker(session_factory=pg_sessions).run_once()


async def rows(pg_sessions, model):
    async with pg_sessions() as s:
        return list((await s.execute(select(model).order_by(model.id))).scalars())


async def last_event(pg_sessions) -> WebhookEvent:
    return (await rows(pg_sessions, WebhookEvent))[-1]


async def conversation(pg_sessions) -> list[tuple[str, str]]:
    return [(m.direction, m.text) for m in await rows(pg_sessions, Message)]


async def log_for(pg_sessions, key: str) -> MessageLog:
    [log] = [x for x in await rows(pg_sessions, MessageLog) if x.comment_id == key]
    return log


def sends(meta) -> list[tuple]:
    return [c for c in meta.calls if c[0] in ("send", "private")]


def fail_once(monkeypatch, module, name, exc, when=lambda *a, **kw: True):
    """A primeira chamada que satisfaz `when` levanta `exc`; as demais passam."""
    original = getattr(module, name)
    failed = []

    async def flaky(*args, **kwargs):
        if not failed and when(*args, **kwargs):
            failed.append(1)
            raise exc
        return await original(*args, **kwargs)

    monkeypatch.setattr(module, name, flaky)
    return failed


def is_outgoing(db_, account_id, contact_id, direction, *a, **kw):
    return direction == "out"


# ── Os três caminhos que enviam ─────────────────────────────


async def setup_dm(db, pg_sessions):
    await add_auto(db, graph(msg("m1", "Boa pergunta!")), trigger=TriggerType.DM_ANY)
    return dm_body("Tem risco de pegar minha senha?")


async def setup_comment(db, pg_sessions):
    await add_auto(db, graph(msg("m1", "Boa pergunta!")))
    return comment_body()


async def setup_reply(db, pg_sessions):
    """Execução esperando resposta; a resposta também casa outra automação."""
    question = {"id": "p", "type": "question", "text": "O que você quer?", "save_as": "pedido"}
    answered = {"source": "p", "target": "m2", "branch": "answered"}
    await add_auto(
        db, {**graph(question, msg("m2", "Anotado"), edges=[answered]), "version": 3},
        trigger=TriggerType.DM_KEYWORD, keyword="cadastro",
    )
    await add_auto(
        db, graph(msg("m1", "Gatilho errado")),
        trigger=TriggerType.DM_KEYWORD, keyword="quero",
    )
    await deliver(pg_sessions, dm_body("cadastro", mid=START_MID))
    await work(pg_sessions)
    return dm_body("quero o link")


# caminho → (montagem, textos enviados ao fim)
PATHS = {
    "dm": (setup_dm, ["Boa pergunta!"]),
    "comentario": (setup_comment, ["Boa pergunta!"]),
    "resposta": (setup_reply, ["O que você quer?", "Anotado"]),
}


@pytest.mark.parametrize("path", PATHS)
async def test_chave_longa_dispara_uma_vez_e_fica_inteira(db, meta, pg_sessions, path):
    setup, expected = PATHS[path]
    body = await setup(db, pg_sessions)
    await deliver(pg_sessions, body)
    await work(pg_sessions)

    assert [c[2] for c in sends(meta)] == expected
    assert (await last_event(pg_sessions)).status == DONE
    log = await log_for(pg_sessions, LONG_MID)
    assert log.status == "sent" and log.error is None and log.recipient_id == "u1"


@pytest.mark.parametrize("path", PATHS)
async def test_erro_depois_do_envio_nao_reenvia_na_nova_tentativa(
    db, meta, pg_sessions, monkeypatch, path
):
    setup, expected = PATHS[path]
    body = await setup(db, pg_sessions)
    await deliver(pg_sessions, body)
    failed = fail_once(
        monkeypatch, crud.message_log, "finish", RuntimeError("falha depois do envio")
    )

    await work(pg_sessions)
    event = await last_event(pg_sessions)
    assert failed and event.status == PENDING and event.attempts == 1
    assert "falha depois do envio" in event.last_error

    assert await work(pg_sessions) == 1
    event = await last_event(pg_sessions)
    assert event.status == DONE and event.attempts == 2
    # Nada saiu de novo nem caiu no gatilho de palavra-chave com o mesmo texto.
    assert [c[2] for c in sends(meta)] == expected
    directions = [d for d, _ in await conversation(pg_sessions)]
    assert directions.count("out") == len(expected)
    inbound = {"dm": 1, "comentario": 0, "resposta": 2}[path]
    assert directions.count("in") == inbound
    assert (await log_for(pg_sessions, LONG_MID)).status == "processing"
    assert len(await rows(pg_sessions, FlowRun)) == 1


@pytest.mark.parametrize("path", PATHS)
async def test_erro_no_meio_do_envio_marca_failed_e_nao_reenvia(
    db, meta, pg_sessions, monkeypatch, path
):
    setup, expected = PATHS[path]
    body = await setup(db, pg_sessions)
    await deliver(pg_sessions, body)
    # A Meta já recebeu; quebra ao gravar a mensagem enviada.
    fail_once(
        monkeypatch, crud.message, "create",
        RuntimeError("banco caiu access_token=IGAAsegredo123"), when=is_outgoing,
    )

    await work(pg_sessions)
    assert (await last_event(pg_sessions)).status == PENDING
    log = await log_for(pg_sessions, LONG_MID)
    assert log.status == "failed" and "banco caiu" in log.error
    assert "IGAAsegredo123" not in log.error

    await work(pg_sessions)
    assert (await last_event(pg_sessions)).status == DONE
    assert [c[2] for c in sends(meta)] == expected


async def test_falha_ao_marcar_failed_nao_esconde_o_erro_original(
    db, meta, pg_sessions, monkeypatch
):
    await deliver(pg_sessions, await setup_dm(db, pg_sessions))
    fail_once(monkeypatch, crud.message, "create", RuntimeError("erro original"), when=is_outgoing)
    fail_once(monkeypatch, crud.message_log, "finish", ValueError("erro secundario"))

    await work(pg_sessions)
    event = await last_event(pg_sessions)
    assert "erro original" in event.last_error and "secundario" not in event.last_error
    await work(pg_sessions)
    assert len(sends(meta)) == 1


async def test_erro_antes_da_reserva_ainda_e_tentado_de_novo(db, meta, pg_sessions, monkeypatch):
    await deliver(pg_sessions, await setup_dm(db, pg_sessions))
    fail_once(monkeypatch, token_service, "get_valid_token", RuntimeError("banco instável"))

    await work(pg_sessions)
    assert (await last_event(pg_sessions)).status == PENDING
    assert sends(meta) == [] and await rows(pg_sessions, MessageLog) == []

    await work(pg_sessions)
    assert (await last_event(pg_sessions)).status == DONE
    assert len(sends(meta)) == 1
    # A recebida da 1ª tentativa não se repete.
    assert [d for d, _ in await conversation(pg_sessions)] == ["in", "out"]


async def test_chave_ja_reservada_nao_envia(db, meta, pg_sessions):
    """Reserva feita por outro processo depois da checagem inicial."""
    await setup_dm(db, pg_sessions)
    async with pg_sessions() as s:
        assert await crud.message_log.claim(s, LONG_MID, None, "u1") is True
        assert await crud.message_log.claim(s, LONG_MID, None, "u1") is False

    async def not_seen(db_, key):
        return False

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(crud.message_log, "exists_for_comment", not_seen)
        await engine.process_inbound_message(db, "igid", "u1", "oi", mid=LONG_MID)
    assert sends(meta) == []
    assert (await log_for(pg_sessions, LONG_MID)).status == "processing"


async def test_dm_com_execucao_ja_ativa_fica_skipped(db, meta, pg_sessions):
    contact = await add_contact(db)
    auto = await add_auto(db, graph(msg("m1", "Oi")), trigger=TriggerType.DM_ANY)
    await crud.flow_run.create(
        db, automation_id=auto.id, account_id="acc", contact_id=contact.id,
        graph=auto.graph, context={}, current_node_id="m1",
    )
    await engine.process_inbound_message(db, "igid", "u1", "oi", mid=LONG_MID)
    assert sends(meta) == []
    assert (await log_for(pg_sessions, LONG_MID)).status == "skipped"


# ── Fila e histórico ────────────────────────────────────────


async def test_webhook_repetido_com_mid_longo_e_deduplicado(db, pg_sessions):
    assert await deliver(pg_sessions, dm_body("oi")) == 1
    assert await deliver(pg_sessions, dm_body("oi")) == 0
    [event] = await rows(pg_sessions, WebhookEvent)
    assert event.dedupe_key == f"mid:{LONG_MID}"


async def test_mesma_dm_recebida_grava_uma_linha(db, pg_sessions):
    contact = await add_contact(db)
    first = await crud.message.create(db, "acc", contact.id, "in", "oi", "dm", mid=LONG_MID)
    again = await crud.message.create(db, "acc", contact.id, "in", "oi", "dm", mid=LONG_MID)
    assert again.id == first.id and first.mid == LONG_MID
    assert len(await rows(pg_sessions, Message)) == 1
    # Outra conta pode ter o mesmo mid, e sem mid nada é deduplicado.
    await crud.message.create(db, "outra", contact.id, "in", "oi", "dm", mid=LONG_MID)
    await crud.message.create(db, "acc", contact.id, "out", "oi", "dm")
    await crud.message.create(db, "acc", contact.id, "out", "oi", "dm")
    assert len(await rows(pg_sessions, Message)) == 4


async def test_dm_sem_automacao_nao_repete_no_historico(db, meta, pg_sessions):
    for _ in range(2):
        await engine.process_inbound_message(db, "igid", "u1", "oi", mid=LONG_MID)
    assert await conversation(pg_sessions) == [("in", "oi")]
    assert await rows(pg_sessions, MessageLog) == []
