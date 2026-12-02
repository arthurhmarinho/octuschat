"""Busca a imagem de perfil na CDN da Meta e a entrega pelo backend.

As URLs de foto são assinadas e expiram (daí os 403), e a CDN pode bloquear o
uso a partir de outro domínio; por isso o front pede a imagem ao backend.
Nunca loga a URL: ela é assinada.
"""

import logging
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
    """Baixa a imagem (máx. 1 MB, só `image/*`). Nunca levanta."""
    if not url or not url.startswith("https://"):
        return Fetched()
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
