"""물음 하나를 읽은 것. 읽는 일은 ask_read.py 가 하고, 여기에는 읽은 것과 거기서 바로 알 수 있는 것만 둔다."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, time

from . import ask_words as words
from .amounts import number
from .ask_hours import Hours
from .ask_times import When
from .facts_base import Span
from .facts_prices import DAY_LINES
from .facts_words import SHOWN


@dataclass(frozen=True, slots=True)
class Asked:
    text: str  # 종목의 이름은 ○로 바꿨다
    topics: set[str]  # 물음의 갈래(words.TOPICS)
    about: list[str]  # 사실을 물은 종목. 두 회사의 사이를 물었으면 비어 있다
    pairs: list[tuple[str, str]]  # 사이를 물은 두 회사. "A가 오르면 B도 올라?"면 A가 앞이다
    themes: list[str]  # 이름을 말한 테마
    group: str  # 관계가 있는 종목들을 견주어 달라는 물음이면 어느 쪽인지(Facts.ranked 의 side). 아니면 빈 글
    whens: list[When]
    hours: Hours | None = None
    without: tuple[str, ...] = ()  # "하이닉스 말고"처럼 빼 달라고 한 종목
    named: tuple[str, ...] = ()  # 이름을 말한 종목 모두
    spans: tuple[Span, ...] = ()  # 시세를 물은 지난 때를 저장된 거래일에 맞춘 것
    now: bool = False  # 화면에 보이는 날의 시세도 물었는지
    eve: bool = False  # 저장된 첫날의 바로 앞 거래일의 종가를 물었는지. 그날의 것은 종가만 안다
    older: bool = False  # 물은 때가 체결을 모으기 전인지. 하루의 기록만 있어서 까닭과 시각은 알 수 없다
    # 말한 시각(hours.each)마다 가격을 찾아볼 날과 그 가운데의 때. 끝이 None 이면 지금까지다. 답할 수 없는 때면 통째로 None 이다
    moments: tuple[tuple[date, time, time | None] | None, ...] = ()
    versus: tuple[Span, ...] = ()  # 서로 견주어 달라는 때들: "18일이랑 24일 중에 언제 거래량이 더 많았어?"
    gaps: tuple[str, ...] = ()  # 물은 것 가운데 저장되어 있지 않은 것
    notes: tuple[str, ...] = ()  # 물은 것과 다르게 답하는 점

    def says(self, *patterns: str) -> bool:
        """물음에 이 말 가운데 하나라도 있는지."""
        return re.search("|".join(patterns), self.text) is not None

    @property
    def moment(self) -> tuple[date, time, time | None] | None:
        """가격을 찾아볼 때 가운데 첫째."""
        return next(filter(None, self.moments), None)

    # ---- 무엇을 견주는지 -----------------------------------------------------------

    @property
    def compares(self) -> bool:
        """말한 종목끼리 견주어 달라는 물음인지."""
        asks = self.says(words.COMPARED, words.AMONG) or words.measured_by(self.text) != "change_pct" or bool(self.spans)
        return asks and len(self.about) > 1 and not self.group

    @property
    def of_one_day(self) -> bool:
        """두 회사가 어느 하루나 기간에 얼마나 움직였는지도 물었는지. "예전에도 같이 올랐어?"는 지난 기록을 묻는 말이다."""
        now = self.says(words.ROSE_TOO) and not self.says(r"예전|과거", words.WHICH_DAY)
        return bool(self.pairs) and (now or any(when.of == "prices" for when in self.whens))

    @property
    def stands(self) -> bool:
        """테마 안에서 이 종목이 몇 번째인지 물었는지. "반도체 장비 중에 1위 어디야?"는 어느 종목인지 물은 것이다."""
        of_theme = bool(self.themes) or "themes" in self.topics
        return of_theme and self.says(words.STANDING) and not self.says(words.WHICH_FIRST)

    @property
    def than_day(self) -> str:
        """ "어제 고가 넘었어?"처럼 지난 하루의 값과 견주어 달라고 했으면 그 값(open, high, low). 아니면 빈 글."""
        than = re.search(words.PAST_PRICE, self.text) if len(self.spans) == 1 and self.spans[0].one_day else None
        return {"시": "open", "고": "high", "저": "low"}[than[1][0]] if than else ""

    @property
    def of_close(self) -> bool:
        """지난 하루의 값 가운데 종가만 알면 답할 수 있는 물음인지."""
        others = self.why or self.hours or self.says(words.VOLUME, words.TURNOVER, r"[고저]가|[고저]점|시가|등락|변동|몇\s?시")
        gap = self.says(words.OPENING_GAP) and not self.says(r"어[제저]\S{0,2}\s?갭")  # "어제 갭상승했어?"는 어제의 시가를 알아야 한다
        return gap or self.says(r"종가|마감\s?가|얼마(?!나)|가격|주가") and not others

    @property
    def tells_eve(self) -> bool:
        """그 종가 자체를 물었는지. 그것과 견주어 달라고 했으면 보이는 날의 사실이 답이다."""
        return self.eve and not self.says(words.OPENING_GAP, r"보다|대비|비[해하교]|차이|에서|부터|까지")

    @property
    def falling(self) -> bool:
        """많이 내린 것이나 값이 작은 것부터 적어 달라고 했는지."""
        return self.says(words.LEAST, r"하한가|신저가") or self.says(words.FALLS) and not self.says(words.RISES)

    # ---- 콕 집어 물은 것 -----------------------------------------------------------

    @property
    def picked(self) -> bool:
        """날이나 시각, 셈처럼 콕 집어 물은 것이 있는지. 그 답만으로 물음의 답이 된다."""
        found = self.versus or self.big_move or self.beyond or self.passed or self.reckons or self.than_day
        return bool(found) or self.bought or self.says(words.PICKED)

    @property
    def big_move(self) -> re.Match[str] | None:
        """크게 움직인 날을 물었으면 그 크기와 방향. "5% 오른 날 같이 오른 종목"은 종목을, "제일 많이 오른 시간"은 때를 물은 것이다."""
        others = self.pairs or self.versus or self.topics & {"companions", "related"} or self.says(*words.STEEPEST)
        asks = self.says(words.WHICH_DAY) and not others
        return re.search(words.BIG_MOVE, self.text) if asks else None

    @property
    def beyond(self) -> re.Match[str] | None:
        """ "120만원 넘은 날"이나 "거래량 500만주 넘은 날"처럼 값의 크기로 날을 골라 달라고 했으면 그 값과 방향."""
        asks = self.says(words.WHICH_DAY) and not (self.pairs or self.passed)
        by = words.measured_by(self.text)
        return re.search(words.BEYOND, self.text) if asks and by not in ("market_cap", "strength") else None

    @property
    def seeks_days(self) -> bool:
        """어떤 날이었는지 찾아 달라는 물음인지: "제일 많이 떨어진 날", "거래량 터진 날"."""
        days = (words.BUSY_DAYS, words.WIDEST, words.LIMIT_DAYS, words.LAST_MOVED, words.RUNS, words.WEEKDAYS)
        return bool(self.big_move or self.beyond) or self.says(*days)

    @property
    def passed(self) -> re.Match[str] | None:
        """ "오늘 몇 시에 120만원 넘었어?"처럼 하루 가운데 언제 그 가격이 되었는지 물었으면 그 가격과 방향."""
        one_day = self.says(words.TODAY) or len(self.spans) == 1 and self.spans[0].one_day
        asks = self.about and (self.says(r"몇\s?시") or one_day and self.says("언제"))
        of_price = words.measured_by(self.text) in ("change_pct", "price")
        return re.search(words.BEYOND, self.text) if asks and of_price else None

    @property
    def within_day(self) -> bool:
        """하루 가운데 언제였는지 찾아 달라고 했는지: "몇 시에 제일 비쌌어?" """
        return bool(self.passed) or any(self.says(pattern) for pattern, _ in words.WHEN_IN_DAY)

    @property
    def bought(self) -> bool:
        """산 주식 수나 돈을 적고 지금 얼마인지 물었는지: "12월 1일에 10주 샀으면 지금 얼마야?". 산 가격도 적었으면 reckons 다."""
        asks = self.whens or self.says(words.EARNED) and self.says(r"샀|산\s|사서|들어갔|넣었|투자했")  # "10만원 넣으면 얼마 벌어?"는 앞일이다
        return bool(asks) and self.says(words.BOUGHT_SHARES, words.SPENT) and not (self.reckons or self.says(words.DAY_RANGE))

    @property
    def holds(self) -> bool:
        """사서 아직 들고 있는데 얼마나 벌었는지 물었는지: "10시에 샀는데 지금 얼마야?" """
        return self.says(words.BUYS) and self.says(words.EARNED) and not self.says(r"팔|판")

    @property
    def bought_vaguely(self) -> bool:
        """산 때를 "오전에"처럼 어림으로만 말했는지. 얼마에 샀는지 알 수 없다. "장 열리자마자"는 시가다."""
        priced = any(self.says(pattern) for _, pattern in words.BOUGHT_AT)
        return self.holds and self.hours is not None and self.hours.since < self.hours.until and not priced

    @property
    def reckons(self) -> bool:
        """산 가격을 적고 얼마나 남거나 모자란지 물었는지. "100만원에 5주 있음"처럼 적기만 해도 그렇다."""
        return self.says(words.PAID) and self.says(words.PROFIT, words.HELD)

    @property
    def limit(self) -> int | None:
        """몇 개만 보여 달라고 했으면 그 수. 한 묶음에 적는 줄보다 많으면 그만큼만 적는다."""
        said = re.search(words.COUNT, self.text) or re.search(words.TOP_DAYS, self.text)
        return max(1, min(int(number(next(filter(None, said.groups())))), SHOWN * 2)) if said else None

    # ---- 어디까지 보여 줄지 ---------------------------------------------------------

    @property
    def why(self) -> bool:
        """왜 움직였는지 물었는지. 그러면 그때 있던 일을 모두 보여 준다. 지수의 까닭은 알 수 없어서 물은 종목의 일로 답하지 않는다."""
        found = self.seeks_days and not self.says(words.TODAY)  # "제일 많이 떨어진 날이랑 이유"의 답은 오늘의 일이 아니다
        return self.says(words.WHY) and not (self.says(words.INDEX_WHY) or self.older or found or "hours" in self.topics)

    @property
    def undated(self) -> bool:
        """시가총액처럼 지난 날의 것은 모르는 값만 물었는지. 지난 때를 말했어도 화면에 보이는 날의 값으로 답한다."""
        unknown = any(name and self.says(pattern) for pattern, name, _ in words.VALUES)
        return unknown and not self.says(r"종가|가격|주가|고가|저가", words.OPENING)

    @property
    def shows_day(self) -> bool:
        """화면에 보이는 날의 사실도 보여 줄지. 다른 것이 물음의 답이면, 그날도 함께 물었을 때만 보여 준다."""
        if self.says(words.LEADER):  # 답할 수 없는 물음이라서 다른 묶음이 없다
            return True
        if self.group or self.compares or self.themes or self.stands or self.picked:
            return self.why
        if self.tells_eve:
            return self.now
        if self.moment:
            beside_now = self.says(words.NOW) or self.hours is not None and self.hours.than
            return self.why and not self.spans or beside_now and self.moment[2] is not None
        if self.spans:
            peaks = self.says(words.PEAKS) and not self.spans[0].one_day  # 지금 가격과 견준 값까지 거기에 있다
            # 산 날부터 지금까지의 등락에도 지금 가격이 있고, 상한가와 변동폭은 날마다 적는다
            each_day = (words.LIMITS, words.DAY_RANGE, words.ROSE_TO, words.FELL_TO)
            told = self.undated or peaks or self.says(words.BUYS, *each_day)
            return self.now and not told or peaks and self.why
        if self.topics & {"values", "similar"}:
            apart = self.says(words.AFTER_HOURS, words.BEFORE_OPEN, words.AGAINST, words.LIMITS, words.AVERAGE)
            apart = apart and not self.says(words.KRX)  # "KRX 종가랑 NXT 종가 달라?"는 둘 다다
            return self.why or self.says(words.PRICE) and not apart
        return bool(self.topics & {"today", "prices"}) or self.topics <= {"predict"}

    @property
    def lines(self) -> frozenset[str]:
        """하루의 기록에서 보여 줄 줄(DAY_LINES). 가격만 물었으면 가격만, 까닭이나 분위기를 물었으면 모두다."""
        ranged = frozenset({"range"} if "prices" in self.topics else ())
        everything = self.says(words.WHY, words.BECAUSE, words.OVERVIEW, words.SHOW_ME)
        everything = everything or self.says(r"어때|어땠") and not self.gaps  # "실적 어땠어?"는 시세의 분위기를 묻는 말이 아니다
        if everything or "predict" in self.topics or not (self.topics or self.gaps):
            return DAY_LINES - {"range"} | ranged
        lines = {"price"} if ranged else set()
        if volume := self.says(words.VOLUME, r"거래\s?대금", words.USUALLY):
            lines.add("volume")
        # "거래량이 얼마야?"의 얼마는 가격이 아니다
        price = r"종가|가격|주가" if volume else rf"{words.CLOSES}|현재가|마감"
        if self.says(price, r"등락", words.RISES, words.FALLS) or not lines:
            lines.add("price")
        return frozenset(lines) | ranged
