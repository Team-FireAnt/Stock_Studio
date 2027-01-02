"""정해 둔 말만 알아듣고 Alchemy 코드를 고친다. AI가 연결되지 않았을 때 쓴다.

한 문장을 "언제"(조건)와 "무엇을"(할 일)로 나눠 읽는다. 뜻을 모르는 낱말이 하나라도 남으면
짐작하지 않고 고치지 않는다. 빠진 값(몇 주, 손절)도 정해 주지 않고 되묻는다(Alchemy 명세 10.10).
말을 더 알아듣게 하려면 _CONDITIONS나 _ACTIONS, _LINES에 한 줄을 더한다.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

from app import config
from app.assistant import editing

_BARS_MAX = config.WARMUP_CAP  # 이보다 긴 평균은 앞에 넣어 줄 봉이 모자란다
_SHARES_MAX = 10_000  # 한 주문의 상한(Alchemy 명세 3.7)
_STOP_LOSS_MAX = 30

_LEFT_TO_TELL = "알려 주시면 이어서 만들게요."  # 되물었다는 표시로도 쓴다
_EXAMPLES = "'20봉 최고가를 넘으면 10주 사 줘', '거래량이 평소의 3배를 넘으면 표시해 줘', '3% 떨어지면 팔아 줘'"


@dataclass(frozen=True)
class Said:
    is_user: bool
    text: str


@dataclass(frozen=True)
class Change:
    reply: str
    source: str | None = None  # 고친 코드. 고치지 않았으면 None
    is_understood: bool = True  # 못 알아들었으면 False


class _Reply(Exception):
    """코드를 고치지 않고 이 말로 답한다."""

    def __init__(self, text: str, *, is_understood: bool = True) -> None:
        super().__init__(text)
        self.is_understood = is_understood


def convert(talk: Sequence[Said], source: str) -> Change:
    """마지막 말을 코드로 옮긴다. 결과가 검사를 통과하는지는 부르는 쪽이 본다."""
    try:
        return _apply(_read(_with_answer(talk), editing.minutes(source)), source)
    except _Reply as reply:
        return Change(str(reply), is_understood=reply.is_understood)
    except editing.CannotEdit:
        return Change("코드에서 on candle(1m) { … } 부분을 찾지 못해서 고치지 못했으니, 그 줄을 먼저 되살려 주세요.")


# --- 낱말 ---

_NUMBER = r"\d[\d,]*(?:\.\d+)?"
_PCT = rf"(?P<pct>{_NUMBER})%"
_WON = rf"(?P<won>(?:{_NUMBER}(?:억|천만|백만|십만|만|천)? ?)+원)"
_WON_UNITS = {"억": 100_000_000, "천만": 10_000_000, "백만": 1_000_000, "십만": 100_000, "만": 10_000, "천": 1_000, "": 1}
_COUNTS = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9, "열": 10, "스무": 20}
_COLORS = {
    "빨간": "빨강", "빨강": "빨강", "붉은": "빨강", "주황": "주황", "오렌지": "주황", "노란": "노랑", "노랑": "노랑", "초록": "초록", "녹": "초록",
    "파란": "파랑", "파랑": "파랑", "푸른": "파랑", "보라": "보라", "회": "회색", "검은": "검정", "검정": "검정", "까만": "검정",
}  # fmt: skip
_NO_COLORS = ("분홍", "핑크", "갈", "하늘", "남", "흰", "하얀", "연두")
_COLOR = rf"(?:(?P<color>{'|'.join([*_COLORS, *_NO_COLORS])})(?:색|빛)?(?: ?(?:점|선|동그라미|표식))?(?:으로|로|의|을|를)? ?)"
_CODE_COLOR = {
    "빨강": "red", "주황": "orange", "노랑": "yellow", "초록": "green",
    "파랑": "blue", "보라": "purple", "회색": "gray", "검정": "black",
}
_SHOWN_COLOR = {"빨강": "빨간", "노랑": "노란", "파랑": "파란", "검정": "검은"}

_BARS = r"(?:(?:바로 )?(?:앞|지난|최근|직전)(?:의)? ?)?(?P<n>\d[\d,]*)(?P<unit>봉|분봉|분|거래일|일|주일|주|개월|달|년)(?: ?(?:간|동안|짜리))?(?:의)? ?"
_AVERAGE = r"(?:(?:이동 ?)?평균(?: ?선| ?가격| ?값|가)?|이평선?)"
_PRICE_WORD = r"(?:(?:가격|종가|주가|현재가)(?:이|가|은|는)? ?)?"
# 뜻이 "넘는 순간"인 말과 "높은 동안"인 말을 가른다(Alchemy 명세 10.10).
_RISES = r"(?:(?:위로|이상으로) ?)?(?:넘|돌파|뚫|상회|올라|오르)[가-힣]*"
_FALLS = r"(?:(?:아래로|밑으로|이하로) ?)?(?:깨|무너|이탈|하회|뚫|내려|내리|떨어)[가-힣]*"
_IS_ABOVE = r"초과[가-힣]*|이상(?!으로)[가-힣]*|높[가-힣]*|위(?:에 ?있|이|면|일|인)[가-힣]*"
_IS_BELOW = r"미만[가-힣]*|이하(?!로)[가-힣]*|낮[가-힣]*|(?:아래|밑)(?:에 ?있|이|면|일|인)[가-힣]*"
_VERB = rf"(?:(?P<is_above>{_IS_ABOVE})|(?P<is_below>{_IS_BELOW})|(?P<rises>{_RISES})|(?P<falls>{_FALLS}))"
_PLEASE = r"(?: ?(?:줘|주세요|주라|줄래요?|주면|달라|봐|좋겠어|돼))*요?"

# 붙어 있어도 뜻이 달라지지 않는 말
_HARMLESS = re.compile(
    r"차트(?:에|에도|에서|위에)?|화면에|구간(?:을|에|마다)?|곳(?:을|에|마다)?|부분(?:을|에|마다)?|자리(?:를|에|마다)?|봉(?:을|에|마다)?|때(?:마다|에|는|면)?|그때(?:마다)?|순간(?:에|마다)?"
    r"|그러면|그럼|그리고|또|또한|이거나|거나|또는|이고|이면|이면서|가격(?:이|을)?|주가(?:가|를)?|종가(?:가|를)?|현재가(?:가|를)?|이|그|저|종목(?:을|이)?|주식(?:을|이)?|좀|한번|바로|자동으로|이제|앞으로|지금부터"
    r"|을|를|가|은|는|에|로|으로|의|도|요|만|씩|해|하고|줘|주세요|부탁해|부탁해요|부탁드려요|고마워|고마워요|감사합니다|응|네|좋아"
)
_NOT = re.compile(r"않|말고|말아|마라|지 ?마(?: |$)|(?<![가-힣])[못안] |아니|없|(?:져|해|어|아|깨|라)도(?: |$)")


def _tidy(text: str) -> str:
    """전각 글자, 띄어쓰기, "3 퍼센트", "두 배"를 한 모양으로 맞춘다."""
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(rf"(?<![가-힣])({'|'.join(_COUNTS)}) ?(?=(?:배|봉|주)(?:[를가의로이만씩 ]|$))", lambda found: str(_COUNTS[found[1]]), text)
    text = re.sub(r"(?<=\d) ?(?:퍼센트|프로|퍼(?![가-힣]))", "%", text)
    text = re.sub(r"(?<=\d) +(?=봉|배|주|원|%|만|천|억)|(?<=[만천억]) +(?=원)", "", text)
    # "손절은 2%로 바꿔 줘"와 "2%에 손절해 줘"는 "2% 떨어지면 팔아 줘"와 같은 말이다.
    for word, moved in (("손절", "떨어지면"), ("익절", "오르면")):
        text = re.sub(rf"{word}(?:선|가)?(?:은|을|를)? ?({_NUMBER}%)(?:로|에|에서)?(?: ?(?:해|바꿔|고쳐|정해|낮춰|높여|올려|내려|넣어|걸어|설정해|잡아)(?= ?줘| ?주|$))?", rf"\1 {moved} 팔아", text)
        text = re.sub(rf"({_NUMBER}%)(?:에|에서|로|면)? ?{word}(?:하고|하자|해)?", rf"\1 {moved} 팔아", text)
        text = re.sub(rf"(?<=면 ){word}(?:하고|해)", "팔아", text)
    return re.sub(r"\s+", " ", text).strip(" .!?~")


def _has(found: re.Match[str], name: str) -> bool:
    """그 이름표가 붙은 말이 있었는지. 정규식마다 이름표가 달라서, 없는 이름표는 없는 말로 본다."""
    return found.groupdict().get(name) is not None


def _number(text: str) -> float:
    return float(text.replace(",", ""))


def _plain(text: str) -> str:
    """"3.0" → "3", "1.50" → "1.5". 언어의 정밀도인 여섯 자리까지 쓴다."""
    return f"{_number(text):.6f}".rstrip("0").rstrip(".")


def _won(text: str) -> int:
    return round(sum(_number(number) * _WON_UNITS[unit] for number, unit in re.findall(rf"({_NUMBER})(억|천만|백만|십만|만|천)?", text)))


# --- 언제 ---


@dataclass(frozen=True)
class _Condition:
    code: str
    words: str  # "종가가 앞 20봉의 최고가를 넘"
    ending: str  # "으면"
    name: str  # 신호의 이름
    label: str  # 표식의 글자
    side: str = ""  # "up" | "down". 표식의 모양과 색을 고른다
    note: str = ""
    pct: str = ""  # 산 가격과 견주는 조건이면 그 비율. 떨어진 것은 앞에 -가 붙는다

    @property
    def when(self) -> str:
        return self.words + self.ending


def _bars(found: re.Match[str], minutes: int) -> int:
    count, unit = int(_number(found["n"])), found["unit"]
    if unit in ("분", "분봉"):
        if count % minutes:
            raise _Reply(f"이 코드는 {minutes}분봉을 쓰고 있어서 {count}분을 봉 수로 바꿀 수 없으니, '20봉'처럼 봉 수로 말해 주세요.")
        count //= minutes
    elif unit != "봉":
        raise _Reply(f"{count}{unit}처럼 날짜로 세는 기간은 아직 쓸 수 없으니, '20봉'처럼 봉 수로 말해 주세요.")
    if not 1 <= count <= _BARS_MAX:
        raise _Reply(f"봉 수는 1부터 {_BARS_MAX:,}까지 쓸 수 있으니 다시 말해 주세요.")
    return count


def _volume(found: re.Match[str], minutes: int) -> _Condition:
    bars = _bars(found, minutes) if found["n"] else 20
    times = _plain(found["times"])
    is_least = found["least"] is not None
    return _Condition(
        f"volume {'>=' if is_least else '>'} sma(volume[1], {bars}) * {times}",
        f"거래량이 앞 {bars}봉 평균의 {times}배{' 이상이' if is_least else '를 넘'}", "면" if is_least else "으면",
        f"volume_{times.replace('.', '_')}x", f"Volume {times}x",
        note="" if found["n"] else f"평소의 거래량은 앞 {bars}봉의 평균으로 봤어요.",
    )  # fmt: skip


def _highest(found: re.Match[str], minutes: int) -> _Condition:
    bars = _bars(found, minutes)
    return _Condition(f"close > highest(high[1], {bars})", f"종가가 앞 {bars}봉의 최고가를 넘", "으면", f"high_{bars}_breakout", f"{bars} bar high breakout", "up")


def _lowest(found: re.Match[str], minutes: int) -> _Condition:
    bars = _bars(found, minutes)
    return _Condition(f"close < lowest(low[1], {bars})", f"종가가 앞 {bars}봉의 최저가를 깨", "면", f"low_{bars}_breakdown", f"{bars} bar low breakdown", "down")


def _compare(found: re.Match[str], value: tuple[str, str], limit: tuple[str, str], name: str, label: str, note: str = "") -> _Condition:
    """값과 기준을 (식, 말)로 받아, 넘는 순간이나 높은 동안의 조건을 만든다."""
    (code, words), (limit_code, limit_words) = value, limit
    is_up = _has(found, "is_above") or _has(found, "rises")
    verb = found["is_above"] or found["is_below"] or found["rises"] or found["falls"]
    has_equal = verb.startswith(("이상", "이하"))
    sign, opposite = (">", "<=") if is_up else ("<", ">=")
    if has_equal:
        sign, opposite = f"{sign}=", opposite[0]
    if found["is_above"] or found["is_below"]:
        condition = f"{code} {sign} {limit_code}"
        compared, ending = {(True, True): (" 이상이", "면"), (False, True): (" 이하", "면"), (True, False): ("보다 높", "으면"), (False, False): ("보다 낮", "으면")}[is_up, has_equal]
    else:
        condition = f"{code}[1] {opposite} {limit_code} and {code} {sign} {limit_code}"
        compared, ending = {(True, True): (" 이상으로 올라서", "면"), (False, True): (" 이하로 내려가", "면"), (True, False): (" 위로 올라서", "면"), (False, False): (" 아래로 내려가", "면")}[is_up, has_equal]
    place = "above" if is_up else "below"
    return _Condition(condition, f"{words} {limit_words}{compared}", ending, f"{name}_{place}", f"{label} {place}", "up" if is_up else "down", note)


def _average(found: re.Match[str], minutes: int) -> _Condition:
    bars = _bars(found, minutes)
    condition = _compare(found, ("close", "종가가"), (f"sma(close, {bars})", f"{bars}봉 평균"), f"sma_{bars}", f"SMA {bars}")
    if found["is_above"] or found["is_below"]:
        return condition
    # 평균도 봉마다 달라지므로, 앞 봉은 앞 봉의 평균과 견줘야 한다.
    return replace(condition, code=f"cross_{condition.side}(close, sma(close, {bars}))")


def _two_averages(found: re.Match[str], minutes: int) -> _Condition:
    first, second, is_down = int(found["a"]), int(found["b"]), _has(found, "down")
    if not (1 <= first <= _BARS_MAX and 1 <= second <= _BARS_MAX) or first == second:
        raise _Reply("두 평균의 봉 수가 서로 달라야 하니, '5봉 평균이 20봉 평균을 넘으면'처럼 말해 주세요.")
    if "크로스" in found[0]:  # 골든·데드 크로스는 늘 짧은 평균이 움직이는 쪽이다
        first, second = sorted((first, second))
    return _Condition(
        f"cross_{'down' if is_down else 'up'}(sma(close, {first}), sma(close, {second}))",
        f"{first}봉 평균이 {second}봉 평균 {'아래로 내려가' if is_down else '위로 올라서'}", "면",
        f"sma_{first}_{second}_{'down' if is_down else 'up'}", f"SMA {first} crosses {'below' if is_down else 'above'} SMA {second}", "down" if is_down else "up",
    )  # fmt: skip


def _rsi(found: re.Match[str], minutes: int) -> _Condition:
    bars, value = int(found["period"] or 14), _plain(found["value"])
    if not 1 <= bars <= _BARS_MAX or not 0 < float(value) < 100:
        raise _Reply("RSI는 0과 100 사이의 값이니, 'RSI가 30보다 낮으면'처럼 말해 주세요.")
    return _compare(found, (f"rsi(close, {bars})", "RSI가"), (value, value), f"RSI_{value.replace('.', '_')}", f"RSI {value}", "" if found["period"] else "RSI는 흔히 쓰는 14봉으로 계산해요.")


def _price(found: re.Match[str], minutes: int) -> _Condition:
    won = _won(found["won"])
    if won < 1:
        raise _Reply("가격은 1원 이상이어야 하니 다시 말해 주세요.")
    if not found["touches"]:
        return _compare(found, ("close", "종가가"), (f"{won}원", f"{won:,}원"), f"price_{won}", f"Price {won:,}")
    # "8만원이 되면"은 어느 쪽에서 오는지 모른다. 건너뛰어 지나간 것도 닿은 것으로 본다.
    rises, falls = f"close[1] < {won}원 and high >= {won}원", f"close[1] > {won}원 and low <= {won}원"
    if re.search("오르|올라", found["touches"]):
        return _Condition(rises, f"가격이 {won:,}원까지 오르", "면", f"rise_to_{won}", f"Rise to {won:,}", "up")
    if re.search("내리|내려|떨어", found["touches"]):
        return _Condition(falls, f"가격이 {won:,}원까지 떨어지", "면", f"fall_to_{won}", f"Fall to {won:,}", "down")
    return _Condition(f"({rises}) or ({falls})", f"가격이 {won:,}원에 닿", "으면", f"touch_{won}", f"Touch {won:,}")


def _since_yesterday(found: re.Match[str], minutes: int) -> _Condition:
    pct, is_down = _plain(found["pct"]), _has(found, "down")
    field, limit = "(close vs last.close)", f"-{pct}%" if is_down else f"{pct}%"
    code = f"{field}[1] > {limit} and {field} <= {limit}" if is_down else f"{field}[1] < {limit} and {field} >= {limit}"
    return _Condition(code, f"전일 종가보다 {pct}% {'떨어지' if is_down else '오르'}", "면",
                      f"daily_{pct.replace('.', '_')}_{'down' if is_down else 'up'}", f"Daily {'drop' if is_down else 'rise'} {pct}%", "down" if is_down else "up")  # fmt: skip


def _since_bought(found: re.Match[str], minutes: int) -> _Condition:
    pct, is_down = _plain(found["pct"]), _has(found, "down")
    code = f"my.ratio <= -{pct}%" if is_down else f"my.ratio >= {pct}%"
    return _Condition(code, f"산 가격보다 {pct}% {'떨어지' if is_down else '오르'}", "면", "", "", pct=f"-{pct}%" if is_down else f"{pct}%")


_UP_PCT = r"(?:오르|오른|올라|올랐|상승|뛰)[가-힣]*"
_DOWN_PCT = r"(?:떨어|내리|내려|내린|하락|빠지|빠졌)[가-힣]*"
_BY = r"(?:만큼|이상|넘게|나)? ?"

# 같은 자리에서 시작하면 더 길게 맞는 것을 고른다.
_CONDITIONS: list[tuple[re.Pattern[str], Callable[[re.Match[str], int], _Condition]]] = [
    (re.compile(
        rf"거래량(?:이|은|도|만)? ?(?:{_BARS}{_AVERAGE}|평소|평균|보통 ?때|보통|평상시)(?:의|보다|에 ?비해)? ?(?P<times>{_NUMBER})배(?:를|가|로|보다|만큼|나)? ?"
        r"(?:(?:초과|넘|많|커|큰|크|돌파)|(?P<least>이상|늘|되|된|될|뛰|터|증가|오르))[가-힣]*"), _volume),
    (re.compile(rf"{_PRICE_WORD}{_BARS}(?:신고가|최고가|최고값|최고점|최고|고점|고가)(?:를|을|보다)? ?(?:깨|높|경신|갱신|초과|{_RISES})[가-힣]*"), _highest),
    (re.compile(rf"{_PRICE_WORD}{_BARS}(?:신저가|최저가|최저값|최저점|최저|저점|저가)(?:를|을|보다)? ?(?:낮|경신|갱신|미만|{_FALLS})[가-힣]*"), _lowest),
    (re.compile(rf"(?P<a>\d+)(?!\d)봉?(?: ?{_AVERAGE})?(?:이|과|와|하고|,)? ?(?P<b>\d+)봉? ?{_AVERAGE}(?:을|를)? ?(?:{_RISES}|(?P<down>{_FALLS}))"), _two_averages),
    (re.compile(rf"(?P<a>\d+)(?!\d)봉?(?: ?{_AVERAGE})?(?:이|과|와|하고|,)? ?(?P<b>\d+)봉?(?: ?{_AVERAGE})?(?:의)? ?(?:골든|(?P<down>데드)) ?크로스[가-힣]*(?: ?(?:나|되|생기|일어나)[가-힣]*)?"), _two_averages),
    (re.compile(rf"{_PRICE_WORD}{_BARS}{_AVERAGE}(?:을|를|보다|의)? ?{_VERB}"), _average),
    (re.compile(rf"rsi ?(?:\( ?(?P<period>\d+) ?\))?(?:가|이|는|값이)? ?(?P<value>{_NUMBER})(?:을|를|보다|이|가)? ?{_VERB}"), _rsi),
    (re.compile(rf"{_PRICE_WORD}{_WON}(?:(?P<touches>(?:이|에|까지|으로)? ?(?:되|닿|도달)[가-힣]*|(?:까지|으로) ?(?:오르|올라|내리|내려|떨어)[가-힣]*)|(?:을|를|보다|이)? ?{_VERB})"), _price),
    (re.compile(rf"(?:전일|어제|전날|하루 ?전|전 ?거래일)(?: ?(?:종가|가격))?(?:보다|대비|에 ?비해)? ?{_PCT}{_BY}(?:{_UP_PCT}|(?P<down>{_DOWN_PCT}))"), _since_yesterday),
    (re.compile(
        rf"(?:(?:내가 )?(?:산|매수한|매수) ?(?:가격|값|단가|가)?(?:보다|에서|대비)? ?)?{_PCT}{_BY}(?:{_UP_PCT}|(?:수익|이익|이득)[가-힣]*|(?P<down>{_DOWN_PCT}|(?:손실|손해|잃)[가-힣]*))(?: ?(?:나|보)[가-힣]*)?"),
        _since_bought),
    (re.compile(rf"(?:수익률?|이익|(?P<down>손실|손해))(?:이|가|은)? ?{_PCT}(?:가|이|를|을)? ?(?:되|된|넘|나|이상|보)[가-힣]*"), _since_bought),
]  # fmt: skip


def _read_condition(text: str, minutes: int) -> _Condition | None:
    """조건을 앞에서부터 읽어 하나로 잇는다. 모르는 말이 남으면 거기서 그만둔다."""
    found: list[tuple[re.Match[str], Callable[[re.Match[str], int], _Condition]]] = []
    while matches := [(match, make) for pattern, make in _CONDITIONS if (match := pattern.search(text, found[-1][0].end() if found else 0))]:
        found.append(min(matches, key=lambda pair: (pair[0].start(), -pair[0].end())))
    left, place = [], 0
    for match, _ in found:
        left.append(text[place : match.start()])
        place = match.end()
    _refuse_unknown(" ".join([*left, text[place:]]), text)
    joined: _Condition | None = None
    for number, (match, make) in enumerate(found):
        condition = make(match, minutes)
        if joined is None:
            joined = condition
        else:
            before = found[number - 1][0]
            joined = _join(joined, condition, is_or=re.search("거나|또는", text[before.start() : match.start()]) is not None)
    return joined


def _join(left: _Condition, right: _Condition, *, is_or: bool) -> _Condition:
    if left.pct or right.pct:
        raise _Reply("산 가격과 견주는 조건은 다른 조건과 함께 쓸 수 없으니, 두 번에 나눠서 말해 주세요.")
    needs_marks = " and " if is_or else " or "
    parts = [f"({part.code})" if needs_marks in part.code else part.code for part in (left, right)]
    return _Condition(
        f" {'or' if is_or else 'and'} ".join(parts), f"{left.words}{'거나' if is_or else '고'} {right.words}", right.ending,
        f"{left.name}_{right.name}", f"{left.label}{' or ' if is_or else ', '}{right.label}", left.side if left.side == right.side else "", " ".join(dict.fromkeys(filter(None, (left.note, right.note)))),
    )  # fmt: skip


def _refuse_unknown(left: str, sentence: str) -> None:
    if _NOT.search(sentence):
        raise _Reply(f"'~하지 않으면', '~해도' 같은 말은 알아듣지 못해서 고치지 않았어요. {_EXAMPLES}처럼 말해 주세요.", is_understood=False)
    unknown = " ".join(word for word in re.split(r"[\s,.!?~]+", left) if word and not _HARMLESS.fullmatch(word))
    if unknown:
        raise _Reply(f"'{unknown[:40]}'에서 뜻을 모르는 말이 있어서 고치지 않았어요. {_EXAMPLES}처럼 말해 주세요.", is_understood=False)


# --- 무엇을 ---


@dataclass(frozen=True)
class _Step:
    kind: str  # "alert" | "mark" | "paint" | "draw" | "buy" | "sell"
    condition: _Condition | None = None
    amount: str = ""  # buy는 주 수, sell은 "all" | "half" | 주 수
    color: str = ""
    line: tuple[str, str] = ("", "")  # draw가 더할 코드와 그 설명


_BUY = re.compile(
    rf"(?:(?P<shares>\d[\d,]*)주(?:씩|만|를|만큼)? ?(?:더 ?)?|(?<![가-힣]))(?:매수(?!가|한|단|평| ?가격)|사(?=[고서게자기라야요줘주 ]|$))(?:하고|해서|해|하|고|서|게|자|기)?{_PLEASE}"
)
_SELL = re.compile(
    rf"(?:(?:(?P<all>전부|전량|모두|다|싹|몽땅)(?: ?다)?|(?P<half>절반|반)(?:만|씩|을)?|(?P<shares>\d[\d,]*)주(?:씩|만|를)?) ?|(?<![가-힣]))(?:팔|매도(?!가|한|호| ?가격)|청산)(?:아|하고|해서|해|하|고|기|자|게)*{_PLEASE}"
)
_ACTIONS: list[tuple[str, re.Pattern[str]]] = [
    ("alert", re.compile(rf"알려(?: ?주고|{_PLEASE})|(?:알림|신호|알람)(?:을|를|이|만)? ?(?:보내|울려|띄워|내|줘|주|$)(?: ?주고|고|{_PLEASE})|(?<![가-힣])울려{_PLEASE}")),
    ("mark", re.compile(rf"{_COLOR}?(?:(?:표시|체크)(?:를)? ?(?:하고|해|하)|(?:표시|표식|마커|점|화살표)(?:을|를)? ?(?:찍고|찍어|찍|남겨|넣어|달아))(?: ?주고|{_PLEASE})")),
    ("paint", re.compile(rf"{_COLOR}?(?:칠하고|칠해|칠하|색칠하고|색칠해|강조해|하이라이트해)(?: ?주고|{_PLEASE})")),
    ("draw", re.compile(rf"{_COLOR}?(?:(?:선|줄|가로선|기준선)(?:을|를|으로|도)? ?)?(?:그리고|그려|그어|긋고|보여)(?: ?주고|{_PLEASE})")),
    ("buy", _BUY),
    ("sell", _SELL),
]  # fmt: skip

# 그릴 것: 말, 코드, 기본 색, 설명. {n}은 봉 수, {won}은 가격이다.
_LINES = [
    (re.compile(rf"{_BARS}(?:지수 ?(?:이동 ?)?평균선?|ema)"), 'draw(ema(close, {n}), "{color}")', "파랑", "{n}봉 지수 이동평균을 {shown} 선으로 그리게 했어요."),
    (re.compile(rf"{_BARS}{_AVERAGE}"), 'draw(sma(close, {n}), "{color}")', "파랑", "{n}봉 평균을 {shown} 선으로 그리게 했어요."),
    (re.compile(rf"{_BARS}(?:최고가|최고점|고점)(?: ?선)?"), 'draw(highest(high[1], {n}), "{color}")', "빨강", "앞 {n}봉의 최고가를 {shown} 선으로 그리게 했어요."),
    (re.compile(rf"{_BARS}(?:최저가|최저점|저점)(?: ?선)?"), 'draw(lowest(low[1], {n}), "{color}")', "파랑", "앞 {n}봉의 최저가를 {shown} 선으로 그리게 했어요."),
    (re.compile(r"rsi(?: ?선)?"), 'panel("RSI") {{\n    draw(rsi(close, 14), "{color}")\n    line(70, "red")\n    line(30, "blue")\n}}', "보라", "차트 아래 칸에 14봉 RSI와 70, 30 기준선을 그리게 했어요."),
    (re.compile(_WON), 'line({won}원, "{color}")', "회색", "{won:,}원에 {shown} 가로선을 긋게 했어요."),
]  # fmt: skip


def _read(text: str, minutes: int) -> list[_Step]:
    """할 일마다 그 앞의 말에서 조건을 읽는다. 우리말은 할 일이 끝에 오기 때문이다."""
    _answer_without_code(text)
    found = [(match, kind) for kind, pattern in _ACTIONS for match in pattern.finditer(text)]
    steps: list[_Step] = []
    place, before = 0, None
    for match, kind in sorted(found, key=lambda pair: (pair[0].start(), -pair[0].end())):
        if match.start() < place:
            continue  # 앞의 할 일에 이미 든 말
        part, place = text[place : match.start()], match.end()
        if kind == "draw":
            steps.append(_Step(kind, line=_read_line(part, minutes, _color(match))))
            continue
        before = _read_condition(part, minutes) or before  # "알려 주고 표시해 줘"는 조건이 같다
        if before is None:
            raise _Reply(f"언제 할지를 알 수 없어서 고치지 않았어요. {_EXAMPLES}처럼 조건을 함께 말해 주세요.")
        steps.append(_make_step(kind, match, before))
    _refuse_unknown(text[place:], text[place:])
    if not steps:
        raise _Reply(f"무엇을 할지 알아듣지 못해서 고치지 않았어요. {_EXAMPLES}처럼 말해 주세요.", is_understood=False)
    return steps


def _make_step(kind: str, match: re.Match[str], condition: _Condition) -> _Step:
    if condition.pct and kind != "sell":
        raise _Reply(f"무엇보다 {condition.pct.lstrip('-')} 움직인 때인지 알 수 없어서 고치지 않았어요. '전일보다 3% 오르면'처럼 견줄 것을 함께 말해 주세요.")
    shares = _shares(match["shares"]) if _has(match, "shares") else ""
    if kind == "sell":
        return _Step(kind, condition, amount=shares or ("half" if match["half"] else "all"))
    return _Step(kind, condition, amount=shares, color=_color(match) if kind in ("mark", "paint") else "")


def _shares(text: str) -> str:
    count = int(_number(text))
    if not 1 <= count <= _SHARES_MAX:
        raise _Reply(f"한 번에 1주부터 {_SHARES_MAX:,}주까지 주문할 수 있으니 수량을 다시 말해 주세요.")
    return str(count)


def _color(match: re.Match[str]) -> str:
    if match["color"] in _NO_COLORS:
        raise _Reply("색은 빨강, 주황, 노랑, 초록, 파랑, 보라, 회색, 검정만 쓸 수 있으니 그 가운데서 골라 주세요.")
    return _COLORS.get(match["color"], "")


def _read_line(text: str, minutes: int, color: str) -> tuple[str, str]:
    for pattern, code, usual_color, sentence in _LINES:
        if match := pattern.search(text):
            _refuse_unknown(f"{text[: match.start()]} {text[match.end() :]}", text)
            color = color or usual_color
            values = {"color": _CODE_COLOR[color], "shown": _SHOWN_COLOR.get(color, color)}
            if _has(match, "n"):
                values["n"] = _bars(match, minutes)
            if _has(match, "won"):
                values["won"] = _won(match["won"])
            return code.format(**values), sentence.format(**values)
    raise _Reply("무엇을 그릴지 알아듣지 못해서 고치지 않았어요. '20봉 평균선을 그려 줘', 'RSI를 그려 줘', '8만원에 선을 그어 줘'처럼 말해 주세요.", is_understood=False)


# --- 코드로 할 수 없는 부탁 ---

_LOSS_LIMIT = re.compile(r"(?:손실|손해|잃)[^.]*(?:그만|멈|중지|정지|막아|꺼 ?줘|사지 ?마|사지 ?말|안 ?사)")
_BUY_LIMIT = re.compile(r"(?:하루|오늘|일일|한 ?번에|한 ?종목에|비중)[^.]*(?:까지만|한도|(?:넘게|이상|초과)[^.]*(?:사지 ?마|사지 ?말|안 ?사|못 ?사))")
_FUTURE = re.compile(r"(?:오를|내릴|떨어질|상승할|하락할) ?(?:까|지|것|거|만한)|추천|전망|예측|예상|뭐 ?(?:를 )?사|살까|팔까|사야|팔아야|좋은 (?:종목|전략)|돈 ?(?:을 )?(?:버는|벌)")
_BUY_BY_MONEY = re.compile(rf"{_WON} ?(?:어치|만큼|씩)?(?:을|를|만|씩)? ?(?:매수|사(?=[고서게자기라줘주 ]|$))")
_CLOCK = re.compile(r"\d ?시(?! ?가)|오전|오후|장 ?(?:이|을)? ?(?:끝|마감|시작|열)|마감 ?(?:전|때)|\d+(?:일|시간) ?(?:뒤|후|지나)")
_LEADER = re.compile(r"기준 ?종목|공급사|고객사|납품")
_NOT_IN_PRICES = re.compile(r"뉴스|공시|재무|실적|환율|금리|외국인|기관")
_HELP = re.compile(r"도움말|사용법|(?:뭘|무엇을|뭐) ?할 수|어떻게 (?:써|쓰|말)")


def _answer_without_code(text: str) -> None:
    if _LOSS_LIMIT.search(text):
        amount = re.search(_WON, text)
        limit = f"{_won(amount['won']):,}원으로" if amount else "원하는 금액으로"
        raise _Reply(f"하루에 얼마까지 잃을지는 전략 코드가 아니라 거래 헌법에서 정해요. 내 투자의 거래 헌법에서 하루 손실을 {limit} 정하면, 그만큼 잃은 날에는 더 사지 않고 켜 둔 매매 전략도 꺼져요.")
    if _BUY_LIMIT.search(text):
        raise _Reply("사는 금액과 비중의 한도는 전략 코드가 아니라 거래 헌법에서 정해요. 내 투자의 거래 헌법에서 하루 매수, 한 번 주문 금액, 종목 비중을 정해 주세요.")
    if _FUTURE.search(text):
        raise _Reply(f"가격이 어떻게 될지나 무엇을 사면 좋을지는 말하지 않아요. 사고팔 조건을 정해 주시면 코드로 옮겨 드려요. 예: {_EXAMPLES}")
    if _BUY_BY_MONEY.search(text):
        raise _Reply("금액으로 사는 주문은 아직 없으니 '10주 사 줘'처럼 몇 주를 살지 말해 주세요.")
    if _CLOCK.search(text):
        raise _Reply("시각이나 산 뒤로 지난 시간은 조건으로 쓸 수 없으니, 가격이나 거래량 조건으로 말해 주세요.")
    if _LEADER.search(text):
        raise _Reply("기준 종목과 공급사, 고객사 조건은 AI가 연결돼야 말로 만들 수 있으니, 예제의 '기준 종목의 공급사'를 불러와 고쳐 주세요.")
    if _NOT_IN_PRICES.search(text):
        raise _Reply("뉴스, 공시, 재무, 환율, 투자자별 매매는 조건으로 쓸 수 없으니, 가격이나 거래량 조건으로 말해 주세요.")
    if _HELP.search(text) or not text:
        raise _Reply(f"정해 둔 말을 코드로 옮겨요. {_EXAMPLES}, '20봉 평균선을 그려 줘'처럼 말해 주세요.", is_understood=False)


# --- 되물은 것에 답하기 ---


def _with_answer(talk: Sequence[Said]) -> str:
    """바로 앞에서 되물었고 "10주, 3%"처럼 값만 답했으면, 앞의 부탁에 채워 하나의 부탁으로 만든다."""
    text = _tidy(talk[-1].text)
    if len(talk) < 3 or talk[-2].is_user or _LEFT_TO_TELL not in talk[-2].text or not talk[-3].is_user:
        return text
    shares, pct = re.search(r"(\d[\d,]*)주", text), re.search(rf"{_NUMBER}%", text)
    rest = re.sub(rf"\d[\d,]*주|{_NUMBER}%|(?:떨어지|내리|빠지)면|팔아|매수|사(?= |$)|이요|정도", " ", text)
    if not (shares or pct) or any(word and not _HARMLESS.fullmatch(word) for word in re.split(r"[\s,.]+", rest)):
        return text  # 답이 아니라 새 부탁이다
    asked = _with_answer(talk[:-2])
    if shares and (buy := _BUY.search(asked)) and not buy["shares"]:
        asked = f"{asked[: buy.start()]}{shares[1]}주 {asked[buy.start() :]}"
    return f"{asked} {pct[0]} 떨어지면 팔아 줘" if pct else asked


# --- 코드 고치기 ---


def _apply(steps: list[_Step], source: str) -> Change:
    source = editing.started(source)
    if editing.is_chart_only(source) and any(step.kind in ("buy", "sell") for step in steps):
        raise _Reply("이 코드는 chart로 시작하는 차트 전략이라서 사고팔 수 없으니, 첫 줄을 trade로 바꾸거나 새 전략에서 말해 주세요.")
    _ask_what_is_missing(steps, source)
    changed, said = source, []
    for step in steps:
        changed, sentence = _DO[step.kind](step, changed)
        said += [sentence, step.condition.note if step.condition else ""]
    if changed == source:
        return Change("말씀하신 것은 이미 코드에 들어 있어요.")
    if 0 < editing.count_buys(source) < editing.count_buys(changed):
        said.append("사는 조건이 여럿이면 하나만 맞아도 사요.")
    if any(step.kind == "sell" for step in steps) and not editing.count_buys(changed):
        said.append("아직 사는 조건이 없으니 '20봉 최고가를 넘으면 10주 사 줘'처럼 이어서 말해 주세요.")
    return Change(" ".join(dict.fromkeys(filter(None, said))), changed)


def _ask_what_is_missing(steps: list[_Step], source: str) -> None:
    buys = [step for step in steps if step.kind == "buy"]
    if not buys:
        return
    needs_shares = any(not step.amount for step in buys)
    needs_stop = editing.stop_loss(source) is None and not any(_is_stop_loss(step) for step in steps)
    if needs_shares and needs_stop:
        raise _Reply(f"몇 주를 살지와 산 가격보다 몇 % 떨어지면 팔지(손절)를 {_LEFT_TO_TELL} 예: '10주, 3%'")
    if needs_shares:
        raise _Reply(f"몇 주를 살지 {_LEFT_TO_TELL} 예: '10주'")
    if needs_stop:
        raise _Reply(f"사는 규칙에는 손절이 꼭 있어야 하니, 산 가격보다 몇 % 떨어지면 팔지 {_LEFT_TO_TELL} 예: '3%'")


def _is_stop_loss(step: _Step) -> bool:
    return step.kind == "sell" and step.amount == "all" and step.condition is not None and step.condition.pct.startswith("-")


def _alert(step: _Step, source: str) -> tuple[str, str]:
    condition = _condition_of(step)
    sentence = f"{condition.when} 신호를 내게 했어요. 전략을 켜 두면 신호등으로 볼 수 있어요."
    if editing.has_signal(source, condition.code):
        return source, sentence
    return editing.add_line(source, f"signal {editing.unused_name(source, condition.name)} = {condition.code}"), sentence


_SHAPES = {"up": ("빨강", "up", "위 화살표를"), "down": ("파랑", "down", "아래 화살표를"), "": ("노랑", "circle", "점을")}


def _mark(step: _Step, source: str) -> tuple[str, str]:
    condition = _condition_of(step)
    usual_color, shape, shown = _SHAPES["" if step.kind == "paint" else condition.side]
    color = step.color or usual_color
    sentence = f"{condition.when} 그 봉에 {_SHOWN_COLOR.get(color, color)} {shown} 찍게 했어요."
    if step.kind == "paint":
        sentence += " 구간을 통째로 칠하는 문법은 아직 없어서 봉마다 표시해요."
    return editing.add_new_line(source, f'mark({condition.code}, "{condition.label}", "{_CODE_COLOR[color]}", "{shape}")'), sentence


def _draw(step: _Step, source: str) -> tuple[str, str]:
    return editing.add_new_line(source, step.line[0]), step.line[1]


def _buy(step: _Step, source: str) -> tuple[str, str]:
    condition = _condition_of(step)
    return editing.with_order(source, condition.code, f"buy({step.amount}주)"), f"{condition.when} {step.amount}주를 사게 했어요."


def _sell(step: _Step, source: str) -> tuple[str, str]:
    condition = _condition_of(step)
    if _is_stop_loss(step):
        return _stop_loss(condition.pct[1:], source)
    if condition.pct and step.amount == "all":
        return _take_profit(condition.pct, source)
    if step.amount == "all":
        return editing.with_order(source, condition.code, "sell(all)"), f"{condition.when} 가진 것을 전부 팔게 했어요."
    amount, shown = ("half", "가진 것의 절반을") if step.amount == "half" else (f"{step.amount}주", f"{step.amount}주를")
    sentence = f"{condition.when} {shown} 팔게 했어요. 조건이 이어지면 봉마다 되풀이해서 팔아요."
    return editing.with_order(source, condition.code, f"sell({amount})"), sentence


def _stop_loss(pct: str, source: str) -> tuple[str, str]:
    if not 0 < float(pct[:-1]) <= _STOP_LOSS_MAX:
        raise _Reply(f"손절은 0%보다 크고 {_STOP_LOSS_MAX}% 이하여야 하니 다시 말해 주세요.")
    before = editing.stop_loss(source)
    sentence = f"산 가격보다 {pct} 떨어지면 전부 팔게(손절) 했어요."
    if before and before != pct:
        sentence = f"손절을 {before}에서 {pct}로 바꿨어요. 산 가격보다 {pct} 떨어지면 전부 팔아요."
    return editing.with_stop_loss(source, pct), sentence


def _take_profit(pct: str, source: str) -> tuple[str, str]:
    before = editing.take_profit(source)
    sentence = f"산 가격보다 {pct} 오르면 전부 팔게 했어요."
    if before and before != pct:
        sentence = f"{before} 오르면 팔던 것을 {pct}로 바꿨어요. 산 가격보다 {pct} 오르면 전부 팔아요."
    return editing.with_take_profit(source, pct), sentence


def _condition_of(step: _Step) -> _Condition:
    assert step.condition is not None, "그리기가 아닌 할 일에는 늘 조건이 있다"
    return step.condition


_DO: dict[str, Callable[[_Step, str], tuple[str, str]]] = {"alert": _alert, "mark": _mark, "paint": _mark, "draw": _draw, "buy": _buy, "sell": _sell}
