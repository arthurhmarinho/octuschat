"""Busca a imagem de perfil na CDN da Meta e a entrega pelo backend.

As URLs de foto são assinadas e expiram (daí os 403), e a CDN pode bloquear o
uso a partir de outro domínio; por isso o front pede a imagem ao backend.
Nunca loga a URL: ela é assinada.

As imagens baixadas ficam um tempo em memória: sem isso, cada pedido do `<img>`
(outra aba, outro navegador, cache vencido) iria à CDN de novo.
"""

import logging
import time
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx

logger = logging.getLogger("inboxpilot.avatar")

MAX_BYTES = 1_000_000
TIMEOUT = 5.0
# Depois de uma sincronização, não força outra por esta janela (o `<img>` pede
# a rota a cada carga de página; sem isso um contato sem foto consultaria a
# Meta o tempo todo).
RESYNC_AFTER_SECONDS = 600

CACHE_TTL = 6 * 3600.0
CACHE_MAX_ITEMS = 500
CACHE_MAX_BYTES = 20_000_000
# URL → (validade, bytes, content-type), da menos para a mais usada.
_cache: "OrderedDict[str, tuple[float, bytes, str]]" = OrderedDict()
_cache_bytes = 0


def clear_cache() -> None:
    global _cache_bytes
    _cache.clear()
    _cache_bytes = 0


def _forget(url: str) -> None:
    global _cache_bytes
    entry = _cache.pop(url, None)
    if entry is not None:
        _cache_bytes -= len(entry[1])


def _cached(url: str) -> "Fetched | None":
    entry = _cache.get(url)
    if entry is None:
        return None
    expires, data, ctype = entry
    if time.monotonic() >= expires:
        _forget(url)
        return None
    _cache.move_to_end(url)
    return Fetched(data=data, content_type=ctype)


def _remember(url: str, data: bytes, ctype: str) -> None:
    global _cache_bytes
    _forget(url)
    _cache[url] = (time.monotonic() + CACHE_TTL, data, ctype)
    _cache_bytes += len(data)
    while _cache and (len(_cache) > CACHE_MAX_ITEMS or _cache_bytes > CACHE_MAX_BYTES):
        _forget(next(iter(_cache)))


def older_than_resync(synced: datetime) -> bool:
    if synced.tzinfo is None:
        synced = synced.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - synced).total_seconds() > RESYNC_AFTER_SECONDS


@dataclass
class Fetched:
    data: bytes | None = None
    content_type: str | None = None
    # URL vencida/negada (403/404): vale a pena sincronizar e tentar de novo.
    expired: bool = False


def _client() -> httpx.AsyncClient:
    """Ponto único (os testes trocam o transporte)."""
    return httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True)


async def fetch_image(url: str | None) -> Fetched:
    """Baixa a imagem (máx. 1 MB, só `image/*`). Nunca levanta.

    Só as que vieram com imagem ficam em cache: uma falha é tentada de novo.
    """
    if not url or not url.startswith("https://"):
        return Fetched()
    hit = _cached(url)
    if hit is not None:
        return hit
    img = await _download(url)
    if img.data is not None:
        _remember(url, img.data, img.content_type)
    return img


async def _download(url: str) -> Fetched:
    try:
        async with _client() as client:
            async with client.stream("GET", url) as resp:
                if resp.status_code in (403, 404, 410):
                    return Fetched(expired=True)
                if not resp.is_success:
                    return Fetched()
                ctype = resp.headers.get("content-type", "").split(";")[0].strip().lower()
                if not ctype.startswith("image/"):
                    return Fetched()
                size = resp.headers.get("content-length")
                if size and size.isdigit() and int(size) > MAX_BYTES:
                    return Fetched()
                buf = bytearray()
                async for chunk in resp.aiter_bytes():
                    buf.extend(chunk)
                    if len(buf) > MAX_BYTES:
                        return Fetched()
                return Fetched(data=bytes(buf), content_type=ctype) if buf else Fetched()
    except Exception as exc:  # noqa: BLE001
        logger.info("Falha ao buscar imagem de perfil: %s", type(exc).__name__)
        return Fetched()
