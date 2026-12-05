"""Conversas: contatos com o histórico de mensagens (enviadas e recebidas)."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app import crud
from app.core.auth import current_user
from app.core.database import get_session
from app.core.ownership import owned_account
from app.models.user import User

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.get("")
async def list_conversations(
    account_id: str,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    """Lista contatos (ordenados pela última mensagem) com suas mensagens."""
    await owned_account(account_id, user, db)
    contacts = await crud.contact.list_by_account(db, account_id)
    # Uma consulta para todas: uma por contato custava uma ida ao banco cada.
    messages = await crud.message.list_by_account_contacts(db, account_id)
    out = []
    for c in contacts:
        out.append(
            {
                "contact": {
                    "id": c.id,
                    "ig_user_id": c.ig_user_id,
                    "username": c.username,
                    "has_avatar": bool(c.profile_pic),
                    "avatar_pending": c.avatar_pending,
                    "profile_synced_at": c.profile_synced_at,
                    "last_message_at": c.last_message_at,
                    # Base da janela de 24h mostrada no cabeçalho da conversa.
                    "last_inbound_at": c.last_inbound_at,
                },
                "messages": [
                    {
                        "id": m.id,
                        "direction": m.direction,
                        "text": m.text,
                        "payload": m.payload,
                        "source": m.source,
                        "created_at": m.created_at,
                    }
                    for m in messages.get(c.id, [])
                ],
            }
        )
    return out
