"""백테스트 결과를 말로 옮긴다. 모두 거래 기록에서 센 숫자이고, 앞날을 짐작하거나 권하는 말은 하지 않는다.

한 줄 요약은 이익 거래와 손실 거래가 가장 다르게 갈리는 사실 하나를 고른다. 거래가 적거나 뚜렷하게 갈리는 것이 없으면
센 숫자만 말한다. 함께 있었던 일일 뿐 그것 때문에 벌거나 잃었다는 뜻은 아니다.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import time
from statistics import mean

from ..contracts import MarketName
from ..market import rules
from .account import Trade
from .tape import US
from .views import NameOf, day_words, percent_words

MarketOf = Callable[[str], MarketName]

ENOUGH = 3  # 한쪽 거래가 이보다 적으면 치우쳤다고 말하지 않는다
MOST = 2 / 3  # 한쪽 거래의 이만큼이 그랬고
GAP = 1 / 4  # 다른 쪽보다 비율이 이만큼 높아야 한다
FAR_UP = 0.05
HOW_SOLD = {"take_profit": "익절", "stop_loss": "손절", "max_hold": "보유 시간이 지나서", "sell": "매도 조건"}


@dataclass(frozen=True, slots=True)
class Fact:
    """거래마다 그랬는지 아닌지로 나눌 수 있는, 살 때 이미 알 수 있던 사실."""

    text: str
    holds: Callable[[Trade], bool]


def describe(trades: Sequence[Trade], name_of: NameOf, market_of: MarketOf) -> tuple[str, list[str]]:
    """끝난 거래의 (한 줄 요약, 근거). 거래가 하나도 없으면 빈 글자와 빈 목록."""
    if not trades:
        return "", []
    wins, losses = [t for t in trades if t.pnl > 0], [t for t in trades if t.pnl < 0]
    line, facts = _lopsided(wins, losses, _facts(trades, name_of, market_of)) or (_count(trades, wins, losses), [])
    sold = Counter(t.exit for t in trades)
    facts.append("판 방법은 " + ", ".join(f"{HOW_SOLD[how]} {n}번" for how, n in sold.most_common()) + "이에요.")
    if len(trades) > 1:
        best, worst = max(trades, key=_return), min(trades, key=_return)
        facts.append(f"가장 좋았던 거래는 {_label(best, name_of)}, 가장 나빴던 거래는 {_label(worst, name_of)}예요.")
    minutes = mean((t.sell_t - t.buy_t) / US / 60 for t in trades if t.sell_t is not None)
    facts.append(f"한 번 사면 평균 {_long(minutes)} 동안 갖고 있었어요.")
    return line, facts


def _facts(trades: Sequence[Trade], name_of: NameOf, market_of: MarketOf) -> list[Fact]:
    markets = {market_of(t.symbol) for t in trades}
    market = {"KOSPI": "코스피가", "KOSDAQ": "코스닥이"}[markets.pop()] if len(markets) == 1 else "그 종목이 속한 시장이"
    facts = [
        Fact(f"{market} 전날보다 내린 때에 샀어요", lambda t: (t.market_buy or 0) < 0),
        Fact(f"{market} 전날보다 오른 때에 샀어요", lambda t: (t.market_buy or 0) > 0),
        Fact(f"전날 종가보다 {FAR_UP:.0%} 넘게 오른 값에 샀어요", _far_up),
        Fact("장이 열리고 30분 안에 샀어요", lambda t: rules.kst(t.buy_t / US).time() < time(9, 30)),
        Fact("14시가 지나서 샀어요", lambda t: rules.kst(t.buy_t / US).time() >= time(14, 0)),
    ]
    symbols = sorted({t.symbol for t in trades})
    if len(symbols) > 1:
        facts += [Fact(f"{name_of(s)} 거래였어요", lambda t, s=s: t.symbol == s) for s in symbols]
    return facts


def _far_up(t: Trade) -> bool:
    return bool(t.prev_close) and t.paid / t.bought > t.prev_close * (1 + FAR_UP)


def _lopsided(wins: list[Trade], losses: list[Trade], facts: list[Fact]) -> tuple[str, list[str]] | None:
    """한쪽에서만 유난히 많았던 사실. 여럿이면 두 쪽의 비율이 가장 많이 벌어진 것, 같으면 손실 쪽과 앞에 적은 사실이 먼저다."""
    found = None
    widest = GAP
    for name, group, other_name, others in (("손실", losses, "이익", wins), ("이익", wins, "손실", losses)):
        if len(group) < ENOUGH or not others:
            continue
        for fact in facts:
            yes, elsewhere = sum(map(fact.holds, group)), sum(map(fact.holds, others))
            gap = yes / len(group) - elsewhere / len(others)
            if yes / len(group) >= MOST and gap >= widest and (found is None or gap > widest):
                widest = gap
                line = (f"{name} 거래 {len(group)}번은 모두 {fact.text}." if yes == len(group) else
                        f"{name} 거래 {len(group)}번 가운데 {yes}번은 {fact.text}.")
                found = line, [f"{other_name} 거래 {len(others)}번 가운데 그런 거래는 {elsewhere}번이에요."]
    return found


def _count(trades: Sequence[Trade], wins: list[Trade], losses: list[Trade]) -> str:
    total = sum(t.pnl for t in trades)
    result = f"{abs(total):,}원을 {'벌었어요' if total > 0 else '잃었어요'}" if total else "본전이에요"
    if wins and losses:
        split = f"{len(wins)}번 벌고 {len(losses)}번 잃었어요"
    else:
        split = ("모두 " if len(trades) > 1 else "") + ("벌었어요" if wins else "잃었어요" if losses else "본전이었어요")
    return f"{len(trades)}번 사고팔아 {split}. 수수료와 세금까지 빼면 {result}."


def _return(t: Trade) -> float:
    return t.pnl / (t.paid + t.buy_costs)


def _label(t: Trade, name_of: NameOf) -> str:
    return f"{day_words(rules.kst(t.buy_t / US))} {name_of(t.symbol)} {percent_words(100 * _return(t))}"


def _long(minutes: float) -> str:
    if minutes < 1:
        return "1분 미만"
    hours, rest = divmod(round(minutes), 60)
    return f"{hours}시간 {rest}분" if hours and rest else f"{hours}시간" if hours else f"{rest}분"
