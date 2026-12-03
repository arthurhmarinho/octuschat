"""Casamento de palavra-chave: lista separada por vírgula, sem acento nem caixa."""

import unicodedata

import pytest

from app import crud
from app.crud.automation import _keywords
from app.models.account import InstagramAccount
from app.models.automation import Automation, TriggerType
from tests.conftest import requires_pg

ACC = "acc-kw"


def test_keywords_separa_normaliza_e_descarta_vazias():
    assert _keywords("  Octus ,OCTUSCHAT,, Segurança , ") == ["octus", "octuschat", "seguranca"]


@pytest.mark.parametrize("raw", [None, "", "   ", ",", " , ,", "́"])
def test_keywords_sem_palavra_util(raw):
    assert _keywords(raw) == []


async def _comment(db, text):
    return await crud.automation.find_matching(db, ACC, text, "post-1")


async def _dm(db, text):
    return await crud.automation.find_matching_dm(db, ACC, text)


async def _story(db, text):
    return await crud.automation.find_matching_story(db, ACC, text)


KINDS = [
    pytest.param(TriggerType.COMMENT_KEYWORD, _comment, id="comentario"),
    pytest.param(TriggerType.DM_KEYWORD, _dm, id="dm"),
    pytest.param(TriggerType.STORY_REPLY, _story, id="story"),
]

CASES = [
    # várias palavras: casa qualquer uma
    ("octus, octuschat", None, "Octus", True),
    ("octus, octuschat", None, "Octuschat", True),
    ("preço, link", None, "manda o link", True),
    ("preço, link", None, "bom dia", False),
    # o texto gravado inteiro não é mais exigido nem especial
    ("octus, octuschat", None, "quero octus, octuschat", True),
    # espaços extras e vírgula sobrando
    ("  quero  ,  link ,", None, "me passa o link", True),
    (",,quero,,", None, "eu quero", True),
    (",,quero,,", None, "oi, tudo bem?", False),
    # acento nos dois sentidos
    ("segurança", None, "fale de seguranca", True),
    ("seguranca", None, "fale de segurança", True),
    ("segurança", None, unicodedata.normalize("NFD", "segurança"), True),
    # maiúsculas
    ("SEGURANÇA", None, "seguranca", True),
    ("seguranca", None, "SEGURANÇA!", True),
    # palavra única e expressão com espaço continuam funcionando
    ("quero", None, "eu quero isso", True),
    ("quero", None, "bom dia", False),
    ("eu quero", None, "Eu quero saber", True),
    ("eu quero", None, "quero eu", False),
    # exclusão (lista, acento e caixa)
    ("quero", "não", "NAO quero", False),
    ("quero", "nao", "não quero", False),
    ("quero", "golpe, Segurança", "quero seguranca", False),
    ("quero", " , ,", "quero, sim", True),
    ("quero", "golpe", "quero muito", True),
]


def _auto(trigger, **extra) -> Automation:
    return Automation(account_id=ACC, name=extra.pop("name", "a"), trigger=trigger, graph={}, **extra)


async def _setup(db, *autos):
    db.add(InstagramAccount(ig_user_id=ACC, username="acc", access_token_enc="x"))
    await db.flush()
    db.add_all(autos)
    await db.commit()


@requires_pg
@pytest.mark.parametrize("trigger,find", KINDS)
async def test_casamento_por_gatilho(pg_sessions, trigger, find):
    async with pg_sessions() as db:
        await _setup(db, _auto(trigger))
        auto = (await crud.automation.list_by_account(db, ACC))[0]
        wrong = []
        for keyword, exclude, text, expected in CASES:
            auto.keyword, auto.exclude_keywords = keyword, exclude
            await db.commit()
            if bool(await find(db, text)) is not expected:
                wrong.append((keyword, exclude, text, expected))
        assert wrong == []


@requires_pg
@pytest.mark.parametrize(
    "trigger,find",
    [
        pytest.param(TriggerType.COMMENT_KEYWORD, _comment, id="comentario"),
        pytest.param(TriggerType.DM_KEYWORD, _dm, id="dm"),
    ],
)
async def test_keyword_so_com_virgulas_nao_casa_tudo(pg_sessions, trigger, find):
    async with pg_sessions() as db:
        await _setup(db, _auto(trigger, keyword=" , ,"))
        assert await find(db, "oi, tudo bem?") == []


@requires_pg
async def test_dm_any_respeita_exclusao_sem_acento(pg_sessions):
    async with pg_sessions() as db:
        await _setup(db, _auto(TriggerType.DM_ANY, exclude_keywords="preço, golpe"))
        assert await _dm(db, "qual o PRECO?") == []
        assert len(await _dm(db, "bom dia")) == 1


@requires_pg
async def test_comment_any_respeita_exclusao_sem_acento(pg_sessions):
    async with pg_sessions() as db:
        await _setup(db, _auto(TriggerType.COMMENT_ANY, exclude_keywords="spam, promoção"))
        assert await _comment(db, "PROMOCAO imperdível") == []
        assert len(await _comment(db, "lindo")) == 1


@requires_pg
@pytest.mark.parametrize("blank", [None, "", " , "])
async def test_story_sem_palavra_util_responde_qualquer_texto(pg_sessions, blank):
    async with pg_sessions() as db:
        await _setup(
            db,
            _auto(TriggerType.STORY_REPLY, name="geral", keyword=blank),
            _auto(TriggerType.STORY_REPLY, name="kw", keyword="preço, link"),
        )
        assert [a.name for a in await _story(db, "story lindo")] == ["geral"]
        assert [a.name for a in await _story(db, "manda o LINK")] == ["kw"]
