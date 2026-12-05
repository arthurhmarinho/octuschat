"""Rotas /avatar: a imagem passa pelo backend (precisa de TEST_DATABASE_URL)."""

from datetime import datetime, timedelta, timezone

import httpx
import pytest
from httpx import ASGITransport

from app import crud
from app.core.config import settings
from app.core.database import get_session
from app.main import app
from app.services import avatar, instagram_api, profile_sync, token_service
from tests.conftest import requires_pg

pytestmark = requires_pg

SECRET = "segredo-de-teste"
OLD = "https://cdn.exemplo/velha.jpg?sig=old"
NEW = "https://cdn.exemplo/nova.jpg?sig=new"
PNG = b"\x89PNG-bytes"


def hdr(uid):
    return {"X-Octus-Secret": SECRET, "X-Octus-User": str(uid)}


@pytest.fixture
async def world(pg_sessions, monkeypatch, fernet_key):
    monkeypatch.setattr(settings, "api_secret", SECRET)
    profile_sync._failed_at.clear()
    cdn = {"hits": [], "big": False, "ctype": "image/png", "in_transaction": []}
    sessions = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        cdn["hits"].append(url)
        # A sessão do pedido em curso está com conexão presa durante o download?
        cdn["in_transaction"].append(sessions[-1].in_transaction())
        if "sig=old" in url:
            return httpx.Response(403)
        body = PNG * 400_000 if cdn["big"] else PNG
        return httpx.Response(200, content=body, headers={"content-type": cdn["ctype"]})

    monkeypatch.setattr(avatar, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)))

    meta = {"n": 0, "profile": {"user_id": "wh", "username": "a_novo", "profile_picture_url": NEW},
            "user": {"username": "c_novo", "profile_pic": NEW}}

    async def get_profile(_u, _t):
        meta["n"] += 1
        return meta["profile"]

    async def get_user_profile(_i, _t):
        meta["n"] += 1
        return meta["user"]

    monkeypatch.setattr(instagram_api, "get_profile", get_profile)
    monkeypatch.setattr(instagram_api, "get_user_profile", get_user_profile)

    async def override():
        async with pg_sessions() as s:
            sessions.append(s)
            yield s

    app.dependency_overrides[get_session] = override
    async with pg_sessions() as db:
        a = await crud.user.create(db, "a@x.com", "A", "senha-do-usuario-a", must_change_password=False)
        b = await crud.user.create(db, "b@x.com", "B", "senha-do-usuario-b")
        enc = token_service.encrypt_token("tok")
        await crud.account.upsert(db, "a1", enc, username="a", owner_user_id=a.id)
        await crud.account.upsert(db, "b1", enc, username="b", owner_user_id=b.id)
        ca = await crud.contact.upsert(db, "a1", "100", username="ca", profile_pic=OLD)
        cb = await crud.contact.upsert(db, "b1", "200", username="cb", profile_pic=NEW)
        acc = await crud.account.get(db, "a1")
        acc.profile_picture_url = NEW
        await db.commit()
        ids = {"ca": ca.id, "cb": cb.id}
    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        yield {"c": c, "s": pg_sessions, "a": a, "b": b, "cdn": cdn, "meta": meta, "ids": ids}
    app.dependency_overrides.clear()


async def _set(world, kind, key, **vals):
    async with world["s"]() as db:
        obj = await (crud.account.get(db, key) if kind == "acc" else crud.contact.get(db, key))
        for k, v in vals.items():
            setattr(obj, k, v)
        await db.commit()


async def test_avatar_da_conta_devolve_os_bytes_com_cache(world):
    r = await world["c"].get("/instagram/accounts/a1/avatar", headers=hdr(world["a"].id))
    assert r.status_code == 200 and r.content == PNG
    assert r.headers["content-type"] == "image/png"
    assert r.headers["cache-control"] == "private, max-age=86400"


async def test_avatar_da_conta_de_outro_usuario_da_404(world):
    r = await world["c"].get("/instagram/accounts/b1/avatar", headers=hdr(world["a"].id))
    assert r.status_code == 404 and b"IGAA" not in r.content


async def test_avatar_da_conta_403_da_cdn_sincroniza_uma_vez_e_tenta_de_novo(world):
    await _set(world, "acc", "a1", profile_picture_url=OLD)
    r = await world["c"].get("/instagram/accounts/a1/avatar", headers=hdr(world["a"].id))
    assert r.status_code == 200 and r.content == PNG
    assert world["meta"]["n"] == 1
    assert world["cdn"]["hits"] == [OLD, NEW]


async def test_avatar_da_conta_sem_url_sincroniza_e_sem_foto_da_404(world):
    await _set(world, "acc", "a1", profile_picture_url=None)
    world["meta"]["profile"] = {"user_id": "wh", "username": "a_novo"}
    r = await world["c"].get("/instagram/accounts/a1/avatar", headers=hdr(world["a"].id))
    assert r.status_code == 404 and world["meta"]["n"] == 1
    # logo depois: não consulta a Meta de novo
    await world["c"].get("/instagram/accounts/a1/avatar", headers=hdr(world["a"].id))
    assert world["meta"]["n"] == 1


async def test_avatar_acima_de_1mb_ou_sem_image_da_404(world):
    world["cdn"]["big"] = True
    r = await world["c"].get("/instagram/accounts/a1/avatar", headers=hdr(world["a"].id))
    assert r.status_code == 404
    world["cdn"].update(big=False, ctype="text/html")
    r = await world["c"].get("/instagram/accounts/a1/avatar", headers=hdr(world["a"].id))
    assert r.status_code == 404


async def test_avatar_do_contato_escopo_e_bytes(world):
    ok = await world["c"].get(f"/contacts/{world['ids']['cb']}/avatar", headers=hdr(world["b"].id))
    assert ok.status_code == 200 and ok.content == PNG
    alheio = await world["c"].get(f"/contacts/{world['ids']['cb']}/avatar", headers=hdr(world["a"].id))
    nada = await world["c"].get("/contacts/99999/avatar", headers=hdr(world["a"].id))
    assert alheio.status_code == nada.status_code == 404


async def test_avatar_do_contato_403_sincroniza_o_contato(world):
    cid = world["ids"]["ca"]
    r = await world["c"].get(f"/contacts/{cid}/avatar", headers=hdr(world["a"].id))
    assert r.status_code == 200 and r.content == PNG
    assert world["meta"]["n"] == 1
    async with world["s"]() as db:
        c = await crud.contact.get(db, cid)
        assert c.username == "c_novo" and c.profile_pic == NEW and c.profile_synced_at


async def test_avatar_do_contato_sem_url_e_recem_sincronizado_da_404_sem_meta(world):
    cid = world["ids"]["ca"]
    await _set(world, "contact", cid, profile_pic=None, profile_synced_at=datetime.now(timezone.utc))
    r = await world["c"].get(f"/contacts/{cid}/avatar", headers=hdr(world["a"].id))
    assert r.status_code == 404 and world["meta"]["n"] == 0


async def test_listas_nao_expoem_a_url_da_meta(world):
    for path in ("/contacts?account_id=a1", "/conversations?account_id=a1"):
        r = await world["c"].get(path, headers=hdr(world["a"].id))
        assert r.status_code == 200 and "cdn.exemplo" not in r.text and "profile_pic" not in r.text
    r = await world["c"].get("/contacts?account_id=a1", headers=hdr(world["a"].id))
    assert r.json()[0]["has_avatar"] is True


@pytest.mark.parametrize(
    "path,user",
    [("/instagram/accounts/a1/avatar", "a"), ("/contacts/{ca}/avatar", "a"), ("/contacts/{cb}/avatar", "b")],
)
async def test_a_conexao_volta_ao_pool_antes_do_download(world, path, user):
    """Inclui o caminho de nova sincronização (`ca` tem a URL vencida)."""
    r = await world["c"].get(path.format(**world["ids"]), headers=hdr(world[user].id))
    assert r.status_code == 200
    assert world["cdn"]["in_transaction"] and not any(world["cdn"]["in_transaction"])


async def test_avatar_repetido_nao_volta_a_cdn(world):
    path = f"/contacts/{world['ids']['cb']}/avatar"
    first = await world["c"].get(path, headers=hdr(world["b"].id))
    second = await world["c"].get(path, headers=hdr(world["b"].id))
    assert first.content == second.content == PNG
    assert second.headers["content-type"] == "image/png"
    assert world["cdn"]["hits"] == [NEW]
    # o cache não dispensa a checagem de dono
    alheio = await world["c"].get(path, headers=hdr(world["a"].id))
    assert alheio.status_code == 404
