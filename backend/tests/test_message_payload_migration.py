"""Migração 0011 contra o Postgres descartável (o schema é apagado!)."""

from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text

from tests.conftest import TEST_DB, requires_pg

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


def columns(engine):
    return {c["name"] for c in inspect(engine).get_columns("messages")}


def test_upgrade_cria_payload_e_zera_a_consulta_de_quem_mandou_dm_e_nao_tem_foto(alembic_db):
    engine, upgrade, downgrade = alembic_db
    upgrade("0010")
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO instagram_accounts (ig_user_id, access_token_enc) VALUES ('acc', 'x')"
        ))
        conn.execute(text(
            "INSERT INTO contacts (id, account_id, ig_user_id, profile_pic, last_inbound_at, profile_synced_at) VALUES "
            "(1, 'acc', 'comentou-e-mandou-dm', NULL, now(), now()),"
            "(2, 'acc', 'so-comentou', NULL, NULL, now()),"
            "(3, 'acc', 'com-foto', 'https://cdn/x', now(), now())"
        ))
        conn.execute(text(
            "INSERT INTO messages (account_id, contact_id, direction, text, source) "
            "VALUES ('acc', 1, 'out', 'antiga', 'dm')"
        ))

    upgrade("0011")
    assert "payload" in columns(engine)
    with engine.begin() as conn:
        synced = dict(conn.execute(text(
            "SELECT id, profile_synced_at IS NULL FROM contacts"
        )).all())
        assert conn.execute(text("SELECT payload FROM messages")).scalar() is None
    assert synced == {1: True, 2: False, 3: False}

    downgrade("0010")
    assert "payload" not in columns(engine)
    upgrade("head")
    assert "payload" in columns(engine)
