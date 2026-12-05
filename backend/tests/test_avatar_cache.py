"""Cache em memória das fotos baixadas da CDN."""

import httpx
import pytest

from app.services import avatar

PNG = b"\x89PNG-bytes"


@pytest.fixture
def cdn(monkeypatch):
    state = {"hits": [], "status": 200, "body": PNG}

    def handler(request: httpx.Request) -> httpx.Response:
        state["hits"].append(str(request.url))
        return httpx.Response(
            state["status"], content=state["body"], headers={"content-type": "image/png"}
        )

    monkeypatch.setattr(avatar, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    return state


def url(n) -> str:
    return f"https://cdn.exemplo/{n}.png?sig=x"


async def test_mesma_url_baixa_uma_vez_so(cdn):
    a = await avatar.fetch_image(url(1))
    b = await avatar.fetch_image(url(1))
    assert a.data == b.data == PNG and b.content_type == "image/png"
    assert cdn["hits"] == [url(1)]


async def test_limite_de_bytes_descarta_as_menos_usadas(cdn, monkeypatch):
    monkeypatch.setattr(avatar, "CACHE_MAX_BYTES", len(PNG) * 2)
    await avatar.fetch_image(url(1))
    await avatar.fetch_image(url(2))
    await avatar.fetch_image(url(1))  # 1 passa a ser a mais recente
    await avatar.fetch_image(url(3))  # sai a 2
    assert avatar._cache_bytes == len(PNG) * 2
    cdn["hits"].clear()
    await avatar.fetch_image(url(1))
    await avatar.fetch_image(url(3))
    assert cdn["hits"] == []
    await avatar.fetch_image(url(2))
    assert cdn["hits"] == [url(2)]


async def test_limite_de_itens(cdn, monkeypatch):
    monkeypatch.setattr(avatar, "CACHE_MAX_ITEMS", 2)
    for n in (1, 2, 3):
        await avatar.fetch_image(url(n))
    assert list(avatar._cache) == [url(2), url(3)]
    assert avatar._cache_bytes == len(PNG) * 2


async def test_url_vencida_nao_entra_no_cache(cdn):
    cdn["status"] = 403
    assert (await avatar.fetch_image(url(1))).expired
    assert not avatar._cache and avatar._cache_bytes == 0
    cdn["status"] = 200
    assert (await avatar.fetch_image(url(1))).data == PNG
    assert len(cdn["hits"]) == 2


async def test_item_vencido_e_baixado_de_novo(cdn, monkeypatch):
    monkeypatch.setattr(avatar, "CACHE_TTL", -1)
    await avatar.fetch_image(url(1))
    await avatar.fetch_image(url(1))
    assert len(cdn["hits"]) == 2 and avatar._cache_bytes == len(PNG)
