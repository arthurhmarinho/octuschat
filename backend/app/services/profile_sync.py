"""Mantém @ e foto da conta conectada em dia com a Meta.

A Meta não avisa quando alguém troca o @ (não há webhook), então a conta é
reconsultada de tempos em tempos. Tudo aqui é best-effort: uma falha ao falar
com a Meta nunca levanta nem quebra quem chamou.

A URL da foto é assinada e expira: nunca vai para log nem para a API; o front
usa a rota `/avatar`, que busca a imagem pelo backend.
"""

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import redact_secrets
from app.models.account import InstagramAccount
from app.services import instagram_api, token_service

logger = logging.getLogger("inboxpilot.profile")

# Perfil mais velho que isto é reconsultado ao listar as contas.
STALE_AFTER = timedelta(hours=6)
# Timeout das consultas feitas no meio de uma requisição do usuário.
REQUEST_TIMEOUT = 5.0
# Depois de uma falha, a listagem não tenta de novo a mesma conta por este tempo
# (evita pagar o timeout a cada recarga de página).
FAILURE_COOLDOWN = 300.0
_failed_at: dict[str, float] = {}


def is_stale(account: InstagramAccount, now: datetime | None = None) -> bool:
    synced = account.profile_synced_at
    if synced is None:
        return True
    if synced.tzinfo is None:
        synced = synced.replace(tzinfo=timezone.utc)
    return (now or datetime.now(timezone.utc)) - synced > STALE_AFTER


def can_resync(account: InstagramAccount) -> bool:
    """Evita sincronizar a cada carga do `<img>` (ver `avatar.RESYNC_AFTER_SECONDS`)."""
    from app.services import avatar

    synced = account.profile_synced_at
    return synced is None or avatar.older_than_resync(synced)


async def sync_account_profile(
    db: AsyncSession,
    account: InstagramAccount,
    token: str | None = None,
    timeout: float | None = None,
) -> bool:
    """Consulta `/me` e atualiza @, foto e `ig_id`. True se sincronizou.

    Nunca levanta. Em erro 190 marca `token_invalid_at` (via `note_api_error`).
    """
    try:
        token = token or token_service.read_token(account)
        call = instagram_api.get_profile(account.ig_user_id, token)
        profile = await (asyncio.wait_for(call, timeout) if timeout else call)
        if not isinstance(profile, dict):
            raise ValueError("resposta inesperada do /me")
    except Exception as exc:  # noqa: BLE001
        _failed_at[account.ig_user_id] = time.monotonic()
        logger.info(
            "Perfil da conta %s não sincronizado: %s",
            account.ig_user_id,
            redact_secrets(str(exc)) or type(exc).__name__,
        )
        try:
            await token_service.note_api_error(db, account, exc)
        except Exception:  # noqa: BLE001
            logger.exception("Falha ao registrar o erro da Meta (%s).", account.ig_user_id)
        return False

    try:
        if profile.get("username"):
            account.username = profile["username"]
        # No /me, `user_id` é o id do webhook (entry.id).
        if profile.get("user_id"):
            account.ig_id = str(profile["user_id"])
        if "profile_picture_url" in profile:
            account.profile_picture_url = profile.get("profile_picture_url") or None
        elif profile.get("has_profile_pic") is False:
            account.profile_picture_url = None
        account.profile_synced_at = datetime.now(timezone.utc)
        await db.commit()
    except Exception:  # noqa: BLE001
        await db.rollback()
        logger.exception("Falha ao gravar o perfil da conta %s.", account.ig_user_id)
        return False
    _failed_at.pop(account.ig_user_id, None)
    return True


async def sync_stale(
    db: AsyncSession, accounts: list[InstagramAccount], timeout: float = REQUEST_TIMEOUT
) -> None:
    """Sincroniza só as contas com perfil velho (usado ao listar). Best-effort."""
    now = time.monotonic()
    for account in accounts:
        if account.token_invalid_at is not None or not is_stale(account):
            continue
        failed = _failed_at.get(account.ig_user_id)
        if failed is not None and now - failed < FAILURE_COOLDOWN:
            continue
        await sync_account_profile(db, account, timeout=timeout)


async def sync_all(db: AsyncSession, accounts: list[InstagramAccount]) -> dict[str, int]:
    """Rotina do worker: todas as contas que a Meta não recusou."""
    counts = {"synced": 0, "failed": 0}
    for account in accounts:
        ok = await sync_account_profile(db, account, timeout=15)
        counts["synced" if ok else "failed"] += 1
    return counts
