"""CRUD dos pedidos de acesso e `request_stage` (o crud precisa de TEST_DATABASE_URL)."""

from datetime import datetime, timedelta, timezone

import pytest

from app import crud
from app.models.access_request import AccessRequest
from app.models.invite import UserInvite
from app.services.access_requests import request_stage
from tests.conftest import requires_pg

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def req(status="approved") -> AccessRequest:
    return AccessRequest(name="A", email="a@x.com", ig_username="a", status=status)


def inv(**kw) -> UserInvite:
    kw.setdefault("expires_at", NOW + timedelta(days=3))
    return UserInvite(purpose="signup", token_hash="h", **kw)


@pytest.mark.parametrize("status,stage", [("pending", "pending"), ("rejected", "rejected")])
def test_estagio_sem_convite(status, stage):
    assert request_stage(req(status), None, now=NOW) == stage


@pytest.mark.parametrize(
    "invite,accounts,stage",
    [
        (None, [], "invite_expired"),
        (inv(), [], "approved_link"),
        (inv(meta_tester_added_at=NOW), [], "approved_meta"),
        (inv(expires_at=NOW - timedelta(seconds=1)), [], "invite_expired"),
        (inv(revoked_at=NOW), [], "invite_expired"),
        (inv(meta_tester_added_at=NOW, revoked_at=NOW), [], "invite_expired"),
        (inv(used_at=NOW, user_id=1), [], "signed_up"),
        (inv(used_at=NOW, user_id=1), ["conta"], "active"),
        # usado depois de vencer ainda conta como cadastro feito
        (inv(used_at=NOW, expires_at=NOW - timedelta(days=1)), [], "signed_up"),
    ],
)
def test_estagio_do_aprovado(invite, accounts, stage):
    assert request_stage(req(), invite, accounts, now=NOW) == stage


def test_status_desconhecido_falha():
    with pytest.raises(ValueError):
        request_stage(req("x"), None)


async def admin_id(db) -> int:
    return (await crud.user.create(db, "adm@x.com", "Adm", "senha-forte-123", is_admin=True)).id


async def make(db, **kw):
    kw.setdefault("name", "Fulano")
    kw.setdefault("email", "Fulano@X.com")
    kw.setdefault("ig_username", "fulano")
    return await crud.access_request.create(db, **kw)


@requires_pg
async def test_create_normaliza_email_e_comeca_pendente(pg_sessions):
    async with pg_sessions() as db:
        r = await make(db, message="quero testar", ip_hash="h1")
        assert r.email == "fulano@x.com" and r.status == "pending"
        assert r.created_at and r.invite_id is None and r.admin_note is None
        assert (await crud.access_request.get(db, r.id)).id == r.id
        assert await crud.access_request.get(db, 9999) is None


@requires_pg
async def test_find_open_por_email_ou_por_arroba(pg_sessions):
    async with pg_sessions() as db:
        r = await make(db)
        found = crud.access_request.find_open
        assert (await found(db, "FULANO@x.com", "outro")).id == r.id
        assert (await found(db, "outro@x.com", "fulano")).id == r.id
        assert await found(db, "outro@x.com", "outro") is None
        await crud.access_request.reject(db, r.id, await admin_id(db))
        assert await found(db, "fulano@x.com", "fulano") is None  # recusado não conta
        await crud.access_request.reopen(db, r.id)
        assert await found(db, "fulano@x.com", "fulano") is not None


@requires_pg
async def test_contagens_por_ip_e_pendentes(pg_sessions):
    async with pg_sessions() as db:
        for i in range(3):
            await make(db, email=f"p{i}@x.com", ig_username=f"p{i}", ip_hash="ip1")
        await make(db, email="q@x.com", ig_username="q", ip_hash="ip2")
        hour = datetime.now(timezone.utc) - timedelta(hours=1)
        future = datetime.now(timezone.utc) + timedelta(hours=1)
        assert await crud.access_request.count_recent_by_ip(db, "ip1", hour) == 3
        assert await crud.access_request.count_recent_by_ip(db, "ip2", hour) == 1
        assert await crud.access_request.count_recent_by_ip(db, "ip1", future) == 0
        assert await crud.access_request.count_pending(db) == 4
        first = (await crud.access_request.list_for_admin(db))[-1]
        await crud.access_request.reject(db, first.id, await admin_id(db))
        assert await crud.access_request.count_pending(db) == 3


@requires_pg
async def test_lista_filtra_e_ordena_do_mais_novo(pg_sessions):
    async with pg_sessions() as db:
        a = await make(db, email="a@x.com", ig_username="a")
        b = await make(db, email="b@x.com", ig_username="b")
        c = await make(db, email="c@x.com", ig_username="c")
        await crud.access_request.reject(db, a.id, await admin_id(db), "spam")
        listed = await crud.access_request.list_for_admin(db, "all")
        assert [r.id for r in listed] == [c.id, b.id, a.id]
        assert [r.id for r in await crud.access_request.list_for_admin(db)] == [c.id, b.id, a.id]
        assert [r.id for r in await crud.access_request.list_for_admin(db, "pending")] == [c.id, b.id]
        assert [r.id for r in await crud.access_request.list_for_admin(db, "rejected")] == [a.id]
        assert await crud.access_request.list_for_admin(db, "approved") == []


@requires_pg
async def test_aprovar_recusar_reabrir_nota_e_excluir(pg_sessions):
    async with pg_sessions() as db:
        admin = await crud.user.create(db, "adm@x.com", "Adm", "senha-forte-123", is_admin=True)
        r = await make(db)
        invite, _ = await crud.invite.create(db, "signup", ig_username="fulano")
        ok = await crud.access_request.approve(db, r.id, invite.id, admin.id)
        assert ok.status == "approved" and ok.invite_id == invite.id
        assert ok.decided_by_user_id == admin.id and ok.decided_at is not None

        r2 = await make(db, email="b@x.com", ig_username="b")
        rej = await crud.access_request.reject(db, r2.id, admin.id, "sem perfil")
        assert rej.status == "rejected" and rej.admin_note == "sem perfil"
        back = await crud.access_request.reopen(db, r2.id)
        assert back.status == "pending" and back.decided_at is None and back.decided_by_user_id is None
        assert back.admin_note == "sem perfil"  # a nota fica
        # reabrir um aprovado não mexe
        assert (await crud.access_request.reopen(db, r.id)).status == "approved"

        assert (await crud.access_request.set_note(db, r.id, "amigo do João")).admin_note == "amigo do João"
        assert (await crud.access_request.set_note(db, r.id, None)).admin_note is None

        assert await crud.access_request.delete(db, r2.id) is True
        assert await crud.access_request.delete(db, r2.id) is False
        for fn in (crud.access_request.approve,):
            assert await fn(db, 9999, invite.id, admin.id) is None
        assert await crud.access_request.reject(db, 9999, admin.id) is None
        assert await crud.access_request.reopen(db, 9999) is None
        assert await crud.access_request.set_note(db, 9999, "x") is None


@requires_pg
async def test_apagar_convite_ou_admin_nao_apaga_o_pedido(pg_sessions):
    from sqlalchemy import text

    async with pg_sessions() as db:
        admin = await crud.user.create(db, "adm@x.com", "Adm", "senha-forte-123", is_admin=True)
        r = await make(db)
        invite, _ = await crud.invite.create(db, "signup", ig_username="fulano")
        await crud.access_request.approve(db, r.id, invite.id, admin.id)
        await db.execute(text("delete from user_invites"))
        await db.execute(text("delete from users"))
        await db.commit()
        got = await crud.access_request.get(db, r.id)
        assert got is not None and got.invite_id is None and got.decided_by_user_id is None


@requires_pg
async def test_status_invalido_barrado_pelo_banco(pg_sessions):
    from sqlalchemy.exc import IntegrityError

    async with pg_sessions() as db:
        r = await make(db)
        r.status = "talvez"
        with pytest.raises(IntegrityError):
            await db.commit()
