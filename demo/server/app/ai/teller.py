"""Claude 로 종목 질문에 답하기. 사실은 도구(Facts)가 주고, 모델은 물음에 맞는 것을 골라 문장만 다듬는다.

기사 제목과 링크, 관계의 출처는 보내지 않는다. 답의 줄마다 어느 사실인지 번호를 받아서, 제목과 링크, 출처는 여기서 붙인다.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from .ask_names import stocks_in
from .claude import Claude, Unavailable, answered, strict
from .facts import Block, Facts, Line
from .names import Names

ROUNDS = 5  # 도구를 부르고 답하기를 되풀이하는 횟수

_SYSTEM = """너는 주식 차트 사이트 Stock Studio에서 종목 질문에 답한다. 읽는 사람은 주식을 막 시작한 일반 사용자다.

- 먼저 도구로 사실을 찾는다. 도구가 준 사실만 말한다. 알고 있는 지식이나 숫자를 더하지 않는다.
- 한 줄은 사실 하나다. fact에 그 사실의 번호(f1, f2)를 적고, text에 그 사실을 쉬운 해요체로 다시 쓴다. 숫자는 그대로 옮긴다.
- 회사 이름은 fact에 나온 차례대로 빠짐없이 쓴다.
- 물음에 답이 되는 사실만 골라 열 줄까지 쓴다. 묶음의 제목은 프로그램이 붙인다.
- 함께 움직인 것을 원인과 결과로 말하지 않는다. "때문에", "영향으로" 같은 말을 쓰지 않는다.
- 오를지 내릴지 말하거나 사고팔라고 권하지 않는다. 그런 물음이면 오늘의 사실만 보여 준다.
- 이모지와 긴 줄표를 쓰지 않는다."""

_SCHEMA = strict({"lines": {"type": "array", "items": strict({"fact": {"type": "string"}, "text": {"type": "string"}})}})
_COMPANY = {"type": "string", "description": "회사의 이름. 예: 네이버"}
_NOTHING, _OTHER, _TWO = strict({}), strict({"company": _COMPANY}), strict({"first": _COMPANY, "second": _COMPANY})

# 도구 이름 → (사실을 찾는 함수, 받는 회사, 언제 쓰는지). 함수는 지금 보는 종목(page)과 받은 회사들의 종목코드를 차례로 받는다
_TOOLS: dict[str, tuple[Callable[..., Block], dict[str, Any], str]] = {
    "relation_between": (lambda facts, page, a, b: facts.paired(facts.between(a, b), a, b, page), _TWO,
                         "두 회사의 사이를 물으면 부른다. 지금 보는 종목도 이름을 적는다. 납품 관계와 함께 든 테마를 준다."),
    "moved_together": (lambda facts, page, a, b: facts.paired(facts.together(a, b), a, b, page), _TWO,
                       "두 회사가 같이 오르는지 물으면 부른다. 지금 보는 종목도 이름을 적는다. 한쪽이 크게 오른 뒤 다른 쪽도 오른 날을 센 기록을 준다."),
    "today_of": (lambda facts, page, stock: facts.named(facts.today(stock, prices=True), stock, page), _OTHER,
                 "다른 회사의 오늘 시세나 왜 움직였는지 물으면 부른다. 두 회사를 견줄 때는 today와 함께 부른다."),
    "disclosures_of": (lambda facts, page, stock: facts.named(facts.filings(stock), stock, page), _OTHER,
                       "다른 회사의 공시를 물으면 부른다."),
    "suppliers_and_customers": (Facts.partners, _NOTHING, "공급사, 고객사, 납품을 물으면 부른다."),
    "often_moved_together": (Facts.companions, _NOTHING, "같이 움직이는 종목을 물으면 부른다. 기록이 많은 순서로 준다."),
    "themes": (Facts.themes, _NOTHING, "테마나 업종을 물으면 부른다. 오늘 그 테마에서 오른 종목 수도 준다."),
    "today": (lambda facts, page: facts.today(page, prices=True), _NOTHING,
              "오늘의 시세나 왜 움직였는지 물으면 부른다. 가격, 거래량, 시장, 테마, 공시를 준다."),
    "disclosures": (Facts.filings, _NOTHING, "공시를 물으면 부른다. 최근 공시의 제목을 준다."),
    "similar_days": (Facts.similar_days, _NOTHING, "비슷했던 날이나 과거를 물으면 부른다. 오늘과 등락률이 비슷했던 날을 준다."),
}
TOOLS = [{"name": name, "description": when, "input_schema": schema, "strict": True}
         for name, (_, schema, when) in _TOOLS.items()]

# 까닭, 예측, 사고팔라는 말. 사실에 그 말이 그대로 있을 때만 쓸 수 있다
_ADDED = re.compile("때문|덕분|영향|원인|여파|힘입|전망|예상|추천|유망|것으로 보|할 것|오를|내릴|꼭|반드시|기회|상한가|하한가|급등|급락|목표"
                    "|매수|매도|사세요|사야|사도|사기 좋|살 때|살 만|담으|담아|담을|파세요|팔아|팔 때|팔 만|좋은 때|저평가|고평가"
                    "|세요|십시오|거예요|것 같|서예요|저점|고점|바닥|천장")
_WAYS = tuple(re.compile(words) for words in ("올랐|오른|오르|오름|상승", "내렸|내린|내리|내림|떨어|하락"))  # 오름과 내림
_KEPT = re.compile("없|못")  # 사실에 있는데 빠뜨리면 뜻이 달라지는 말


class Teller:
    def __init__(self, claude: Claude, facts: Facts, names: Names):
        self._claude, self._facts, self._names = claude, facts, names

    def found(self, symbol: str, question: str) -> list[Block]:
        """질문에 답하는 사실 묶음들."""
        given: dict[str, tuple[str, Line]] = {}  # 번호 → 도구가 준 사실과 그 묶음의 제목
        asked = f"<stock>{self._names.name(symbol)}</stock>\n<question>\n{question}\n</question>"
        messages: list[dict[str, Any]] = [{"role": "user", "content": asked}]
        for _ in range(ROUNDS):
            answer = self._claude.send(_SYSTEM, messages, _SCHEMA, "low", TOOLS)
            if answer.stop_reason != "tool_use":
                break
            results = [self._run(call, symbol, given) for call in answer.content if call.type == "tool_use"]
            messages += [{"role": "assistant", "content": answer.content}, {"role": "user", "content": results}]
        blocks: dict[str, list[Line]] = {}  # 저장된 묶음의 제목 → 고른 사실
        for told in (answered(answer) or {"lines": []})["lines"]:
            if told["fact"] in given:
                title, fact = given[told["fact"]]
                blocks.setdefault(title, []).append(self._checked(told["text"], fact))
        if not blocks:
            raise Unavailable("Claude가 저장된 사실로 답하지 못해서")
        return [Block(title, tuple(lines)) for title, lines in blocks.items()]

    def _run(self, call: Any, symbol: str, given: dict[str, tuple[str, Line]]) -> dict[str, Any]:
        """도구 하나를 부른 결과. 사실마다 번호를 붙인다."""
        result = {"type": "tool_result", "tool_use_id": call.id}
        find, schema, _ = _TOOLS[call.name]
        stocks = []
        for company in (call.input[key].strip() for key in schema["required"]):
            hit = self._names.at(company, 0) if company else None
            if not hit or hit.kind != "stock":
                why = f"‘{company}’라는 종목은 없어요. 질문에 나온 이름 그대로 다시 불러 주세요."
                return result | {"is_error": True, "content": why}
            stocks.append(hit.key)
        block, lines = find(self._facts, symbol, *stocks), []
        for line in block.lines:
            given[number := f"f{len(given) + 1}"] = block.title, line
            lines.append(f"{number}: {line.text}")
        return result | {"content": "\n".join([f"[{block.title}]", *lines])}

    def _checked(self, text: str, fact: Line) -> Line:
        """모델이 다듬은 문장에 사실의 링크와 출처를 붙인다. 뜻이 달라졌으면 사실의 문장을 그대로 쓴다."""
        lost = _numbers(text) != _numbers(fact.text) or _KEPT.search(fact.text) and not _KEPT.search(text)
        added = _sentences(text) > _sentences(fact.text)  # 덧붙인 문장은 사실이 아니다. 어떤 말인지는 보지 않는다
        swapped = stocks_in(self._names, text) != stocks_in(self._names, fact.text)  # 누가 누구에게 납품하는지가 뒤바뀐다
        return replace(fact, text=fact.text if lost or added or swapped or _strays(text, fact.text) else text)


def _strays(text: str, fact: str) -> bool:
    """사실에 없는 까닭이나 예측, 권하는 말, 방향을 더했는지."""
    added = set(_ADDED.findall(text)) - set(_ADDED.findall(fact))
    return bool(added) or any(way.search(text) and not way.search(fact) for way in _WAYS)


def _sentences(text: str) -> int:
    """문장의 수. "2.0%"의 점은 문장의 끝이 아니다."""
    return len([part for part in re.split(r"[.!?…]+(?:\s|$)|\n", text) if part.strip()])


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}
