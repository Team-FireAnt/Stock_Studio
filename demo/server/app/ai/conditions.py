"""조각 몇 개로 조건 하나를 만든다.

    거래량이 / 평소의 / 3배를 / 넘으면   →  @volume > sma(@volume[1], 20) * 3
    3% / 이상 / 오르고                  →  @change_from_prev_close_pct >= 3%
    20봉 평균 / 아래로 / 내려가면         →  crosses_below(@close, sma(@close, 20))
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from .amounts import Amount, plain
from .phrasebook import CHANGE, CLOSE, RETURN, VOLUME, Line

USUAL_BARS = 20  # "평소"는 직전 20봉의 평균이다. docs/alchemy.md 의 예와 같다
SURGE = Decimal(3)  # "급증"이라고만 했을 때의 배수
JUMP = Decimal(3)  # "급등", "급락"이라고만 했을 때의 비율(%)

_UP = ("오름", "급등", "넘음", "늘어남", "급증", "큼")
_DOWN = ("내림", "급락", "깨짐", "줄어듦", "작음")
_TURNS = {"양전": ("above", ">"), "음전": ("below", "<")}  # 전날보다 오른 쪽이나 내린 쪽으로 넘어가는 순간
_MOVES = ("오름", "급등", "내림", "급락", "넘음", "깨짐")  # 값을 지나쳐 가는 움직임. 가격이면 "넘어서는 순간"으로 읽는다
REACHES = "<=>"  # "7만 원이 되면". 오를 때인지 내릴 때인지는 지금 가격을 아는 work.ready 가 정한다
# "닿으면"의 방향이 정해진 값
_EDGES = {"@upper_limit_price": ">=", "@lower_limit_price": "<=", "@day_high[1]": ">=", "@day_low[1]": "<="}


class Unclear(Exception):
    """이 말로는 조건을 만들 수 없다. 글자는 사용자에게 보여 줄 까닭이고, 따로 할 말이 없으면 비어 있다."""


@dataclass(slots=True)
class Clause:
    """동사를 만나기 전까지 모은 말."""

    lines: list[Line] = field(default_factory=list)  # 거래량, 20봉 평균처럼 재는 것
    amounts: list[Amount] = field(default_factory=list)
    period: Amount | None = None  # "10분 동안"
    base: str = ""  # phrasebook.BASES 의 값이나 "전보다"
    base_bars: int = USUAL_BARS
    compare: str = ""  # >= <= > < 위 아래
    cap: tuple[str, Amount] | None = None  # "3% 이상 5% 이하"의 "5% 이하"
    vague: bool = False  # "많이", "크게"
    many: int = 1  # "3종목 이상이"
    back: tuple[int, int] | None = None  # "떨어졌다가 올라오면"처럼 되돌아오는 움직임. 되돌아오기 전에 말한 lines 와 amounts 의 수다
    toward: bool = False  # "7만 원으로", "1%보다"처럼 값이 움직인 폭이 아니라 닿거나 견줄 값인지
    again: bool = False  # "다시 1% 밑으로"
    pierced: bool = False  # "30을 뚫고 올라오면"처럼 그 값을 지나가는 순간을 말했는지
    broken: bool = False  # "깨면", "깨지면"이라고 말했는지. 평균이나 저가는 아래로 깨지고, 고가는 위로 깬다
    stays: bool = False  # "30 아래로 떨어져 있으면"처럼 지나가는 순간이 아니라 그런 상태를 말했는지
    upward: bool = False  # "-2%를 회복하면"처럼 올라가는 쪽이 분명한지
    waited: Any = None  # "사고 30분 안에 1% 안 오르면"의 앞부분: 산 지 30분이 지났는지 보는 조건
    selling: bool = False  # 종목을 말하지 않은 파는 조건인지. 그러면 산 가격에서 움직인 폭이다
    exit: str = ""  # "2% 넘으면 손절해 줘"처럼 다음에 할 일이 정해진 파는 규칙이면 그 이름. 손절이면 쪽을 말하지 않은 폭은 내린 폭이다
    unsized: bool = False  # "이평선", "최고가"처럼 몇 봉의 것인지 말하지 않은 값이 있는지

    def take(self, *units: str) -> Amount | None:
        """이 단위의 값을 하나 꺼낸다."""
        found = next((a for a in self.amounts if a.unit in units), None)
        if found:
            self.amounts.remove(found)
        return found


@dataclass(frozen=True, slots=True)
class Built:
    code: str
    move: Decimal | None = None
    vague: str = ""
    bought: str = ""  # 기준을 말하지 않은 움직임을 산 가격에서 잰 식. 파는 규칙에서 쓴다
    note: str = ""
    fell: bool = False  # 내린 폭을 말했는지. "3% 떨어지면"의 3은 식에서 -3%가 된다


def build(clause: Clause, verb: str) -> Built:
    """조건의 식. 쓴 값은 clause 에서 꺼내므로, 남은 값은 이 조건에 쓰이지 않은 것이다."""
    if verb in ("감", "닿음"):  # "30 아래로 가면", "7만 원 밑으로 오면"
        verb = {"위": "오름", "아래": "내림"}.get(clause.compare, "닿음")
    if clause.broken and not clause.selling and clause.compare != "아래" and clause.lines and clause.lines[-1].code.startswith(("@day_high", "highest(")):
        verb = "넘음"  # "고가를 깨면 사 줘". "직전 고점이 깨지면 손절"은 그 아래로 내려올 때다
    if clause.cap and _sorted(clause) < 0:  # "-1%에서 -2% 사이로 떨어지면"은 그 사이에 있을 때다
        verb = "이음"
    built = _build(clause, verb)
    if any(line.code not in built.code for line in clause.lines if line not in (CLOSE, CHANGE)):
        raise Unclear("말한 값을 한 조건에 모두 담지 못했어요. 조건을 하나씩 나누어 말해 주세요.")
    if clause.period and _bars(clause.period) not in built.code:
        raise Unclear(f"'{plain(clause.period.value)}{clause.period.unit} 동안'은 '10분 동안 2% 오르면'이나 "
                      "'30분 동안 거래량이 10만 주를 넘으면'처럼 쓸 수 있어요.")
    if clause.cap is None:
        return built
    sign, end = clause.cap
    if not _COMPARED.search(built.code) or end.unit not in ("%", "원", ""):
        raise Unclear("범위는 비율과 가격에만 쓸 수 있어요.")
    if built.fell:  # "3% 이상 5% 이하로 떨어지면"
        sign, end = _MIRRORED[sign], Amount(-end.value, end.unit)

    def within(code: str) -> str:
        return f"{code} and {_COMPARED.split(code)[0]} {sign} {end.code}"

    return Built(within(built.code), bought=built.bought and within(built.bought))


def _sorted(clause: Clause) -> Decimal:
    """범위의 두 값을 작은 것부터 놓고 그 작은 값을 준다. "-1%에서 -2% 사이"나 "3%에서 1% 사이"처럼 큰 쪽부터 말하기도 한다."""
    sign, end = clause.cap
    start = next((a for a in reversed(clause.amounts) if a.unit == end.unit), end)
    if end.value < start.value:
        clause.amounts[clause.amounts.index(start)] = end
        clause.compare, clause.cap = _MIRRORED[sign], (_MIRRORED[clause.compare], start)
    return min(start.value, end.value)


def _bars(period: Amount) -> str:
    """기간을 봉 수로 바꿀 자리."""
    return f"<{plain(period.value)}{period.unit}>"


_COMPARED = re.compile(" [<>]=? ")
_CONFUSED = "오르는지 내리는지가 서로 맞지 않아요."
_TURNED_BACK = ("올랐다가 떨어지거나 떨어졌다가 오르는 폭을 재는 조건은 아직 없어요. "
                "'10분 전보다 1% 오르면'이나 '20봉 평균을 넘어서면'처럼 말해 주세요.")


def _turn(clause: Clause, verb: str) -> None:
    """ "시가 밑으로 갔다가 다시 시가를 넘으면"은 시가를 넘는 순간이고, "오늘 저점을 찍고 2% 오르면"은 저점보다 2% 높을 때다.

    갔던 곳과 다른 곳으로 돌아오거나, 가는 폭까지 말한 움직임은 조건 하나로 쓸 수 없다.
    """
    lines, amounts = clause.back
    gone, came = clause.lines[:lines], [line for line in clause.lines[lines:] if line != CLOSE]
    far = clause.amounts[amounts:]
    if [a.unit for a in far] == ["%"] and not clause.amounts[:amounts] and _bounces(gone, verb) and set(came) <= set(gone):
        clause.lines, clause.back = gone, None
        return
    if any(line not in gone for line in came) or any(amount not in clause.amounts[:amounts] for amount in far):
        raise Unclear(_TURNED_BACK)
    clause.lines, clause.amounts = gone, clause.amounts[:amounts]
    if any(a.unit == "%" for a in clause.amounts) and (not gone or gone[0].unit == "가격"):  # "시가보다 1% 떨어졌다가"
        raise Unclear(_TURNED_BACK)


def _bounces(gone: list[Line], verb: str) -> bool:
    """찍고 돌아서는 폭을 그곳에서 재면 되는지. 저점에서 오르거나 고점에서 내리는 것은 그렇다. 평균이나 상한가는 찍지 않았어도 그만큼 떨어져 있을 수 있다."""
    if len(gone) != 1:
        return False
    low, high = (gone[0].code.startswith((f"@day_{end}[", f"{pick}(")) for end, pick in (("low", "lowest"), ("high", "highest")))
    return low and verb in ("오름", "급등") or high and verb in ("내림", "급락") or gone[0].code == "@day_open" and verb in _MOVES


def _build(clause: Clause, verb: str) -> Built:
    if clause.back:
        _turn(clause, verb)
    topic = clause.lines[0] if clause.lines else None
    little = verb == "오름" and clause.compare in ("<", "<=") and topic in (None, CHANGE)  # "1% 미만으로 올랐을 때"
    if verb == "오름" and clause.compare in ("<", "<=", "아래") and not little or verb == "내림" and clause.compare == "위":
        raise Unclear(_CONFUSED)
    if topic is None or topic.unit in ("수량", "금액"):
        if many := clause.take("배"):
            return _times(clause, topic or VOLUME, many.value, verb)
        if topic:
            return _volume(clause, topic, verb)
    if [line.unit for line in clause.lines] == ["가격", "가격"] and (rate := clause.take("%")):  # 종가가 VWAP보다 1% 낮으면
        return _apart(*clause.lines, rate.value, clause, verb)
    if topic in (None, CHANGE, RETURN, CLOSE) and (rate := clause.take("%")):
        if little:
            return Built(f"{_moved(clause, topic)} > 0% and {_moved(clause, topic)} {clause.compare} {rate.code}")
        return _change(clause, topic, rate, verb)
    if topic and topic.unit in ("숫자", "비율"):
        level = clause.take("", "%")
        if level is None:
            raise Unclear(f"{topic.name}이 얼마일 때인지 알려 주세요.")
        value = plain(level.value) + ("%" if topic.unit == "비율" else "")
        through = verb == "넘음" and (clause.again or clause.pierced)  # "30을 다시 뚫고 올라오면"
        moves = (through or verb in ("오름", "내림", "깨짐")) and clause.compare in ("", "위", "아래")
        return _against(topic, value, clause, verb, crossing=clause.back is not None or moves)
    if topic and len(clause.lines) == 1 and (rate := clause.take("%")):  # 20봉 평균보다 3% 높으면
        return _apart(CLOSE, topic, rate.value, clause, verb)
    if topic is None and verb == "급증" and not clause.amounts:  # "음봉에서 터진 건"
        return _volume(clause, VOLUME, verb)
    if clause.base == "직전 봉":
        return _against(CLOSE, "@close[1]", clause, verb, crossing=False)
    if topic not in (None, CLOSE) or len(clause.lines) > 1 or any(a.unit == "원" for a in clause.amounts):
        return _price(clause, verb)
    return _simply(clause, verb)


_FLIPPED = {">=": "<", "<=": ">", ">": "<=", "<": ">="}
_MIRRORED = {">=": "<=", "<=": ">=", ">": "<", "<": ">"}


def opposite(code: str) -> str:
    """조건의 반대. 견주는 식 하나면 부등호를 뒤집고, 아니면 not 을 붙인다.

    "넘어서는 순간"의 반대는 거의 언제나 참이라 쓸모가 없다. "7만 원을 넘으면 사지 마"는 7만 원 이하일 때만 사라는 말로 읽는다.
    """
    if " and " in code:
        return f"not ({code})"
    if crossing := re.fullmatch(r"crosses_(above|below)\((.+)\)", code):
        left, right = arguments(crossing[2])
        return f"{left} {'<=' if crossing[1] == 'above' else '>='} {right}"
    signs = [word for word in code.split(" ") if word in _FLIPPED]
    if len(signs) == 1:
        return " ".join(_FLIPPED.get(word, word) for word in code.split(" "))
    return code.removeprefix("not ") if code.startswith("not ") else f"not {code}"


def arguments(inside: str) -> list[str]:
    """괄호 안의 글자를 바깥 쉼표에서 나눈다: "sma(@close, 5), @vwap" → sma(@close, 5) 와 @vwap."""
    depth, parts = 0, [""]
    for letter in inside:
        depth += (letter == "(") - (letter == ")")
        if letter == "," and not depth:
            parts.append("")
        else:
            parts[-1] += letter
    return [part.strip() for part in parts]


def _operator(clause: Clause, verb: str) -> str | None:
    """>=, <=, >, <. 어느 쪽인지 알 수 없으면 None."""
    known = {"위": ">", "아래": "<"}.get(clause.compare, clause.compare)
    return known or (">" if verb in _UP else "<" if verb in _DOWN else None)


def _times(clause: Clause, line: Line, many: Decimal, verb: str) -> Built:
    """평소의 몇 배인지. 거래대금의 평균은 sma 로 낼 수 없어 ema 를 쓴다."""
    if clause.base == "전날":
        raise Unclear("전날 거래량과는 견줄 수 없어요. '평소의 3배'처럼 말하면 직전 20봉의 평균과 견줘요.")
    operator = _operator(clause, verb) or (">=" if verb in ("닿음", "일어남", "이음") else None)
    if operator is None:
        raise Unclear
    average = "sma" if line.unit == "수량" else "ema"
    usual = f"{line.code}[1]" if clause.base == "직전 봉" else f"{average}({line.code}[1], {clause.base_bars})"
    return Built(f"{line.code} {operator} {usual}" + (f" * {plain(many)}" if many != 1 else ""))


def _volume(clause: Clause, line: Line, verb: str) -> Built:
    if level := clause.take("주", "원"):
        operator = _operator(clause, verb) or (">=" if verb in ("닿음", "이음") else None)
        if operator is None:
            raise Unclear
        if clause.period and line == VOLUME:  # 봉마다의 거래량을 더하는 함수가 없어서 평균에 봉 수를 곱한다
            bars, spoken = _bars(clause.period), plain(clause.period.value) + clause.period.unit
            return Built(f"sma({line.code}, {bars}) * {bars} {operator} {level.code}",
                         note=f"{spoken} 동안의 거래량은 그동안의 평균 거래량에 봉 수를 곱해서 구해요.")
        return Built(f"{line.code} {operator} {level.code}")
    if verb == "급증" or verb == "늘어남" and clause.vague:
        return Built(_times(clause, line, SURGE, "급증").code, vague="급증")
    if verb == "일어남":
        raise Unclear(f"{line.name}이 얼마나 되어야 하는지 알려 주세요. '평소의 3배'처럼요.")
    return _times(clause, line, Decimal(1), verb)  # "거래량이 평소보다 많으면"


def _change(clause: Clause, topic: Line | None, given: Amount, verb: str) -> Built:
    """몇 % 오르거나 내렸는지. "3% 이상 떨어지면"의 3은 떨어진 폭이고, "수익률이 -2% 이하면"의 -2는 견줄 값이다."""
    if clause.back:  # "수익률이 3%를 넘었다가 내려오면"
        raise Unclear(_TURNED_BACK)
    if verb == "일어남" and topic:  # "수익이 3% 나면"
        verb = "이음"
    if verb not in (*_UP, *_DOWN, "이음", "닿음"):
        raise Unclear
    rate, unsaid = given.value, clause.base in ("", "산 가격") and clause.period is None and topic != CHANGE
    if rate < 0 and verb in ("오름", "급등") and not clause.compare:
        raise Unclear(_CONFUSED)
    back = clause.again and clause.compare in ("위", "아래")  # "다시 1% 밑으로 떨어지면"은 등락률이 1%보다 낮아졌을 때다
    low = verb in ("내림", "급락") and clause.compare in ("<", "아래")
    if low and unsaid and not (clause.base or topic or given.signed or back or clause.selling):
        said = plain(rate)
        raise Unclear(f"{said}% 넘게 떨어졌을 때인지, 등락률이 {said}%보다 낮을 때인지 몰라요. "
                      f"'{said}% 넘게 떨어지면'이나 '등락률이 {said}%보다 낮으면'처럼 말해 주세요.")
    compared = clause.toward and verb in ("큼", "작음")  # "1%보다 낮으면"
    fell = verb in ("내림", "급락") and clause.compare in (">", ">=") and rate > 0  # "등락률이 3% 이상 떨어지면"
    told = topic in (CHANGE, RETURN) and (clause.compare or verb not in _MOVES) and not fell  # "수익률이 3% 이상이면"
    value = rate < 0 or given.signed or back or compared or told or verb in ("이음", "닿음")  # 견줄 값
    if value:
        # "-2% 넘으면 손절"은 2%보다 더 내린 것이다. -2%보다 높을 때로 읽으면 덜 잃었을 때 판다
        past = rate < 0 and not clause.upward and not clause.cap and (
            verb == "넘음" and not clause.compare or clause.selling and clause.compare in (">", ">="))
        lower = past or verb in ("내림", "급락") or clause.compare in ("<", "<=", "아래") or not clause.compare and (
            verb in _DOWN or rate < 0 and verb not in _UP)
    else:
        lower = verb in _DOWN
        rate = -rate if lower else rate
    strict = clause.compare in (">", "<", "위", "아래") or not clause.compare and verb in ("넘음", "큼", "작음", "깨짐")
    than = f"{'<' if lower else '>'}{'' if strict else '='} {plain(rate)}%"
    code, move, bought = f"{_moved(clause, topic)} {than}", rate if unsaid and lower == (rate < 0) else None, f"{RETURN.code} {than}" if unsaid else ""
    if clause.exit == "stop_loss" and unsaid and topic is None and rate > 0 and verb in ("넘음", "이음", "닿음", "큼"):  # "2% 넘으면 손절해 줘"의 2%는 잃은 폭이다
        move, bought = -rate, f"{RETURN.code} <{'' if strict else '='} -{plain(rate)}%"
        code = bought if clause.base else code
    return Built(code, move=move, bought=bought, fell=lower and not value)


def _moved(clause: Clause, topic: Line | None) -> str:
    """무엇에 견준 비율인지."""
    if topic == RETURN or clause.base == "산 가격":
        return RETURN.code
    if clause.base == "시가":
        return "(@close - @day_open) / @day_open"
    if clause.base == "직전 봉":
        return "(@close - @close[1]) / @close[1]"
    if clause.period:
        ago = f"@close[{_bars(clause.period)}]"
        return f"(@close - {ago}) / {ago}"
    return CHANGE.code


def _apart(line: Line, base: Line, rate: Decimal, clause: Clause, verb: str) -> Built:
    """line 이 base 에서 몇 % 떨어져 있는지."""
    below = verb in _DOWN or clause.compare == "아래"
    if not below and verb not in _UP and clause.compare != "위":
        raise Unclear
    level = base.code if base.code.count("(") <= 1 else f"({base.code})"
    return Built(f"({line.code} - {level}) / {level} " + (f"<= -{plain(rate)}%" if below else f">= {plain(rate)}%"), fell=below)


def _price(clause: Clause, verb: str) -> Built:
    """가격끼리, 또는 가격과 정해진 금액을 견준다."""
    given = clause.lines
    lines = given if len(given) > 1 or given and given[0] == CLOSE else [CLOSE, *given]
    level = clause.take("원")
    if level and (gap := _gap(clause, level, verb)):
        return gap
    if len(lines) < 2 and level is None or any(line.unit != "가격" for line in lines[:2]):
        raise Unclear
    right = level.code if level else lines[1].code
    if verb in ("닿음", "일어남") or verb == "이음" and not clause.compare:
        side = _EDGES.get(right) or (">=" if right.startswith("highest") or "+ stdev" in right else
                                     "<=" if right.startswith("lowest") or "- stdev" in right else
                                     REACHES if level else None)
        if side is None:
            raise Unclear("위에서 닿는지 아래에서 닿는지 몰라요. '넘으면'이나 '아래로 내려가면'처럼 말해 주세요.")
        return Built(f"{lines[0].code} {side} {right}")
    reaching = level is not None and not clause.compare and not clause.back and verb in ("오름", "내림")  # "7만 원으로 떨어지면"
    crossing = verb in _MOVES and clause.compare not in (">=", "<=") and not reaching
    return _against(lines[0], right, clause, verb, crossing=crossing, inclusive=reaching)


_FROM = {"전날": "@prev_day_close", "시가": "@day_open", "직전 봉": "@close[1]", "산 가격": "position(@).avg_price"}


def _gap(clause: Clause, won: Amount, verb: str) -> Built | None:
    """ "5천 원 오르면", "산 가격보다 3천 원 떨어지면"처럼 얼마나 움직였는지. "7만 원으로 오르면"이나 "7만 원을 넘으면"은 가격이라서 None."""
    lines = [line.code for line in clause.lines if line != CLOSE]
    base = lines[0] if lines else _FROM.get(clause.base) or (clause.period and f"@close[{_bars(clause.period)}]")
    if base is None and (verb not in ("오름", "급등", "내림", "급락") or clause.toward or clause.compare in ("위", "아래")):
        return None
    lower = verb in _DOWN or clause.compare == "아래"
    if clause.back or clause.cap or clause.compare == "<" or not lower and verb not in _UP and clause.compare != "위":
        raise Unclear
    strict = clause.compare in (">", "위", "아래") or not clause.compare and verb in ("넘음", "큼", "작음", "깨짐")
    than = f"{'<' if lower else '>'}{'' if strict else '='} {'-' if lower else ''}{won.code}"
    start = base or _FROM["전날"]
    return Built(f"@close - {f'({start})' if ' ' in start and '+' in start or ' - ' in start else start} {than}",
                 bought="" if base else f"@close - {_FROM['산 가격']} {than}")


def _against(line: Line, right: str, clause: Clause, verb: str, *, crossing: bool, inclusive: bool = False) -> Built:
    operator = _operator(clause, verb)
    if operator is None:
        raise Unclear
    if crossing and not clause.stays:
        return Built(f"crosses_{'above' if operator[0] == '>' else 'below'}({line.code}, {right})")
    return Built(f"{line.code} {operator}{'=' if inclusive and len(operator) == 1 else ''} {right}")


def _simply(clause: Clause, verb: str) -> Built:
    """숫자 없이 "오르면", "급등하면"이라고만 했다."""
    if turn := _TURNS.get(verb):  # "플러스로 돌아서면"
        side, sign = turn
        moved = _moved(clause, None)
        return Built(f"{moved} {sign} 0%" if moved == RETURN.code else f"crosses_{side}({moved}, 0%)")
    if verb not in ("오름", "급등", "내림", "급락", "큼", "작음"):
        raise Unclear
    if clause.back:  # "확 올랐다가 좀 빠지면"
        raise Unclear(_TURNED_BACK)
    down = verb in _DOWN
    if verb in ("급등", "급락") or clause.vague:
        return Built(f"{_moved(clause, None)} {'<= -' if down else '>= '}{JUMP}%", vague="급락" if down else "급등")
    than = f"{'<' if down else '>'} 0%"
    if clause.base:
        return Built(f"{_moved(clause, None)} {than}")
    return Built(f"{_moved(clause, None)} {than}", vague="내림" if down else "오름", bought=f"{RETURN.code} {than}")
