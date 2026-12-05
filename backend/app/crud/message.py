"""Operações de banco para mensagens."""

from sqlalchemy import select, text as sql_text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.contact import Contact
from app.models.message import Message


async def create(
    db: AsyncSession,
    account_id: str,
    contact_id: int,
    direction: str,
    text: str,
    source: str,
    mid: str | None = None,
    payload: dict | None = None,
) -> Message:
    """Grava a mensagem na conversa.

    Com `mid` (recebida por DM), a mesma mensagem não entra duas vezes: se a
    conta já a tem, devolve a que existe.
    """
    values = dict(
        account_id=account_id,
        contact_id=contact_id,
        direction=direction,
        text=text,
        source=source,
        payload=payload,
    )
    if not mid:
        msg = Message(**values)
        db.add(msg)
        await db.commit()
        await db.refresh(msg)
        return msg

    stmt = (
        pg_insert(Message)
        .values(mid=mid, **values)
        .on_conflict_do_nothing(
            index_elements=["account_id", "mid"],
            index_where=sql_text("mid IS NOT NULL"),
        )
        .returning(Message.id)
    )
    await db.execute(stmt)
    await db.commit()
    result = await db.execute(
        select(Message).where(Message.account_id == account_id, Message.mid == mid)
    )
    return result.scalar_one()


async def list_by_contact(db: AsyncSession, contact_id: int) -> list[Message]:
    result = await db.execute(
        select(Message)
        .where(Message.contact_id == contact_id)
        .order_by(Message.created_at.asc())
    )
    return list(result.scalars().all())


async def list_by_account_contacts(db: AsyncSession, account_id: str) -> dict[int, list[Message]]:
    """Mensagens de todos os contatos da conta, por contato, numa consulta só.

    Contato sem mensagem não aparece no dicionário.
    """
    result = await db.execute(
        select(Message)
        .join(Contact, Message.contact_id == Contact.id)
        .where(Contact.account_id == account_id)
        .order_by(Message.contact_id, Message.created_at.asc(), Message.id.asc())
    )
    grouped: dict[int, list[Message]] = {}
    for message in result.scalars():
        grouped.setdefault(message.contact_id, []).append(message)
    return grouped
