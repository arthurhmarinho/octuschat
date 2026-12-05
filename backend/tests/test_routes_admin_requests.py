"""Administração dos pedidos de acesso e /admin/summary (precisa de TEST_DATABASE_URL)."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app import crud
from app.models.access_request import AccessRequest
from app.models.account import InstagramAccount
from app.models.invite import UserInvite
from tests.conftest import requires_pg
from tests.test_routes_cadastro import hdr, info, register, world  # noqa: F401  (world é fixture)

pytestmark = requires_pg


async def ask(world, n=1, ig=None, email=None, name="Maria") -> int:
    async with world["sessions"]() as db:
        r = await crud.access_request.create(
            db, name=name, email=email or f"p{n}@x.com", ig_username=ig or f"pessoa{n}"
        )
    return r.id


async def call(world, method, path, user="admin", **kw):
    uid = world[user].id
    return await world["c"].request(method, f"/admin{path}", headers=hdr(uid), **kw)


async def approve(world, rid):
    r = await call(world, "post", f"/access-requests/{rid}/approve")
    assert r.status_code == 200, r.text
    return r.json()


async def listing(world, status="all"):
    r = await call(world, "get", f"/access-requests?status={status}")
    assert r.status_code == 200, r.text
    return r.json()


async def summary(world) -> dict:
    r = await call(world, "get", "/summary")
    assert r.status_code == 200, r.text
    return r.json()


# ── permissão ─────────────────────────────────────────────


@pytest.mark.parametrize("method,path", [
    ("get", "/access-requests"),
    ("get", "/summary"),
    ("post", "/access-requests/1/approve"),
    ("post", "/access-requests/1/renew-link"),
    ("post", "/access-requests/1/meta-added"),
    ("post", "/access-requests/1/reject"),
    ("post", "/access-requests/1/reopen"),
    ("patch", "/access-requests/1"),
    ("delete", "/access-requests/1"),
])
async def test_so_admin(world, method, path):
    rid = await ask(world)
    path = path.replace("/1", f"/{rid}")
    kw = {"json": {"admin_note": "x"}} if method == "patch" else {}
    r = await call(world, method, path, user="other", **kw)
    assert r.status_code == 403
    r = await world["c"].request(method, f"/admin{path}", headers=hdr(), **kw)  # sem usuário
    assert r.status_code == 401
    assert (await listing(world))[0]["status"] == "pending"  # nada mudou


async def test_inexistente_da_404(world):
    for method, path in [("post", "/approve"), ("post", "/renew-link"), ("post", "/meta-added"),
                         ("post", "/reject"), ("post", "/reopen"), ("delete", "")]:
        assert (await call(world, method, f"/access-requests/999{path}")).status_code == 404
    assert (await call(world, "patch", "/access-requests/999", json={"admin_note": "x"})).status_code == 404


# ── lista ─────────────────────────────────────────────────


async def test_lista_filtra_e_calcula_estagio(world):
    a, b, c = await ask(world, 1), await ask(world, 2), await ask(world, 3)
    await approve(world, b)
    await call(world, "post", f"/access-requests/{c}/reject", json={"note": "spam"})
    allr = await listing(world)
    assert [r["id"] for r in allr] == [c, b, a]  # mais novo primeiro
    assert {r["id"]: r["stage"] for r in allr} == {a: "pending", b: "approved_link", c: "rejected"}
    assert [r["id"] for r in await listing(world, "pending")] == [a]
    assert [r["id"] for r in await listing(world, "approved")] == [b]
    assert [r["id"] for r in await listing(world, "rejected")] == [c]
    assert allr[0]["admin_note"] == "spam"
    assert (await call(world, "get", "/access-requests?status=xyz")).status_code == 422
    for row in allr:  # nunca expõe hash de IP nem token
        assert "ip_hash" not in row and "token" not in row


# ── aprovar ───────────────────────────────────────────────


async def test_aprovar_cria_convite_com_os_dados_do_pedido(world):
    rid = await ask(world, ig="maria.ig", email="Maria@X.com", name="Maria Silva")
    out = await approve(world, rid)
    assert out["request"]["status"] == "approved" and out["request"]["stage"] == "approved_link"
    assert out["request"]["meta_tester_added"] is False and out["request"]["invite_expires_at"]
    assert "token_hash" not in str(out)
    assert await info(world, out["token"]) == {
        "valid": True, "purpose": "signup", "name": "Maria Silva",
        "email": "maria@x.com", "ig_username": "maria.ig",
    }
    async with world["sessions"]() as db:
        row = await crud.access_request.get(db, rid)
        invite = await crud.invite.get(db, row.invite_id)
        assert row.decided_by_user_id == world["admin"].id and row.decided_at
        assert invite.created_by_user_id == world["admin"].id
    # o token não aparece de novo na listagem
    assert out["token"] not in str(await listing(world))


async def test_aprovar_duas_vezes_da_409(world):
    rid = await ask(world)
    first = await approve(world, rid)
    r = await call(world, "post", f"/access-requests/{rid}/approve")
    assert r.status_code == 409 and r.json()["detail"] == "Já aprovado. Use “Gerar novo link”"
    assert (await info(world, first["token"]))["valid"] is True  # o link segue valendo
    async with world["sessions"]() as db:
        assert (await db.execute(select(func.count()).select_from(UserInvite))).scalar_one() == 1


async def test_aprovar_recusado_da_409(world):
    rid = await ask(world)
    await call(world, "post", f"/access-requests/{rid}/reject")
    assert (await call(world, "post", f"/access-requests/{rid}/approve")).status_code == 409


async def test_aprovar_com_email_de_usuario_existente_da_409(world):
    rid = await ask(world, email="comum@x.com")
    r = await call(world, "post", f"/access-requests/{rid}/approve")
    assert r.status_code == 409 and "e-mail" in r.json()["detail"]
    assert (await listing(world))[0]["status"] == "pending"


async def test_aprovar_com_convite_pendente_do_mesmo_arroba_da_409(world):
    async with world["sessions"]() as db:
        await crud.invite.create(db, "signup", name="Outro", ig_username="pessoa1")
    rid = await ask(world, 1)
    r = await call(world, "post", f"/access-requests/{rid}/approve")
    assert r.status_code == 409 and "@pessoa1" in r.json()["detail"]
    assert (await listing(world))[0]["status"] == "pending"


# ── meta-added ────────────────────────────────────────────


async def test_meta_added_antes_de_aprovar_da_409(world):
    rid = await ask(world)
    assert (await call(world, "post", f"/access-requests/{rid}/meta-added")).status_code == 409


async def test_meta_added_muda_o_estagio(world):
    rid = await ask(world)
    await approve(world, rid)
    r = await call(world, "post", f"/access-requests/{rid}/meta-added")
    assert r.status_code == 200
    assert r.json()["stage"] == "approved_meta" and r.json()["meta_tester_added"] is True
    again = await call(world, "post", f"/access-requests/{rid}/meta-added")  # idempotente
    assert again.status_code == 200 and again.json()["stage"] == "approved_meta"


async def test_meta_added_com_convite_cancelado_da_409(world):
    rid = await ask(world)
    await approve(world, rid)
    async with world["sessions"]() as db:
        await crud.invite.revoke(db, (await crud.access_request.get(db, rid)).invite_id)
    assert (await listing(world))[0]["stage"] == "invite_expired"
    assert (await call(world, "post", f"/access-requests/{rid}/meta-added")).status_code == 409


# ── renew-link ────────────────────────────────────────────


async def test_renew_link_invalida_o_token_anterior(world):
    rid = await ask(world)
    first = await approve(world, rid)
    await call(world, "post", f"/access-requests/{rid}/meta-added")
    r = await call(world, "post", f"/access-requests/{rid}/renew-link")
    assert r.status_code == 200, r.text
    new = r.json()
    assert new["token"] != first["token"]
    assert (await info(world, first["token"]))["valid"] is False
    assert (await info(world, new["token"]))["valid"] is True
    # a marca da Meta passa para o convite novo
    assert new["request"]["meta_tester_added"] is True and new["request"]["stage"] == "approved_meta"
    assert new["request"]["invite_id"] != first["request"]["invite_id"]


async def test_renew_link_de_convite_vencido(world):
    rid = await ask(world)
    await approve(world, rid)
    async with world["sessions"]() as db:
        invite = await crud.invite.get(db, (await crud.access_request.get(db, rid)).invite_id)
        invite.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        await db.commit()
    assert (await listing(world))[0]["stage"] == "invite_expired"
    new = (await call(world, "post", f"/access-requests/{rid}/renew-link")).json()
    assert new["request"]["stage"] == "approved_link"
    assert (await register(world, new["token"], email="p1@x.com")).status_code == 200


async def test_renew_link_antes_de_aprovar_ou_depois_do_cadastro_da_409(world):
    rid = await ask(world)
    assert (await call(world, "post", f"/access-requests/{rid}/renew-link")).status_code == 409
    out = await approve(world, rid)
    assert (await register(world, out["token"], email="p1@x.com")).status_code == 200
    r = await call(world, "post", f"/access-requests/{rid}/renew-link")
    assert r.status_code == 409 and r.json()["detail"] == "A pessoa já criou a conta"


# ── estágios até o fim ────────────────────────────────────


async def test_do_cadastro_ate_o_instagram_conectado(world):
    rid = await ask(world, ig="Maria.IG", email="p1@x.com")
    out = await approve(world, rid)
    await call(world, "post", f"/access-requests/{rid}/meta-added")
    assert (await register(world, out["token"], email="p1@x.com")).status_code == 200
    row = (await listing(world))[0]
    assert row["stage"] == "signed_up" and row["has_account"] is True
    assert row["instagram_connected"] is None and row["user_id"]
    async with world["sessions"]() as db:
        db.add(InstagramAccount(ig_user_id="1", username="maria.ig", access_token_enc="x",
                                owner_user_id=row["user_id"]))
        await db.commit()
    row = (await listing(world))[0]
    assert row["stage"] == "active" and row["instagram_connected"] == "maria.ig"


# ── recusar, reabrir, nota, excluir ───────────────────────


async def test_recusar_reabrir_e_nota(world):
    rid = await ask(world)
    r = await call(world, "post", f"/access-requests/{rid}/reject", json={"note": "  não conheço  "})
    assert r.status_code == 200 and r.json()["stage"] == "rejected" and r.json()["admin_note"] == "não conheço"
    r = await call(world, "post", f"/access-requests/{rid}/reopen")
    assert r.json()["stage"] == "pending" and r.json()["admin_note"] == "não conheço"
    assert (await call(world, "post", f"/access-requests/{rid}/reopen")).status_code == 409
    # recusar sem corpo
    assert (await call(world, "post", f"/access-requests/{rid}/reject")).json()["stage"] == "rejected"
    r = await call(world, "patch", f"/access-requests/{rid}", json={"admin_note": "amiga"})
    assert r.json()["admin_note"] == "amiga"
    r = await call(world, "patch", f"/access-requests/{rid}", json={"admin_note": "  "})
    assert r.json()["admin_note"] is None
    r = await call(world, "patch", f"/access-requests/{rid}", json={"admin_note": "n" * 501})
    assert r.status_code == 422


async def test_recusar_aprovado_da_409(world):
    rid = await ask(world)
    await approve(world, rid)
    assert (await call(world, "post", f"/access-requests/{rid}/reject")).status_code == 409


async def test_excluir_remove_o_pedido_e_cancela_o_link_aberto(world):
    rid = await ask(world)
    out = await approve(world, rid)
    assert (await call(world, "delete", f"/access-requests/{rid}")).status_code == 204
    assert await listing(world) == []
    assert (await info(world, out["token"]))["valid"] is False
    assert (await call(world, "delete", f"/access-requests/{rid}")).status_code == 404


async def test_excluir_nao_apaga_o_usuario_que_ja_se_cadastrou(world):
    rid = await ask(world, email="p1@x.com")
    out = await approve(world, rid)
    assert (await register(world, out["token"], email="p1@x.com")).status_code == 200
    assert (await call(world, "delete", f"/access-requests/{rid}")).status_code == 204
    async with world["sessions"]() as db:
        assert await crud.user.get_by_email(db, "p1@x.com") is not None


# ── resumo ────────────────────────────────────────────────


async def test_resumo_de_um_cenario(world):
    # 2 pendentes, 1 aprovado esperando a Meta, 1 esperando cadastro, 1 recusado
    await ask(world, 1)
    await ask(world, 2)
    link = await ask(world, 3)
    await approve(world, link)
    wait = await ask(world, 4)
    await approve(world, wait)
    await call(world, "post", f"/access-requests/{wait}/meta-added")
    rej = await ask(world, 5)
    await call(world, "post", f"/access-requests/{rej}/reject")
    # uma conta com token vencido para o usuário comum
    async with world["sessions"]() as db:
        db.add(InstagramAccount(ig_user_id="9", username="comum", access_token_enc="x",
                                owner_user_id=world["other"].id,
                                token_invalid_at=datetime.now(timezone.utc)))
        await db.commit()
    s = await summary(world)
    assert s["pending_requests"] == 2
    assert s["approved_waiting_meta"] == 1 and s["waiting_signup"] == 1
    assert s["users_total"] == 2 and s["users_without_instagram"] == 1  # o admin
    assert s["accounts_needing_reconnect"] == 1
    assert s["requests_closed"] is False and isinstance(s["config_problems"], list)
    assert s["meta_roles_url"] is None  # sem META_ROLES_URL


async def test_resumo_zerado_e_meta_roles_url_invalida(world, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "meta_roles_url", "segredo-colado-errado")
    s = await summary(world)
    assert s["pending_requests"] == s["approved_waiting_meta"] == s["waiting_signup"] == 0
    assert s["meta_roles_url"] is None and "segredo" not in str(s)
    url = "https://developers.facebook.com/apps/998877665544/roles/roles/"
    monkeypatch.setattr(settings, "meta_roles_url", f" {url} ")
    assert (await summary(world))["meta_roles_url"] == url


async def test_resumo_requests_closed_no_limite(world, monkeypatch):
    monkeypatch.setattr("app.routers.admin_requests.MAX_PENDING", 2)
    await ask(world, 1)
    assert (await summary(world))["requests_closed"] is False
    await ask(world, 2)
    assert (await summary(world))["requests_closed"] is True
