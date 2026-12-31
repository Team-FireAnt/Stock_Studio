"""한 종목에 대해 지금 말할 수 있는 사실. 시세 서버와 관계 API에서 직접 찾은 것만 문장으로 만든다.

무엇 때문에 가격이 움직였는지는 적지 않는다(FE-RULE-04). 같은 때에 있던 일을 시각과 함께 적을 뿐이다.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Awaitable, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from app.clients.graph import GraphClient
from app.clients.market import Bar, MarketClient, MarketUnavailable
from app.errors import Refused
from app.korean import clock_text, day_text, particle, won
from shared import clock, market_calendar

_EVENTS = 10  # 하루의 뉴스와 공시에서 각각 읽는 수
_HALF_HOUR = 1_800


@dataclass(frozen=True)
class Fact:
    topic: str  # "price" | "range" | "volume" | "event" | "company", 관계는 "supplier" | "customer" | "contract" | "together"
    text: str
    partner: str = ""  # 관계면 상대 회사의 이름


@dataclass
class Found:
    name: str
    day: str = "오늘"  # 문장에서 그날을 부르는 말
    note: str = ""  # 오늘이 아닌 날을 볼 때 그 까닭
    facts: list[Fact] = field(default_factory=list)

    def about(self, *topics: str) -> list[Fact]:
        return [fact for fact in self.facts if fact.topic in topics]


async def gather(market: MarketClient, graph: GraphClient, code: str) -> Found:
    """시세 서버와 관계 API 가운데 하나가 답하지 않아도 나머지로 답한다."""
    relations = await _or_none(graph.relations(code))
    try:
        detail, state = await asyncio.gather(market.detail(code), market.get("/api/market/state"))
    except MarketUnavailable:
        if relations is None:
            raise
        found = Found(_names(relations).get(code, code))
    else:
        if detail is None:
            raise Refused(404, "not_found", "없는 종목이니 종목을 다시 골라 주세요.")
        found = Found(detail["name"])
        await _add_market(found, market, code, detail, state)
    if relations:
        found.facts += _relation_facts(found.name, code, relations)
    return found


async def _or_none[T](asked: Awaitable[T]) -> T | None:
    try:
        return await asked
    except Refused as error:
        if error.status != 503:
            raise
        return None


# --- 시세 ---


async def _add_market(found: Found, market: MarketClient, code: str, detail: dict[str, Any], state: dict[str, Any]) -> None:
    day = date.fromisoformat(state["day"])
    if not state["is_today"]:
        found.day = day_text(day)
        why = market_calendar.holiday_name(clock.today())
        found.note = f"오늘은 {f'장이 쉬는 날({why})이라' if why else '아직 장이 열리지 않아서'} 마지막 거래일인 {found.day}의 기록이에요."
    first, last = clock.at(day, 8), clock.at(day, 20)
    period = {"code": code, "from": clock.day_start(day), "to": clock.day_start(day) + 86_399, "limit": _EVENTS}
    bars, news, disclosures = await asyncio.gather(
        _or_none(market.bars(code, "1m", first, last)), _or_none(market.get("/api/news", **period)), _or_none(market.get("/api/disclosures", **period))
    )
    is_open = state["is_today"] and state["session"] != "closed"
    found.facts += _price_facts(found, detail, is_open=is_open)
    found.facts += _range_facts(found.day, bars or [])
    found.facts += _volume_facts(found.day, detail, bars or [], is_open=is_open)
    found.facts += _event_facts(found.day, news, disclosures, bars or [])
    found.facts += _company_facts(found.name, detail)


def _price_facts(found: Found, detail: dict[str, Any], *, is_open: bool) -> list[Fact]:
    price, before = detail["price"], detail["prev_close"]
    if price is None:
        return [Fact("price", f"{particle(found.name, '은', '는')} {found.day} 거래된 적이 없어요.")]
    text = f"{found.name}의 {'지금' if is_open else f'{found.day} 마지막'} 가격은 {won(price)}"
    if not before:
        return [Fact("price", f"{text}이에요.")]
    change = price - before
    moved = f"{won(abs(change))}({abs(change) / before * 100:.2f}%) {'올랐어요' if change > 0 else '내렸어요'}" if change else "달라지지 않았어요"
    return [Fact("price", f"{text}이고, 앞 거래일의 종가 {won(before)}에서 {moved}.")]


def _range_facts(day: str, bars: Sequence[Bar]) -> list[Fact]:
    if not bars:
        return []
    highest = max(bars, key=lambda bar: bar.high)  # 같은 값이면 먼저 나온 봉이다
    lowest = min(bars, key=lambda bar: bar.low)
    return [
        Fact("range", f"{day} 고가 {particle(won(highest.high), '은', '는')} {_minute(highest)} 사이에 처음 나왔어요."),
        Fact("range", f"{day} 저가 {particle(won(lowest.low), '은', '는')} {_minute(lowest)} 사이에 처음 나왔어요."),
    ]


def _volume_facts(day: str, detail: dict[str, Any], bars: Sequence[Bar], *, is_open: bool) -> list[Fact]:
    facts = []
    if detail["volume"] is not None:
        text = f"{day} 거래량은 {'지금까지 ' if is_open else ''}{detail['volume']:,}주"
        before = detail.get("prev_volume")
        facts.append(Fact("volume", f"{text}이고, 앞 거래일 하루 거래량 {before:,}주의 {detail['volume'] / before * 100:.0f}%예요." if before else f"{text}예요."))
    total = sum(bar.volume for bar in bars)
    if not total:
        return facts
    halves: defaultdict[int, int] = defaultdict(int)
    for bar in bars:
        halves[(bar.t - 1) // _HALF_HOUR * _HALF_HOUR] += bar.volume
    start = max(halves, key=lambda t: halves[t])
    busiest = max(bars, key=lambda bar: bar.volume)
    return [
        *facts,
        Fact("volume", f"30분씩 나눠 보면 {clock_text(start)}~{clock_text(start + _HALF_HOUR)}에 거래가 가장 많았어요. {halves[start]:,}주로 {day} 거래량의 {halves[start] / total * 100:.0f}%예요."),
        Fact("volume", f"거래가 가장 많았던 1분은 {_minute(busiest)}이고 {busiest.volume:,}주예요."),
    ]


def _event_facts(day: str, news: dict[str, Any] | None, disclosures: dict[str, Any] | None, bars: Sequence[Bar]) -> list[Fact]:
    known = [(kind, answer["items"]) for kind, answer in (("공시", disclosures), ("뉴스", news)) if answer and answer["items"] is not None]
    if not known:
        return [Fact("event", "뉴스와 공시를 받은 것이 없어서 같은 날 있던 일은 알 수 없어요.")]
    items = sorted(((item["t"], kind, item["title"]) for kind, found in known for item in found), key=lambda item: item[0])
    if not items:
        return [Fact("event", f"{day} 저장된 {particle('와 '.join(kind for kind, _ in known), '은', '는')} 없어요.")]
    facts = []
    for t, kind, title in items:
        price = next((bar.close for bar in bars if bar.t - 60 <= t < bar.t), None)
        then = "나왔어요." if price is None else f"나왔고, 그 1분의 마지막 가격은 {won(price)}이에요."
        facts.append(Fact("event", f"{clock_text(t)}에 '{title}' {particle(kind, '이', '가')} {then}"))
    return facts


def _company_facts(name: str, detail: dict[str, Any]) -> list[Fact]:
    facts, company = [], detail.get("company") or {}
    if company.get("sector"):
        facts.append(f"{name}의 업종은 {particle(company['sector'], '이에요', '예요')}.")
    if company.get("summary"):
        facts.append(f"회사 소개: {company['summary']}")
    if detail.get("themes"):
        themes = ", ".join(theme["name"] for theme in detail["themes"])
        facts.append(f"{particle(name, '이', '가')} 든 테마는 {particle(themes, '이에요', '예요')}.")
    if detail.get("high_52w") and detail.get("low_52w"):
        facts.append(f"최근 52주 동안의 고가는 {won(detail['high_52w'])}, 저가는 {won(detail['low_52w'])}이에요.")
    return [Fact("company", text) for text in facts]


def _minute(bar: Bar) -> str:
    """1분봉이 다루는 1분"""
    return f"{clock_text(bar.t - 60)}~{clock_text(bar.t)}"


# --- 관계 ---


def _relation_facts(name: str, code: str, relations: dict[str, Any]) -> list[Fact]:
    names = _names(relations)
    return [*_supply_facts(name, code, relations, names), *_contract_facts(name, code, relations, names), *_together_facts(name, code, relations, names)]


def _supply_facts(name: str, code: str, relations: dict[str, Any], names: dict[str, str]) -> list[Fact]:
    if relations["edges"] is None:
        return [Fact(topic, f"{name}의 납품 관계는 아직 몰라요.") for topic in ("supplier", "customer")]
    facts = []
    for edge in relations["edges"]:
        seller, buyer = names.get(edge["from"], edge["from"]), names.get(edge["to"], edge["to"])
        what = f"({edge['label']})" if edge.get("label") else ""
        source = f" 출처는 {particle(edge['source'], '이에요', '예요')}." if edge.get("source") else ""
        topic, partner = ("customer", buyer) if edge["from"] == code else ("supplier", seller)
        facts.append(Fact(topic, f"{particle(seller, '이', '가')} {buyer}에 납품해요{what}.{_since(edge)}{source}", partner))
    found = {fact.topic for fact in facts}
    if "supplier" not in found:
        facts.append(Fact("supplier", f"{name}에 납품하는 회사는 저장된 것이 없어요."))
    if "customer" not in found:
        facts.append(Fact("customer", f"{particle(name, '이', '가')} 납품하는 회사는 저장된 것이 없어요."))
    return facts


def _contract_facts(name: str, code: str, relations: dict[str, Any], names: dict[str, str]) -> list[Fact]:
    if relations["contracts"] is None:
        return [Fact("contract", f"{name}의 계약은 아직 몰라요.")]
    facts = []
    for contract in relations["contracts"]:
        if contract["content"]:
            seller, buyer = names.get(contract["from"], contract["from"]), names.get(contract["to"], contract["to"])
            text = f"{particle(seller, '과', '와')} {buyer} 사이에 '{contract['content']}' 계약이 살아 있어요.{_since(contract)}"
            facts.append(Fact("contract", text, buyer if contract["from"] == code else seller))
    return facts or [Fact("contract", "살아 있는 계약은 저장된 것이 없어요.")]


def _together_facts(name: str, code: str, relations: dict[str, Any], names: dict[str, str]) -> list[Fact]:
    facts, moved = [], relations["co_movement"] or {"pairs": []}
    for pair in moved["pairs"]:
        hits, days = len(pair["hit_days"]), len(pair["hit_days"]) + len(pair["miss_days"])
        if days:
            partner = names.get(pair["to"] if pair["from"] == code else pair["from"], "")
            text = f"최근 {moved['window_days']}거래일에서 {particle(name, '이', '가')} 3% 이상 오른 {days}일 가운데 {hits}일은 {partner}도 시장 평균보다 더 올랐어요."
            facts.append(Fact("together", text, partner))
    return facts or [Fact("together", f"{particle(name, '과', '와')} 함께 움직인 기록은 저장된 것이 없어요.")]


def _names(relations: dict[str, Any] | None) -> dict[str, str]:
    return {node["code"]: node["name"] for node in relations["nodes"]} if relations else {}


def _since(row: dict[str, Any]) -> str:
    if not row.get("since"):
        return ""
    day = date.fromisoformat(row["since"])
    return f" {day.year}년 {day_text(day)}에 처음 알려졌어요."
