"""한국어 문장 속의 양을 읽는다: "1.5프로", "3만 5천 원", "세 배", "열 주", "한 시간 반", "오전 10시"."""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from decimal import Decimal

_DIGITS = {c: n for n, c in enumerate("일이삼사오육칠팔구", 1)}
_SMALL = {"십": 10, "백": 100, "천": 1_000}
_BIG = {"만": 10_000, "억": 100_000_000}
_TENS = {"열": 10, "스무": 20, "스물": 20, "서른": 30, "마흔": 40, "쉰": 50}
_ONES = {"하나": 1, "한": 1, "두": 2, "둘": 2, "세": 3, "셋": 3, "네": 4, "넷": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9}

_ARABIC = r"\d[\d,]*(?:\.\d+)?"
_FIGURE = rf"(?:{_ARABIC}\s?[십백천만억]+\s?)*{_ARABIC}(?:\s?[십백천만억]+)?"  # 10, 3만, 3만 5천, 1억 2000만
_NATIVE = f"(?:(?:{'|'.join(_TENS)})(?:{'|'.join(_ONES)})?|{'|'.join(_ONES)})"  # 세, 열, 열다섯
_SINO = "[일이삼사오육칠팔구십백천만억]*[십백천만억]"  # 십, 백만, 오십만. 한 글자짜리 "이", "사"는 다른 말일 때가 더 많다
_ONE_SINO = "[일이삼사오육칠팔구]"
_MANY = f"{_FIGURE}|{_SINO}"


@dataclass(frozen=True, slots=True)
class Amount:
    """양 하나. unit 은 "%", "원", "주", "배", "분", "봉", "종목" 가운데 하나이고, 단위 없이 쓴 숫자는 빈 글자다."""

    value: Decimal
    unit: str
    signed: bool = field(default=False, compare=False)  # "+3%"처럼 부호를 붙였는지. 그러면 "오르면"이 없어도 조건이다

    @property
    def code(self) -> str:
        """Alchemy 에 적는 글자. 쉼표를 쓰지 않는다."""
        return plain(self.value) + {"%": "%", "원": "KRW", "주": "shares", "분": "m"}.get(self.unit, "")


@dataclass(frozen=True, slots=True)
class Clock:
    """하루 중의 시각."""

    minute: int  # 0시부터 센 분

    @property
    def code(self) -> str:
        return f"{self.minute // 60:02d}:{self.minute % 60:02d}"

    @property
    def spoken(self) -> str:
        """장이 열린 동안의 시각을 말로: 14:30 → 2시 30분."""
        hour, minute = divmod(self.minute, 60)
        return f"{hour - 12 if hour > 12 else hour}시" + (f" {minute}분" if minute else "")


def plain(value: Decimal) -> str:
    """3.50 → "3.5", 1E+2 → "100"."""
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def number(text: str) -> Decimal:
    """ "3만 5천", "백만", "1,000", "열두" 를 숫자로."""
    text = "".join(text.split()).replace(",", "")
    if text[0] in "열스서마쉰하한두둘세셋네넷다여일아" and (found := re.fullmatch(_NATIVE, text)):
        tens = next((t for t in _TENS if text.startswith(t)), "")
        return Decimal(_TENS.get(tens, 0) + _ONES.get(found[0][len(tens):], 0))
    total = section = Decimal(0)  # section 은 만이나 억을 만나기 전까지 모은 수
    pending: Decimal | None = None
    for part in re.findall(r"\d+(?:\.\d+)?|[가-힣]", text):
        if part in _BIG:
            total += (section + (pending or 0) or 1) * _BIG[part]
            section, pending = Decimal(0), None
        elif part in _SMALL:
            section += (1 if pending is None else pending) * _SMALL[part]
            pending = None
        else:
            pending = Decimal(_DIGITS.get(part) or part)
    return total + section + (pending or 0)


# (단위, 표현). 앞에 있는 것부터 본다. "10분봉"은 봉의 길이라서 여기서 읽지 않는다
_UNITS = tuple((unit, re.compile(pattern)) for unit, pattern in (
    ("%", rf"({_MANY}|{_ONE_SINO})\s?(?:%|퍼센트|프로|퍼(?=[\s,.]|에서|에|$))(?:\s?포인트|p(?![a-z]))?"),
    ("원", rf"({_MANY})\s?원(?:치(?![가-힣]))?"),
    ("원", rf"((?:{_ARABIC}|{_SINO})\s?[만억])(?=\s?(?:으로|로|조건|에서|에|을|이상|이하|이|보다|아래|밑|위|넘|까지|어치|씩)|\s*$)"),
    ("배", rf"({_NATIVE}|{_MANY}|{_ONE_SINO})\s?배"),
    ("주", rf"({_NATIVE}|{_MANY})\s?주(?![간일식문말]|요(?!\s*(?:[.,!?~\n]|$))|\s?(?:동안|전|뒤|이내))"),  # "3주요."는 양이고 "세 주요 종목"은 아니다
    ("봉", rf"({_MANY}|{_ONE_SINO})\s?(?:개\s?)?(?:봉|캔들)"),
    ("봉", rf"({_MANY})\s?개(?=\s?(?:의\s?)?(?:평균|이평))"),  # "직전 20개 평균"
    ("종목", rf"({_NATIVE}|{_MANY})\s?(?:종목(?!에|당|마다)|개(?!월|\s?봉)|곳|군데)|(하나)(?=만(?![가-힣]))"),
))
_HOURS = re.compile(rf"({_NATIVE}|{_ARABIC})\s?시간(?:\s?(반)|\s?({_MANY})\s?분(?!봉))?")
_MINUTES = re.compile(rf"({_MANY}|{_ONE_SINO})\s?분(?!봉|의|기|할)")
_NUMBER = re.compile(rf"({_ARABIC})(?![\d:.]*\s?[시초일년월])")
_HALF = re.compile(r"절반(?=\s?(?:으로|이하|밑|아래|보다|도|이|가))|반(?=으로)")  # "거래량이 절반으로 줄면"
_SIGN = re.compile(r"(?:([-−–]|마이너스)\s?|\+|플러스\s?)(?=\d)")
# "시간", "시작", "시가"의 "시"는 시각이 아니지만, "10시가 지나면"과 "10시가 되면"은 시각이다
_HOUR = r"시(?:(?=가\s*(?:다|좀|조금|막)?\s*(?:지나|지난|지날|지났|넘|되|된|될|됐|돼))|(?![가-힣]*[간작장가세초]))"
_CLOCK = re.compile(rf"(새벽|아침|오전|낮|오후|저녁|밤)?\s?({_NATIVE}|\d{{1,2}})\s?{_HOUR}(?:\s?({_MANY})\s?분|\s?(반))?"
                    r"|(?:(새벽|아침|오전|낮|오후|저녁|밤)\s?)?(\d{1,2}):(\d{2})")
# "장 시작 30분 뒤", "장 열리고 1시간 동안", "마감 10분 전"처럼 장이 열리고 닫히는 때에 견준 시각
_AROUND = re.compile(rf"(?:오늘\s?)?(?:정규)?장?이?\s?(?:(시작|개장|열리)|(마감|끝나|닫히|종료))[가-힣]{{0,3}}\s?(?:한\s?지|부터|후|뒤|서)?\s?"
                     rf"(?=(?:{_NATIVE}|{_MANY}|{_ONE_SINO})\s?(?:시간|분))")
_SINCE_OPEN = re.compile(r"\s?(?:뒤|후|이후|지나|동안|안|이내|까지|간|만|부터)")
_TO_CLOSE = re.compile(r"\s?전")
_OPENS, _CLOSES = 9 * 60, 15 * 60 + 30
_INTERVAL = re.compile(rf"(?:({_MANY}|{_ONE_SINO})\s?(분)|({_NATIVE}|{_ARABIC}|{_ONE_SINO})\s?시간)\s?(?:봉|캔들|차트)")


def interval_at(text: str, at: int) -> tuple[Amount, int] | None:
    """at 에서 시작하는 봉의 길이("5분봉", "1시간봉")와 그 끝."""
    found = _INTERVAL.match(text, at)
    return found and (Amount(number(found[1]) if found[2] else number(found[3]) * 60, "분"), found.end())


def amount_at(text: str, at: int) -> tuple[Amount, int] | None:
    """at 에서 시작하는 양과 그 끝."""
    if (sign := _SIGN.match(text, at)) and (found := amount_at(text, sign.end())):
        return replace(found[0], value=-found[0].value if sign[1] else found[0].value, signed=True), found[1]
    if found := _HALF.match(text, at):
        return Amount(Decimal("0.5"), "배"), found.end()
    if found := _HOURS.match(text, at):
        minutes = number(found[1]) * 60 + (30 if found[2] else number(found[3]) if found[3] else 0)
        return (Amount(minutes, "분"), found.end())
    if found := _MINUTES.match(text, at):
        return Amount(number(found[1]), "분"), found.end()
    for unit, pattern in _UNITS:
        if found := pattern.match(text, at):
            return Amount(number(next(filter(None, found.groups()))), unit), found.end()
    if found := _NUMBER.match(text, at):
        return Amount(number(found[1]), ""), found.end()
    return None


def clock_at(text: str, at: int) -> tuple[Clock, int] | None:
    """at 에서 시작하는 시각과 그 끝. 오전이나 오후를 안 쓴 1시부터 6시는 장이 열린 오후로 본다."""
    around = _AROUND.match(text, at)
    if around and (span := amount_at(text, around.end())) and span[0].unit == "분":
        minutes, end = int(span[0].value), span[1]
        if around[1] and _SINCE_OPEN.match(text, end):  # 뒤의 "안에", "까지"는 어느 쪽인지를 말하므로 읽지 않고 남긴다
            return Clock(_OPENS + minutes), end
        if around[2] and (before := _TO_CLOSE.match(text, end)):
            return Clock(_CLOSES - minutes), before.end()
    found = _CLOCK.match(text, at)
    if not found:
        return None
    half, hour, minute, thirty, digital_half, digital, digital_minute = found.groups()
    half = half or digital_half
    h = int(digital or number(hour))
    m = int(digital_minute or (30 if thirty else number(minute) if minute else 0))
    if h < 12 and (half in ("낮", "오후", "저녁", "밤") or half is None and h < 7):
        h += 12
    elif h == 12 and half == "밤":
        h = 0
    return (Clock(h * 60 + m), found.end()) if h < 24 and m < 60 else None
