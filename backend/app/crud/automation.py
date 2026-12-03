"""Operações de banco para automações."""

import unicodedata

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.automation import Automation, TriggerType
from app.schemas.automation import AutomationCreate, AutomationUpdate


def _normalize(text: str | None) -> str:
    """Sem acentos e sem diferença de maiúsculas, para comparar texto."""
    decomposed = unicodedata.normalize("NFKD", (text or "").casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _keywords(raw: str | None) -> list[str]:
    """Lista gravada como "a, b, c" → palavras normalizadas, sem as vazias."""
    words = (_normalize(w).strip() for w in (raw or "").split(","))
    return [w for w in words if w]


def _contains_any(raw: str | None, text: str | None) -> bool:
    """True se qualquer palavra da lista `raw` estiver contida no texto."""
    normalized = _normalize(text)
    return any(w in normalized for w in _keywords(raw))


def _matches_keyword(auto: Automation, text: str | None) -> bool:
    """True se o texto contém qualquer palavra-chave da automação."""
    return _contains_any(auto.keyword, text)


def _excluded(auto: Automation, text: str | None) -> bool:
    """True se o texto contém alguma palavra de exclusão da automação."""
    return _contains_any(auto.exclude_keywords, text)


def _graph_json(graph) -> dict:
    """Grafo validado → JSON gravado (sem campos nulos)."""
    return graph.model_dump(exclude_none=True)


async def create(db: AsyncSession, data: AutomationCreate) -> Automation:
    fields = data.model_dump(exclude={"graph"})
    automation = Automation(**fields, graph=_graph_json(data.graph))
    db.add(automation)
    await db.commit()
    await db.refresh(automation)
    return automation


async def get(db: AsyncSession, automation_id: int) -> Automation | None:
    return await db.get(Automation, automation_id)


async def list_by_account(db: AsyncSession, account_id: str) -> list[Automation]:
    result = await db.execute(
        select(Automation).where(Automation.account_id == account_id)
    )
    return list(result.scalars().all())


async def update(
    db: AsyncSession, automation: Automation, data: AutomationUpdate
) -> Automation:
    for field, value in data.model_dump(exclude_unset=True, exclude={"graph"}).items():
        setattr(automation, field, value)
    if data.graph is not None:
        automation.graph = _graph_json(data.graph)
    await db.commit()
    await db.refresh(automation)
    return automation


async def delete(db: AsyncSession, automation: Automation) -> None:
    await db.delete(automation)
    await db.commit()


async def bind_next_posts(db: AsyncSession, account_id: str, media_id: str) -> None:
    """Vincula automações 'próxima publicação' ao 1º post novo (fora do baseline)."""
    if not media_id:
        return
    result = await db.execute(
        select(Automation).where(
            Automation.account_id == account_id,
            Automation.enabled.is_(True),
            Automation.bind_next.is_(True),
            Automation.post_id.is_(None),
        )
    )
    changed = False
    for auto in result.scalars().all():
        baseline = auto.baseline_media_ids or []
        if media_id not in baseline:
            auto.post_id = media_id  # vincula → passa a agir como "específica"
            changed = True
    if changed:
        await db.commit()


async def find_matching(
    db: AsyncSession, account_id: str, text: str, post_id: str | None
) -> list[Automation]:
    """Retorna automações habilitadas cujo gatilho casa com o comentário."""
    result = await db.execute(
        select(Automation).where(
            Automation.account_id == account_id,
            Automation.enabled.is_(True),
        )
    )
    candidates = list(result.scalars().all())

    matches: list[Automation] = []
    for auto in candidates:
        # "Próxima publicação" ainda não vinculada não dispara em post algum.
        if auto.bind_next and not auto.post_id:
            continue
        if auto.post_id and auto.post_id != post_id:
            continue
        if _excluded(auto, text):
            continue
        if auto.trigger == TriggerType.COMMENT_ANY:
            matches.append(auto)
        elif auto.trigger == TriggerType.COMMENT_KEYWORD and _matches_keyword(auto, text):
            matches.append(auto)
    return matches


async def find_matching_dm(
    db: AsyncSession, account_id: str, text: str
) -> list[Automation]:
    """Casa automações de DM. Palavra-chave tem prioridade; se nenhuma casar,
    cai nas de resposta padrão (dm_any)."""
    result = await db.execute(
        select(Automation).where(
            Automation.account_id == account_id,
            Automation.enabled.is_(True),
            Automation.trigger.in_([TriggerType.DM_KEYWORD, TriggerType.DM_ANY]),
        )
    )
    candidates = list(result.scalars().all())

    keyword_matches = [
        a
        for a in candidates
        if a.trigger == TriggerType.DM_KEYWORD
        and _matches_keyword(a, text)
        and not _excluded(a, text)
    ]
    if keyword_matches:
        return keyword_matches

    # Fallback: resposta padrão (respeitando exclusão).
    return [
        a
        for a in candidates
        if a.trigger == TriggerType.DM_ANY and not _excluded(a, text)
    ]


async def find_matching_story(
    db: AsyncSession, account_id: str, text: str
) -> list[Automation]:
    """Casa automações de resposta a story. A palavra-chave é opcional:
    automações COM keyword têm prioridade (se o texto casar); se nenhuma casar,
    caem as SEM keyword (qualquer resposta ao story)."""
    result = await db.execute(
        select(Automation).where(
            Automation.account_id == account_id,
            Automation.enabled.is_(True),
            Automation.trigger == TriggerType.STORY_REPLY,
        )
    )
    candidates = list(result.scalars().all())

    keyword_matches = [
        a for a in candidates if _matches_keyword(a, text) and not _excluded(a, text)
    ]
    if keyword_matches:
        return keyword_matches

    # Sem keyword = qualquer resposta ao story (respeitando exclusão).
    return [a for a in candidates if not _keywords(a.keyword) and not _excluded(a, text)]


async def find_matching_story_mention(
    db: AsyncSession, account_id: str
) -> list[Automation]:
    """Casa automações de menção em story. Não há texto/keyword: qualquer menção
    à conta dispara as automações STORY_MENTION habilitadas."""
    result = await db.execute(
        select(Automation).where(
            Automation.account_id == account_id,
            Automation.enabled.is_(True),
            Automation.trigger == TriggerType.STORY_MENTION,
        )
    )
    return list(result.scalars().all())
