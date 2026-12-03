"""Migração 0010 contra o Postgres descartável (o schema é apagado!)."""

from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text

from tests.conftest import LONG_MID, TEST_DB, requires_pg

pytestmark = requires_pg

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def alembic_db(monkeypatch, fernet_key):
    from alembic import command
    from alembic.config import Config

    from app.core.config import settings

    monkeypatch.setattr(settings, "migrations_database_url", TEST_DB)
    engine = create_engine(TEST_DB)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    yield engine, (lambda rev: command.upgrade(cfg, rev)), (lambda rev: command.downgrade(cfg, rev))
    engine.dispose()


def key_length(engine) -> int:
    cols = {c["name"]: c for c in inspect(engine).get_columns("message_logs")}
    return cols["comment_id"]["type"].length


def message_columns(engine) -> set[str]:
    return {c["name"] for c in inspect(engine).get_columns("messages")}


def message_indexes(engine) -> dict:
    return {i["name"]: i for i in inspect(engine).get_indexes("messages")}


def key_is_unique(engine) -> bool:
    return any(
        i["unique"] and i["column_names"] == ["comment_id"]
        for i in inspect(engine).get_indexes("message_logs")
    )


def test_upgrade_alarga_a_chave_e_cria_o_mid(alembic_db):
    engine, upgrade, _ = alembic_db
    upgrade("0009")
    assert key_length(engine) == 64
    upgrade("0010")

    assert key_length(engine) == 255 and key_is_unique(engine)
    assert "mid" in message_columns(engine)
    index = message_indexes(engine)["uq_messages_account_mid"]
    assert index["unique"] and index["column_names"] == ["account_id", "mid"]
    assert "mid IS NOT NULL" in index["dialect_options"]["postgresql_where"]
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO message_logs (comment_id, status) VALUES (:k, 'sent')"),
            {"k": LONG_MID},
        )


def test_downgrade_encurta_chaves_longas_sem_colidir(alembic_db):
    engine, upgrade, downgrade = alembic_db
    upgrade("0010")
    # Mesmo prefixo longo, como nos `mid` de verdade.
    keys = [LONG_MID + "1", LONG_MID + "2", "comentario-curto"]
    with engine.begin() as conn:
        for key in keys:
            conn.execute(
                text("INSERT INTO message_logs (comment_id, status) VALUES (:k, 'sent')"),
                {"k": key},
            )

    downgrade("0009")
    assert key_length(engine) == 64 and key_is_unique(engine)
    assert "mid" not in message_columns(engine)
    assert "uq_messages_account_mid" not in message_indexes(engine)
    with engine.connect() as conn:
        saved = conn.execute(text("SELECT comment_id FROM message_logs ORDER BY id")).scalars().all()
    assert len(set(saved)) == 3 and max(map(len, saved)) == 64
    assert saved[2] == "comentario-curto"

    upgrade("head")
    assert key_length(engine) == 255 and "mid" in message_columns(engine)
