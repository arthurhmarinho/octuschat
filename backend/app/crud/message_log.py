"""Operações de banco para o log de mensagens (idempotência/auditoria).

Um disparo reserva a sua chave (`claim`) ANTES de enviar e grava o resultado
(`finish`) depois. A linha reservada já basta para ninguém enviar de novo.
Cada escrita faz commit.
"""

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.message_log import PROCESSING, MessageLog


async def exists_for_comment(db: AsyncSession, comment_id: str) -> bool:
    result = await db.execute(
        select(MessageLog.id).where(MessageLog.comment_id == comment_id)
    )
    return result.first() is not None


async def claim(
    db: AsyncSession, key: str, automation_id: int, recipient_id: str
) -> bool:
    """Reserva a chave de idempotência. False = já tinha sido reservada."""
    stmt = (
        pg_insert(MessageLog)
        .values(
            comment_id=key,
            automation_id=automation_id,
            recipient_id=recipient_id,
            status=PROCESSING,
        )
        .on_conflict_do_nothing(index_elements=["comment_id"])
        .returning(MessageLog.id)
    )
    claimed = (await db.execute(stmt)).scalar_one_or_none() is not None
    await db.commit()
    return claimed


async def finish(
    db: AsyncSession, key: str, status: str, error: str | None = None
) -> None:
    """Grava o resultado (sent, failed ou skipped) numa chave reservada."""
    await db.execute(
        update(MessageLog)
        .where(MessageLog.comment_id == key)
        .values(status=status, error=error)
    )
    await db.commit()
