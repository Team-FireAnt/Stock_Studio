"""AI 기능의 입구. 열쇠가 있으면 Claude 로, 없으면 규칙으로 답한다. Claude 가 답하지 못하면 규칙으로 대신하고 그렇게 말한다.

어느 쪽이든 돌려줄 수 있는 것은 글과 코드뿐이다. 거래 헌법을 바꾸거나, 전략을 실행하거나, 주문을 내는 길은 여기에 없다.
"""
from __future__ import annotations

import logging
from collections.abc import Sequence
from difflib import SequenceMatcher
from typing import TYPE_CHECKING, Any

from ..alchemy import compile, compile_out
from ..strategies import declared_name, free_name, renamed
from .ask import NOTE, Asker
from .claude import Claude, Unavailable, connect
from .drafter import Drafter
from .facts import Facts
from .names import Names
from .rules import Reply, Rules
from .teller import Teller

if TYPE_CHECKING:
    from ..services import Services

log = logging.getLogger(__name__)


class AiService:
    def __init__(self, svc: Services, claude: Claude | None = None):
        """claude 를 주지 않으면 설정에서 열쇠를 찾는다."""
        self._svc = svc
        claude = claude or connect(svc.settings)
        aliases = [(alias, theme.name) for theme in svc.book.themes for alias in theme.aliases]
        names, facts = Names(svc.universe, svc.book, aliases), Facts(svc)
        self._rules, self._drafter = Rules(names), Drafter(claude, names) if claude else None
        self._asker, self._teller = Asker(facts, names), Teller(claude, facts, names) if claude else None

    def strategy(self, message: str, source: str, symbol: str | None = None,
                 history: Sequence[tuple[str, str]] = (), asked: Sequence[dict[str, Any]] = ()) -> dict[str, Any]:
        """말을 코드로 옮긴다(types.ts 의 AiStrategyReply). history 는 (role, text) 순서이고, 사용자가 한 말만 쓴다.

        asked 는 바로 앞의 답이 물은 것이다. "2프로 오르면 5주"처럼 짧게 답해도 그 물음과 이어 읽는다.
        """
        env, said = self._svc.compile_env(symbol), [text for role, text in history if role == "user"]
        reply, provider, sorry = None, "claude", ""
        if self._drafter:
            try:
                reply = self._drafter.reply(message, source, env, said, asked)
            except Unavailable as why:
                sorry = f"{why} 정해진 규칙으로 옮겼어요. "
        if reply is None:
            reply, provider = self._by_rules(message, source, env, said, asked), "rules"
        code = None if reply.source is None else self._own_name(reply.source, source)
        return {
            "reply": sorry + reply.text, "source": code, "changed": [] if code is None else changed_lines(source, code),
            "questions": reply.questions, "unsupported": reply.unsupported, "provider": provider,
            "compile": None if code is None else compile_out(compile(code, env), self._svc.universe),
        }

    def _by_rules(self, message: str, *rest: Any) -> Reply:
        """정해진 규칙으로 옮긴다. 변환기에 잘못이 있어도 대화가 끊기지 않고 코드는 그대로다."""
        try:
            return self._rules.reply(message, *rest)
        except Exception:
            log.exception("말을 코드로 옮기다가 오류가 났습니다")
            return Reply("이 말을 옮기다가 문제가 생겨서 코드는 바꾸지 않았어요. 문장을 짧게 나누어 다시 말해 주세요.")

    def _own_name(self, code: str, before: str) -> str:
        """새로 지은 이름을 다른 전략이 이미 쓰고 있으면 번호를 붙인다. 같은 말로 두 번 만들어도 목록에서 구별할 수 있게 한다."""
        name = declared_name(code)
        if not name or name == declared_name(before):
            return code
        return renamed(code, free_name(name, {row["name"] for row in self._svc.strategies.all()}))

    def ask(self, symbol: str, question: str) -> dict[str, Any]:
        """종목 질문에 저장된 사실로 답한다(types.ts 의 AskReply)."""
        asker, found, provider, sorry = self._asker, None, "claude", ""
        if self._teller:
            try:
                found = self._teller.found(symbol, question)
            except Unavailable as why:
                sorry = f"{why} 찾은 사실을 그대로 보여 드려요. "
        if found is None:
            found, provider = asker.found(symbol, question), "rules"
        blocks = [*asker.refusal(question), *asker.missing(symbol, question), *found, *asker.news(symbol, question)]
        return {"blocks": [b.out() for b in blocks], "provider": provider, "note": sorry + NOTE}


def changed_lines(before: str, after: str) -> list[int]:
    """새로 생기거나 바뀐 줄 번호(1부터). 빈 줄은 뺀다."""
    old, new = before.splitlines(), after.splitlines()
    matcher = SequenceMatcher(None, old, new, autojunk=False)
    return [n + 1 for tag, _, _, start, end in matcher.get_opcodes() if tag in ("insert", "replace")
            for n in range(start, end) if new[n].strip()]
