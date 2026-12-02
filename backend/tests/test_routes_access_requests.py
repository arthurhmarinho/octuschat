"""POST /access-requests, a rota pública (precisa de TEST_DATABASE_URL)."""

import pytest
from sqlalchemy import func, select, text

from app import crud
from app.models.access_request import AccessRequest
from app.services import access_requests as svc
from tests.conftest import requires_pg
from tests.test_routes_cadastro import SECRET, hdr, world  # noqa: F401  (world é fixture)

pytestmark = requires_pg

BODY = {"name": "Maria", "email": "Maria@X.com", "ig_username": "@Maria.Ig", "message": "para minha loja"}


async def send(world, body=None, ip="203.0.113.7", secret=True, **extra):
    headers = hdr() if secret else {}
    if ip:
        headers["X-Octus-Client-IP"] = ip
    return await world["c"].post("/access-requests", headers=headers, json={**(body or BODY), **extra})


async def rows(world) -> list[AccessRequest]:
    async with world["sessions"]() as db:
        return list((await db.execute(select(AccessRequest).order_by(AccessRequest.id))).scalars())


async def test_cria_e_normaliza(world):
    r = await send(world)
    assert r.status_code == 202 and r.json() == {"ok": True}
    (row,) = await rows(world)
    assert (row.name, row.email, row.ig_username) == ("Maria", "maria@x.com", "maria.ig")
    assert row.message == "para minha loja" and row.status == "pending"


async def test_ip_so_vira_hash(world):
    await send(world, ip="203.0.113.7")
    (row,) = await rows(world)
    assert row.ip_hash == svc.hash_ip("203.0.113.7", SECRET) and len(row.ip_hash) == 64
    async with world["sessions"]() as db:
        dump = str((await db.execute(text("select * from access_requests"))).mappings().all())
    assert "203.0.113.7" not in dump


async def test_sem_ip_cria_sem_hash(world):
    assert (await send(world, ip=None)).status_code == 202
    assert (await rows(world))[0].ip_hash is None


async def test_mensagem_vazia_vira_nulo(world):
    await send(world, message="   ")
    assert (await rows(world))[0].message is None


@pytest.mark.parametrize("other", [
    {"email": "MARIA@x.com", "ig_username": "outro"},
    {"email": "outro@x.com", "ig_username": "MARIA.ig"},
])
async def test_duplicado_nao_cria_e_responde_igual(world, other):
    first = await send(world, ip="1.1.1.1")
    again = await send(world, {**BODY, **other}, ip="2.2.2.2")
    assert (again.status_code, again.json()) == (first.status_code, first.json())
    assert len(await rows(world)) == 1


async def test_duplicado_de_aprovado_tambem_nao_cria(world):
    await send(world)
    async with world["sessions"]() as db:
        (row,) = await crud.access_request.list_for_admin(db)
        invite, _ = await crud.invite.create(db, "signup", ig_username="maria.ig")
        await crud.access_request.approve(db, row.id, invite.id, world["admin"].id)
    assert (await send(world, ip="9.9.9.9")).status_code == 202
    assert len(await rows(world)) == 1


async def test_recusado_pode_pedir_de_novo(world):
    await send(world)
    async with world["sessions"]() as db:
        (row,) = await crud.access_request.list_for_admin(db)
        await crud.access_request.reject(db, row.id, world["admin"].id)
    assert (await send(world, ip="9.9.9.9")).status_code == 202
    assert len(await rows(world)) == 2


async def test_email_de_usuario_existente_nao_cria(world):
    r = await send(world, {**BODY, "email": "COMUM@x.com"})
    assert r.status_code == 202 and r.json() == {"ok": True}
    assert await rows(world) == []


async def test_quarta_do_mesmo_ip_em_uma_hora_da_429(world):
    for i in range(3):
        assert (await send(world, {**BODY, "email": f"p{i}@x.com", "ig_username": f"p{i}"})).status_code == 202
    r = await send(world, {**BODY, "email": "p9@x.com", "ig_username": "p9"})
    assert r.status_code == 429 and r.json()["detail"] == "Muitos pedidos. Tente de novo mais tarde"
    assert len(await rows(world)) == 3
    # outro IP segue livre
    assert (await send(world, {**BODY, "email": "q@x.com", "ig_username": "q"}, ip="198.51.100.1")).status_code == 202


async def test_limite_de_ip_conta_so_a_ultima_hora(world):
    for i in range(3):
        await send(world, {**BODY, "email": f"p{i}@x.com", "ig_username": f"p{i}"})
    async with world["sessions"]() as db:
        await db.execute(text("update access_requests set created_at = now() - interval '2 hours'"))
        await db.commit()
    assert (await send(world, {**BODY, "email": "novo@x.com", "ig_username": "novo"})).status_code == 202


async def test_limite_global_da_503(world, monkeypatch):
    monkeypatch.setattr("app.routers.access_requests.MAX_PENDING", 2)
    for i in range(2):
        assert (await send(world, {**BODY, "email": f"p{i}@x.com", "ig_username": f"p{i}"}, ip=f"10.0.0.{i}")).status_code == 202
    r = await send(world, {**BODY, "email": "z@x.com", "ig_username": "z"}, ip="10.0.0.99")
    assert r.status_code == 503 and r.json()["detail"] == "Pedidos de acesso temporariamente fechados"
    assert len(await rows(world)) == 2


@pytest.mark.parametrize("secret", [True, False])
async def test_exige_o_segredo(world, secret):
    r = await send(world, secret=secret)
    assert r.status_code == (202 if secret else 401)
    assert len(await rows(world)) == (1 if secret else 0)


async def test_segredo_errado_da_401(world):
    r = await world["c"].post("/access-requests", headers={"X-Octus-Secret": "errado"}, json=BODY)
    assert r.status_code == 401


@pytest.mark.parametrize("patch,detail", [
    ({"name": "   "}, "Informe o nome"),
    ({"name": "x" * 121}, "Nome longo demais (até 120 caracteres)"),
    ({"email": "sem-arroba"}, "E-mail inválido"),
    ({"ig_username": "tem espaço"}, None),
    ({"ig_username": "@"}, None),
    ({"ig_username": "a" * 31}, None),
    ({"message": "m" * 501}, "Texto longo demais (até 500 caracteres)"),
])
async def test_campos_invalidos_dao_422(world, patch, detail):
    r = await send(world, {**BODY, **patch})
    assert r.status_code == 422
    if detail:
        assert r.json()["detail"] == detail
    assert await rows(world) == []


async def test_campo_faltando_da_422(world):
    r = await world["c"].post("/access-requests", headers=hdr(), json={"name": "Maria"})
    assert r.status_code == 422


async def test_mensagem_de_500_caracteres_passa(world):
    assert (await send(world, message="m" * 500)).status_code == 202


async def test_a_rota_publica_nao_aparece_em_pessoas_do_admin(world):
    await send(world)
    r = await world["c"].get("/admin/people", headers=hdr(world["admin"].id))
    assert "maria" not in r.text.lower()
