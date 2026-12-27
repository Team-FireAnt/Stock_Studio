"""한국어 문장을 읽어 바라는 일의 목록(Request)으로 만든다.

한국어는 동사가 끝에 온다. 그래서 종목, 숫자, 견주는 말을 차례로 모아 두었다가 "오르면"을 만나면 조건 하나로 묶고(conditions),
"사 줘"를 만나면 그때까지 모은 조건과 수량으로 바라는 일을 만든다(orders). 어디에도 쓰이지 않은 말은 unread 에 남는다.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal
from itertools import pairwise, takewhile, zip_longest

from . import orders
from .amounts import Amount, Clock
from .conditions import USUAL_BARS, Unclear, build, opposite
from .names import Names
from .orders import AIMS, EXITS, Heard, Setting
from .phrasebook import (ADVICE, ALL, ALL_BUT, ASKS, AVERAGE, BEFOREHAND, CHANGE, CLOSE, COLORS_TOLD, DAY_HIGH, DAY_LOW, DRAWN, EXTREMES, FIX,
                         FORETELL, HELP, NO_OPPOSITE, NOW, RENAME, RETURN, RUN, UNDO, VWAP, WHOLE, Line, Ready)
from .pieces import Cutter, Piece, Subject
from .wishes import Condition, Request, Unread, Wish
from .work import ending

_OBJECT = ("을", "를")
_TOPIC = ("은", "는")
_AIM = ("으로", "로")
_TOWARD = ("으로", "로", "까지", "에")  # "7만 원으로 오르면"의 7만 원은 가격이고, "5천 원 오르면"의 5천 원은 움직인 폭이다
_DRAWN = ("highlight", "mark", "alert")
_WITH = ("", "과", "와", "랑", "이랑", "하고", "이나", "나")
# 남아도 알릴 필요가 없는 조각
_QUIET = ("filler", "vague", "joint", "stop", "comma", "any", "instead", "also", "fresh", "afresh", "action", "unfilled",
          "ahead", "about", "opposite", "more")
_STRANGE = ("unknown", "not_yet", "aside", "other_color", "no_theme", "sold", "unmet")
_HOPELESS = ("not_yet", "no_theme", "sold", "unmet")  # 이런 말이 든 조건은 나머지만 옮기면 뜻이 달라진다
# 조건이나 값이 되었어야 하는 조각
_PARTS = ("measure", "average", "extreme", "pair", "basis", "compare", "span", "place")
_ABOUT = ("이", "가", "은", "는", "의", "을", "를", "보다", "도", "와", "과", "랑", "이랑", "하고")  # 모르는 말에 이런 조사가 붙었으면 조건의 뜻이 달라진다
_CHARTS = ("칠하기", "표시하기", "알리기")
_NAMES = ("name", "suppliers", "this_stock")  # 사고팔 수 있는 것을 부르는 조각
_STEPS = {"늘리기": 1, "줄이기": -1}
_EVEN = ("사기", "상관없기")  # "떨어져도", "오후에도" 뒤에 이런 말이 오면 막는 조건을 풀라는 말이다
_FOR_STOCKS = ("사기", "바꾸기", "정하기", "그리기", "칠하기", "표시하기")  # 어느 종목의 것인지 모르면 하지 않을 일
_TURNS_BACK = ("다가", "찍고")
_TRADES = ("사기", "팔기", "손익 팔기", "그만", "안 사기")
_OPEN, _CLOSE = Clock(9 * 60), Clock(15 * 60 + 20)  # 정규장이 열리는 시각과, 새로 살 수 있는 마지막 시각
_PACE_BARS = {"short": "5", "long": "20"}
_ONE_MINUTE = Amount(Decimal(1), "분")
_PEAK_CODES = {"high": ("@day_high", "highest("), "low": ("@day_low", "lowest(")}
_PEAK_LINES = dict(zip(_PEAK_CODES, EXTREMES.values(), strict=True))
_CLOSING = ("15:10", "15:19")  # "장 끝나기 전에" 팔 시간
_ONLY_THESE = "하나만 남기고 나머지를 모두 빼지는 못해요. '거래량 조건은 빼 줘'처럼 뺄 것을 말해 주세요."
_NOT_OPEN = "정규장은 9시에 열려요. 9시부터 3시 반 사이의 시각으로 말해 주세요."
_NO_RANGE = "정해진 시각 사이의 최고가나 최저가는 아직 쓸 수 없어요. '최근 30분 최고가'나 '오늘 최고가'처럼 말해 주세요."


def read(text: str, names: Names) -> Request:
    return _Reader(text, names).run()


class _Reader:
    def __init__(self, text: str, names: Names):
        self._names = names
        self._request = Request(text)
        if found := RENAME.search(text):  # 새 이름에 든 말까지 조건으로 읽지 않으려고 먼저 떼어 낸다
            self._request.wishes.append(Wish("rename", found[0], text=found["name"].strip()))
            text = f"{text[: found.start()]} {text[found.end() :]}"
        self._text = text
        self._request.talk = _talk(text)
        self._pieces = Cutter(text, names).run()
        self._eased = False  # 바로 앞의 일이 조건을 빼거나 푸는 것이었는지
        self._begun = 0  # 지금 읽는 말이 시작한 자리. 뜻 없는 말("지금 바로")까지 센다
        # 지금 말하고 있는 값: "RSI가 30 이하면 사고 70 넘으면 팔아", "10봉 평균이 30봉 평균 위로 가면 사고 아래로 가면 팔아"
        self._topic: tuple[list[Line], Subject | None] = ([], None)
        self._peaks: dict[str, Line] = {}  # 앞에서 말한 최고가와 최저가: "오늘 저점에서 2% 반등하면 사고 저점 다시 깨면 팔아"
        self._lost = ""  # 앞의 조건에서 종목 자리에 있던 모르는 말
        self._order: Wish | None = None  # 이 문장에서 앞서 말한 사는 규칙
        self._unfinished: list[Wish] = []  # 이 문장에서 사라는 말도 조건도 없이 끊은 주문: "현대차 5주, 기아 10주 3% 오르면 사 줘"
        self._drawn: Wish | None = None  # 이 문장에서 앞서 말한 표시나 알림
        self._titled: Subject | None = None  # "종목 한화시스템"처럼 이름만 적은 문장의 종목
        self._new_wish(Heard())

    def _new_wish(self, heard: Heard) -> None:
        """동사를 만나 바라는 일 하나가 끝났다. 말하던 종목만 이어진다."""
        self._heard = heard
        self._edge = ""  # "매수 시작을"이면 start, "끝은"이면 end
        self._ownerless = 0  # 끝에서부터 몇 개의 조건이 뒤에 나올 종목의 것일 수 있는지
        self._link = ""  # 마지막 조건이 뒤와 이어진 방식
        self._loose: list[Piece] = []  # 조건에 쓰이지 않고 남은 조각
        self._start: int | None = None
        self._closed = 0  # 마지막 조건이 끝난 자리
        self._new_clause()

    def _new_clause(self) -> None:
        """조건 하나가 끝났다."""
        fresh = Heard()
        self._heard.clause, self._heard.used, self._heard.named = fresh.clause, fresh.used, fresh.named
        self._values_first = False  # "3% 익절"처럼 값을 먼저 말했는지
        self._old = (0, 0, 0)  # "A 말고 B"에서 A에 든 재는 것, 값, 종목의 수
        self._from: Clock | None = None  # "9시부터"

    # ---- 차례로 읽기 -----------------------------------------------------------

    def run(self) -> Request:
        for at, piece in enumerate(self._pieces):
            if self._start is None and piece.kind not in _QUIET:
                self._start = piece.start
            following = self._pieces[at + 1] if at + 1 < len(self._pieces) else None
            if piece.kind == "name" and self._ends_order(piece.start, by_comma=False):
                self._cut_order(piece.start)
            elif piece.kind in ("name", "market") and self._ends_exits(piece.start):
                self._act("정하기", piece.start)
            self._heard.used.append(piece)
            handler: Callable[[Piece, Piece | None], None] | None = getattr(self, f"_on_{piece.kind}", None)
            if handler:
                handler(piece, following)
            if piece.josa == "에서" and self._deals_there(piece):  # "볼린저밴드 하단에서 사고 상단에서 팔아 줘"
                self._close(Piece("verb", piece.end, piece.end, "닿음", link="then"), "닿음")
        self._finish()
        self._own_exits()
        idle = all(w.kind == "alert" and not w.conditions and not w.own for w in self._request.wishes)  # "사용법 알려줘"
        if idle and not self._request.talk:
            self._request.talk = next((talk for talk, words in _IDLE_TALK if words.search(self._text)), "")
        return self._request

    def _deals_there(self, piece: Piece) -> bool:
        """선이나 값의 이름 뒤에 바로 사거나 팔라고 했는지. 그 값에 닿을 때를 말한 것이다."""
        rest = [p for p in self._pieces if p.start >= piece.end and p.kind not in ("amount", "filler")]
        return (piece.kind in ("measure", "average", "extreme", "band") and len(self._heard.clause.lines) == 1
                and bool(rest) and rest[0].kind == "action" and rest[0].data in _TRADES)

    def _on_stop(self, piece: Piece, following: Piece | None) -> None:
        kinds = {p.kind for p in self._heard.used if p.kind not in _QUIET}
        if following and kinds and kinds <= {"measure", "place"} and not self._heard.settled:
            return  # "거래량 기준이 너무 높다. 2배로 하자"의 앞 문장은 무엇의 이야기인지만 말했다
        if not (self._heard.conditions and self._text[piece.start : piece.end].isspace()):  # 조건 뒤에서 줄만 바꾸었으면 이어 읽는다
            self._finish()
            self._leave_bought(piece.end)
            self._order = self._drawn = None
            self._unfinished, self._begun = [], piece.end

    def _leave_bought(self, start: int) -> None:
        """ "3% 오르면 기아를 사 줘. 3% 오르면 현대차를 사 줘"의 뒷문장은 앞에서 산 기아의 이야기가 아니다."""
        whose = self._heard.subject
        rest = list(takewhile(lambda p: p.kind != "stop", (p for p in self._pieces if p.start >= start)))
        names = [p for p in rest if p.kind in (*_NAMES, "market")]
        ordered = names and all(p.josa in (*_OBJECT, "") for p in names) and any(p.kind == "action" and p.data == "사기" for p in rest)
        bought = any(w.kind == "buy" and w.target == whose for w in self._request.wishes)
        if ordered and bought and names[0].data != whose:
            self._heard.subject = None

    def _on_comma(self, piece: Piece, _: Piece | None) -> None:
        """ "거래량 3배 이상, RSI 30 이하면"의 앞부분처럼 동사 없이 끊은 조건. "→" 앞은 조건이고 뒤는 할 일이다."""
        link = "and" if self._text[piece.start] == "," else "then"
        if self._is_open():
            self._close(replace(piece, link=link), "이음")
        if self._ends_order(piece.end):
            self._cut_order(piece.start)
        elif self._ends_change(piece.end) or self._ends_exits(piece.end):
            self._act("정하기", piece.start)
        elif self._link:
            self._link = link

    def _ends_order(self, at: int, by_comma: bool = True) -> bool:
        """ "1% 떨어지면 5주, 2% 오르면 …"이나 "카카오 10주, 네이버 5주"처럼, 사라는 말 없이 양까지만 말하고 끊은 자리인지.

        "카카오 10주 네이버 5주"처럼 쉼표가 없으면 종목과 양을 거듭 말했을 때만 끊는다.
        """
        words = [p for p in self._heard.used if p.kind not in _QUIET]
        rest = [p for p in self._pieces if p.start >= at]
        rest = rest[: next((at for at, p in enumerate(rest) if p.kind == "action"), len(rest))]
        shares = [self._is_size(p) for p in rest]
        another = any(p.kind == "name" and share for p, share in zip(rest, shares[1:]))
        if by_comma and self._heard.conditions:
            another |= any(p.kind in ("verb", "copula", "place") for p in rest)
        sized = bool(words) and words[-1].kind == "amount" and words[-1].data.unit in ("주", "원")
        kinds = {p.kind for p in words}
        return sized and another and (kinds <= {"name", "amount"} if by_comma else kinds == {"name", "amount"})

    def _cut_order(self, end: int) -> None:
        """사라는 말 없이 끊은 주문. 조건을 아직 말하지 않았으면 뒤에 나오는 조건을 함께 쓴다."""
        already = len(self._request.wishes)
        self._act("사기", end)
        self._unfinished += [w for w in self._request.wishes[already:] if w.kind == "buy" and not w.conditions]

    def _ends_exits(self, at: int) -> bool:
        """ "기아 5주 사고 손절 1%, 현대차가 …"처럼 손절이나 익절의 값까지 말하고 다른 이야기로 넘어가는 자리인지."""
        heard = self._heard
        following = next((p for p in self._pieces if p.start >= at and p.kind != "filler"), None)
        if following and following.kind == "place" and following.data in EXITS:  # "기아는 손절 1%, 익절 3%"
            return False
        owners = [s.whose for s in heard.settings]
        others = (heard.conditions or heard.before or heard.size or heard.failed
                  or any(p.data not in owners for p in heard.named))
        told = all(s.new and s.place in EXITS for s in heard.settings) and {p.kind for p in heard.used} <= {
            "place", "amount", *_NAMES, *_QUIET}
        each = len(heard.settings) > 1 and following is not None and following.kind == "amount"  # "익절 손절 각각 5%, 2%로"
        return bool(heard.settings) and told and not others and not each and not self._lists_on(at)

    def _lists_on(self, at: int) -> bool:
        """ "손절은 기아 1%, 현대차 2%"의 쉼표처럼 다음 종목의 값이 이어지는지."""
        rest = [p for p in self._pieces if p.start >= at and p.kind != "filler"][:3]
        return (self._heard.settings[-1].whose is not None and [p.kind for p in rest[:2]] == ["name", "amount"]
                and _suits(self._heard.settings[-1].place, rest[1].data) and not _states(rest[2:]))

    def _ends_change(self, at: int) -> bool:
        """ "3배를 5배로, 손절은 2%로"의 쉼표처럼, 바꾸라는 말 하나가 끝나고 다음에 바꿀 곳이 나오는 자리인지."""
        heard = self._heard
        words = [p for p in heard.used if p.kind not in _QUIET]
        following = next((p for p in self._pieces if p.start >= at and p.kind != "filler"), None)
        pair = [p.kind for p in words] in (["amount", "amount"], ["name", "name"])
        swapped = pair and (heard.has("instead") or words[-1].josa in _AIM)
        rest = [p.kind for p in self._pieces if p.start >= at and p.kind != "filler"][:2]
        again = rest == ["amount", "amount"]  # "5봉을 10봉으로, 20봉을 60봉으로"
        return swapped and not heard.conditions and following is not None and (following.kind == "place" or again)

    def _on_ahead(self, piece: Piece, _: Piece | None) -> None:
        heard = self._heard
        then = next((p.data for p in self._pieces if p.start >= piece.end and p.kind == "action"), "")
        if heard.conditions and then in ("안 사기", "빼기"):  # "1% 오르면 5주 사는데 2시 이후로는 사지 마"
            self._act("사기", piece.end)
            return
        heard.size = heard.clause.take("주", "원")
        if heard.named and not heard.conditions and not heard.target:  # "한미반도체 살 건데 SK하이닉스가 …"
            heard.target = heard.named[-1].data

    def _on_further(self, piece: Piece, _: Piece | None) -> None:
        """ "2% 더 빠지면 손절"은 산 가격에서 2%다. 사거나 알릴 때는 어디에서 2%인지 알 수 없다."""
        self._heard.used[-1] = replace(piece, kind="filler", data=None) if self._sells(piece) else replace(
            piece, kind="not_yet", data="어느 가격에서 더 움직였을 때인지 알려 주세요. '시가보다 2% 떨어지면'이나 '10분 동안 1% 오르면'처럼요.")

    def _on_more(self, piece: Piece, _: Piece | None) -> None:
        self._heard.step = 1  # "5주 더 사 줘"

    def _is_open(self) -> bool:
        """동사만 없는 조건이 남아 있는지: "RSI 30 이하", "거래량 3배", "+3%"."""
        clause = self._heard.clause
        times = clause.lines and any(a.unit == "배" for a in clause.amounts)
        moved = any(a.signed and a.unit == "%" for a in clause.amounts)
        sided = clause.compare in ("위", "아래") and any(line.unit == "가격" for line in clause.lines)  # "20분선 위"
        return bool(times or moved or sided or clause.compare and clause.amounts) and not self._heard.settings

    # ---- 종목 -----------------------------------------------------------------

    def _on_name(self, piece: Piece, following: Piece | None) -> None:
        heard = self._heard
        ahead = [p for p in heard.used[:-1] if p.kind != "comma"]
        last = heard.named[-1] if heard.named else None
        if last and ahead and ahead[-1].kind == "joint" and ahead[-1].data == "or" and not last.josa:  # "기아 아니면 현대차가"
            ahead, last = ahead[:-1], replace(last, josa="나")
        swapping = last and not last.josa and piece.josa in _AIM and heard.used[-2].kind != "comma"  # "한미반도체 하이닉스로 바꿔"
        listed = last and ahead and ahead[-1].data == last.data and last.josa in _WITH and not swapping
        if listed and last.data.kind in ("stock", "stocks") and piece.data.kind == "stock":
            keys = last.data.key if last.data.kind == "stocks" else (last.data.key,)  # "한미반도체랑 리노공업을"
            piece = replace(piece, data=Subject("stocks", (*keys, piece.data.key)), start=last.start)
            heard.named.pop()
            either = [replace(last, kind="any", data=None)] if last.josa in ("나", "이나") else []  # "기아나 현대차가 오르면"
            heard.used[-len(heard.used) + heard.used.index(ahead[-1]) :] = [*either, piece]
        self._speak_of(piece.data, piece, following)

    def _on_suppliers(self, piece: Piece, following: Piece | None) -> None:
        """ "SK하이닉스 공급사"나, 앞에서 말한 종목의 "공급사"."""
        heard = self._heard
        of = heard.subject if heard.subject and heard.subject.kind == "stock" else None
        if heard.named and heard.named[-1].data == of:
            heard.named.pop()
        self._speak_of(Subject("suppliers", of.key if of else ""), piece, following)

    def _on_this_stock(self, piece: Piece, following: Piece | None) -> None:
        self._speak_of(self._heard.subject or Subject("chart"), piece, following)

    def _on_market(self, piece: Piece, following: Piece | None) -> None:
        self._speak_of(Subject("index", piece.data), piece, following)

    def _speak_of(self, subject: Subject, piece: Piece, following: Piece | None) -> None:
        heard = self._heard
        self._give_to(subject)
        self._lost = ""
        if heard.named and heard.named[-1].josa in _TOPIC and (piece.josa in ("이", "가") or not piece.josa and subject.kind == "index"):
            heard.target = heard.named.pop().data  # "한미반도체는 SK하이닉스가 3% 오르면 사 줘"
        heard.named.append(replace(piece, data=subject))
        counted = following is not None and following.kind == "amount" and following.data.unit in ("주", "원", "종목")
        if counted and following.data.unit == "원" and _states([p for p in self._pieces if p.start >= following.end][:1]):
            counted = False  # "한미반도체 5만원 돌파하면"의 5만원은 살 금액이 아니다
        ordered = following is not None and following.kind == "action" and following.data in ("사기", "팔기")
        heard.also |= piece.josa == "도" and (counted or ordered)
        if piece.josa in _OBJECT or piece.josa in ("", "도") and (counted or ordered):
            heard.target = subject
            heard.subject = heard.subject or subject
        else:
            heard.subject = subject

    def _give_to(self, subject: Subject) -> None:
        """ "거래량이 3배로 늘고 최고가를 넘은 공급사": 꾸미는 말 바로 뒤에 온 종목이 앞 조건들의 주인이다."""
        if subject.kind == "index" or not self._ownerless or self._link != "noun":
            return
        conditions = self._heard.conditions
        first = len(conditions) - self._ownerless
        conditions[first:] = [replace(c, subject=subject) for c in conditions[first:]]
        self._ownerless = 0

    # ---- 값 -------------------------------------------------------------------

    def _on_measure(self, piece: Piece, _: Piece | None) -> None:
        line, clause = piece.data, self._heard.clause
        if line.code.startswith("rsi(") and (bars := clause.take("봉")):  # "9봉 RSI"
            line = replace(line, code=re.sub(r"\d+(?=\)$)", bars.code, line.code))
        before = self._heard.used[-2].data if len(self._heard.used) > 1 else None
        if line.unit in ("수량", "금액") and before == _ONE_MINUTE and before in clause.amounts:  # "1분 거래량"은 봉 하나의 거래량이다
            clause.amounts.remove(before)
        self._remember_peak(line)
        clause.lines.append(line)

    def _remember_peak(self, line: Line) -> None:
        for side, codes in _PEAK_CODES.items():
            if line.code.startswith(codes):
                self._peaks[side] = line

    def _on_band(self, piece: Piece, _: Piece | None) -> None:
        if re.search("볼린저|볼밴", self._text):
            self._heard.clause.lines.append(piece.data)
            self._heard.used[-1] = replace(piece, kind="measure")
        else:
            self._heard.used[-1] = replace(piece, kind="unknown", data=None)

    def _on_amount(self, piece: Piece, following: Piece | None) -> None:
        heard, amount = self._heard, piece.data
        if amount.unit == "종목" and (piece.josa in ("이", "가") or following and following.kind == "compare"):
            heard.clause.many = int(amount.value)  # "3종목 이상이 오르면"
        elif not (heard.clause.back and amount in heard.clause.amounts):  # "30 아래로 갔다가 30 위로"의 30은 하나다
            heard.clause.amounts.append(amount)
        before = heard.used[-2] if len(heard.used) > 1 else None
        if piece.josa in _WITH[1:-2] and following and following.kind in ("measure", "ready", "market") and self._is_open():
            self._close(replace(piece, link="and"), "이음")  # "거래량 3배랑 RSI 30 이하면"
            return
        if amount.unit in ("원", "%"):
            heard.clause.toward = piece.josa in (_TOWARD if amount.unit == "원" else ("보다",))
        last = heard.settings[-1] if heard.settings else None
        aimed = piece.josa in AIMS
        if before and before.kind == "about" and before.data == "팔기" and amount.unit == "%" and not amount.signed:
            heard.settings.append(Setting("take_profit", new=amount))  # "매도는 5%, 손절은 2%"
        elif (last and before and before.kind == "name" and not self._values_first and (last.new is None or last.whose)
              and _suits(last.place, amount) and not _states([following])):  # "손절은 기아 1%, 현대차 2%"
            whose = heard.named[-1].data
            if last.new is None:
                last.new, last.whose, last.aimed = amount, whose, aimed
            else:
                heard.settings.append(Setting(last.place, new=amount, whose=whose, aimed=aimed))
        elif last and not self._values_first and self._is_for_setting(amount, before):
            last.old, last.new, last.aimed = last.new, amount, aimed
            for s in heard.settings[:-1]:  # "손절이랑 익절 둘 다 2%로"
                if s.new is None and not heard.has("instead"):
                    s.new, s.aimed = amount, aimed

    def _is_for_setting(self, amount: Amount, before: Piece | None) -> bool:
        """ "손절을 2%에서 3%로"의 두 값처럼, 앞에서 말한 고칠 곳에 넣을 값인지."""
        if before and before.kind == "place" and amount.unit != "주":
            return True
        return not self._moved_on() and _suits(self._heard.settings[-1].place, amount)

    def _moved_on(self) -> bool:
        """ "손절 2%로 하고 삼성전자가 3% 오르면"의 3%처럼, 값을 정한 뒤 다른 이야기로 넘어갔는지."""
        if self._heard.settings[-1].new is None:
            return False
        used = self._heard.used
        places = [at for at, p in enumerate(used) if p.kind == "place"]  # 비어 있으면 그 뒤로 조건 하나가 끝났다
        return not places or any(
            p.kind in ("name", "market", "measure") or self._text[p.start : p.end] == "하고" for p in used[places[-1] :])

    def _on_place(self, piece: Piece, following: Piece | None) -> None:
        """고치거나 뺄 곳. 값은 앞에 오기도 하고("3% 익절") 뒤에 오기도 한다("익절은 3%")."""
        heard = self._heard
        sized = following is not None and following.kind == "amount" and following.data.unit == "주"  # "2% 떨어지면 손절 10주"
        headed = any(s.place in EXITS for s in heard.settings)  # "손절 2% 하락 / 익절 5% 상승"의 익절은 뒤의 5%의 것이다
        ends = piece.josa == "하고" or not piece.josa and (
            not following or sized or following.kind in ("comma", "stop", "joint") or not headed and self._starts(following))  # "2% 떨어지면 손절하고"
        if piece.data in ("stop_loss", "take_profit") and heard.conditions and ends:  # "2% 떨어지면 손절"
            heard.used.remove(piece)
            self._act("손익 팔기", piece.end)
            return
        before = heard.used[-2] if len(heard.used) > 1 else None
        ahead = (before is not None and before.kind == "amount" and before.josa in ("", "에", "에서")
                 and _suits(piece.data, before.data) and any(before.data is a for a in heard.clause.amounts)
                 and all(before.data is not s.new for s in heard.settings))
        again = piece.josa in _OBJECT or piece.josa in ("은", "는") and following is not None and following.kind == "amount"
        self._values_first = ahead and not again  # "2% 손절을 3%로", "3% 익절은 5%로"에는 새 값이 뒤에 또 온다
        spoken = [p for p in heard.used[:-1] if p.kind != "filler"][: -1 if ahead else None]  # "기아 5% 익절"
        last = heard.named[-1] if heard.named else None
        owned = last and spoken[-1:] and spoken[-1].start == last.start and last.data.kind != "index"  # "기아 손절은 1%"
        owned = owned or last and heard.settings and heard.settings[-1].whose == last.data  # "기아 손절은 1%, 익절은 3%"
        new, whose = before.data if ahead else None, last.data if owned else None
        heard.settings.append(Setting(piece.data, new=new, whose=whose))

    def _starts(self, value: Piece) -> bool:
        """ "5% 넘으면 익절 2% 넘으면 손절"의 2%처럼, 이 값에서 다음 조건이 시작하는지."""
        return value.kind == "amount" and _states([p for p in self._pieces if p.start >= value.end and p.kind != "filler"][:1])

    def _on_span(self, piece: Piece, _: Piece | None) -> None:
        """기간 뒤의 말. "…하면 10분 안에"는 기다리는 시간이고, 앞에 조건이 없으면 "10분 동안"과 같다."""
        heard = self._heard
        amount = heard.clause.amounts.pop()
        if piece.data == "안에" and heard.conditions and not heard.window and (not heard.named or self._link == "then"):
            heard.before, heard.conditions, heard.window, self._ownerless = heard.conditions, [], amount, 0
            named = heard.named
            self._new_clause()
            heard.named = named
        elif piece.data == "뒤에":
            heard.after = amount
        else:
            heard.clause.period = amount

    def _on_average(self, piece: Piece, _: Piece | None) -> None:
        clause, bars = self._heard.clause, self._bars()
        paces = [p.data for p in self._heard.used[-2:-1] if p.kind == "pace"]
        if paces and clause.unsized:
            clause.lines.append(_with_bars(piece.data, _PACE_BARS[paces[0]]))
        elif clause.lines and clause.lines[0].unit in ("수량", "금액"):  # "거래량이 20봉 평균의 2배"
            clause.base_bars = int(bars) if bars.isdigit() else USUAL_BARS
        elif clause.unsized and _MEAN_PRICE.fullmatch(self._text[piece.start : piece.end].removesuffix(piece.josa)):
            clause.lines.append(VWAP)
        else:
            clause.lines.append(_with_bars(piece.data, bars))
            while not clause.compare and bars.isdigit() and (more := clause.take("봉")):  # "20봉 60봉 이평선 그려 줘"
                clause.lines.append(_with_bars(piece.data, more.code))

    def _on_extreme(self, piece: Piece, _: Piece | None) -> None:
        clause = self._heard.clause
        sized = not clause.unsized
        line = _with_bars(piece.data, self._bars())
        side = next(side for side, codes in _PEAK_CODES.items() if line.code.startswith(codes))
        if sized and clause.unsized and (told := self._told_peak(side)):
            clause.unsized, line = False, told
        self._remember_peak(line)
        clause.lines.append(line)

    def _told_peak(self, side: str) -> Line | None:
        """기간 없이 말한 최고가나 최저가. 앞에서 말한 것과 같은 동안의 것이다: "오늘 시가랑 고가", "20분 최고가를 넘으면 사고 최저가가 깨지면 팔아"."""
        today = {"high": DAY_HIGH, "low": DAY_LOW}[side]
        if any(line.code.startswith("@day_") for line in self._heard.clause.lines):
            return today
        told = self._peaks.get(side) or next(iter(self._peaks.values()), None)
        if told is None or side in self._peaks:
            return told
        return today if told.code.startswith("@day_") else _with_bars(_PEAK_LINES[side], told.code[told.code.rindex(" ") + 1 : -1])

    def _bars(self) -> str:
        """앞에서 말한 기간을 봉 수로. "20분"은 봉의 길이에 따라 달라지므로 <20분> 으로 남긴다."""
        clause = self._heard.clause
        before = self._heard.used[-2].data if len(self._heard.used) > 1 else None
        near = before if before in clause.amounts and before.unit in ("봉", "분") else None  # "20봉 말고 60봉 평균"
        if near and not clause.period:
            clause.amounts.remove(near)
        found = clause.period or near or clause.take("봉", "분", *([""] if before in clause.amounts else []))  # "20이평"
        clause.period = None
        if found is None:
            clause.unsized = True
            return str(USUAL_BARS)
        return f"<{found.code.rstrip('m')}분>" if found.unit == "분" else found.code

    def _on_basis(self, piece: Piece, _: Piece | None) -> None:
        self._heard.clause.base = piece.data

    def _on_pair(self, piece: Piece, _: Piece | None) -> None:
        self._heard.clause.lines += piece.data

    def _on_compare(self, piece: Piece, _: Piece | None) -> None:
        heard, clause = self._heard, self._heard.clause
        clause.toward |= piece.josa in _TOWARD  # "10만 원 이하로 떨어지면"
        before = heard.used[-2] if len(heard.used) > 1 else None
        if before and before.kind == "amount" and before.data.unit == "종목":
            return
        if piece.data == "사이" and len(clause.amounts) > 1:  # "RSI가 30에서 50 사이면"
            clause.compare, clause.cap = ">=", ("<=", clause.amounts.pop())
        elif piece.data in ("<=", "<") and clause.compare in (">=", ">") and len(clause.amounts) > 1:  # "3% 이상 5% 이하"
            clause.cap = (piece.data, clause.amounts.pop())
        elif piece.data in (">=", ">") and clause.compare in ("<=", "<") and len(clause.amounts) > 1:  # "5% 이하 3% 이상"
            clause.compare, clause.cap = piece.data, (clause.compare, clause.amounts.pop(-2))
        else:
            clause.compare = piece.data

    def _on_instead(self, piece: Piece, _: Piece | None) -> None:
        """ "최고가를 넘을 때 말고 RSI가 …"처럼 조건을 끝까지 말한 뒤면 그 조건들이 A다."""
        heard = self._heard
        if heard.conditions and all(p.kind in _QUIET for p in heard.used):
            heard.gone += heard.before + heard.conditions
            heard.conditions, heard.before, heard.window = [], [], None
            self._ownerless, self._link = 0, ""
        self._old = (len(heard.clause.lines), len(heard.clause.amounts), len(heard.named))

    def _drop_old(self, said: str) -> None:
        """ "A 말고 B일 때만"의 A. 숫자면 B의 숫자만 남긴다. "거래량 조건 말고"나 "코스피 말고"면 그 조건을 빼 달라는 말이다."""
        clause, (lines, amounts, names) = self._heard.clause, self._old
        old = clause.amounts[:amounts]
        del clause.amounts[:amounts]
        if amounts and (not lines or lines == len(clause.lines)):  # "거래량 3배 말고 RSI 30 이하"면 거래량 조건을 뺀다
            extreme = next((_EXTREMES[line.code] for line in clause.lines if line.code in _EXTREMES), None)
            if extreme and any(a.unit in ("봉", "분") for a in old):  # "최근 20봉 말고 오늘 최고가를 넘으면"
                self._heard.dropped.append(Wish("remove", said, place="condition", line=extreme))
            return
        indexes = [p for p in self._heard.named[:names] if p.data.kind == "index"]
        self._heard.named = [p for p in self._heard.named if p not in indexes]
        stocks = [p for p in self._heard.named if p.data.kind == "stock"]
        if names and len(stocks) == 2 and stocks[0] in self._heard.named[:names]:  # "SK하이닉스 말고 삼성전자가 오를 때"
            self._heard.named.remove(stocks[0])
            self._heard.swapped.append(Wish("swap", said, subject=stocks[0].data, target=stocks[1].data))
        gone = [Wish("remove", said, place="condition", line=line) for line in clause.lines[:lines]]
        del clause.lines[:lines]
        self._heard.dropped += gone + [Wish("remove", said, place="condition", subject=p.data) for p in indexes]

    def _on_vague(self, piece: Piece, _: Piece | None) -> None:
        self._heard.clause.vague = True

    def _on_filler(self, piece: Piece, _: Piece | None) -> None:
        """이미 있는 조건과 새 조건을 함께 말했는지. "3% 오르는 조건이 맞으면"의 조건은 방금 말한 것이다."""
        heard = self._heard
        then = next((p.data for p in self._pieces if p.start >= piece.end and p.kind == "action"), "")
        kept = then == "그대로 두기" or then.startswith("안 ")
        if self._text[piece.start : piece.end] == "하고" and len(heard.used) > 1 and heard.used[-2].josa in AIMS:
            spoken = [p.kind for p in heard.used[:-1] if p.kind not in _QUIET]
            placed = any(p.kind == "place" for p in self._pieces if p.start >= piece.end)
            if kept or spoken == ["amount"] and placed:  # "그거 2%로 하고 손절은 3%로"
                heard.used.pop()  # "손절을 2%로 하고 익절은 그대로 둬"의 앞은 바꾸라는 말이다
                self._act("정하기" if kept else "바꾸기", piece.start)
                return
        if piece.data in ("both", "either"):
            heard.joined = piece.data
        elif piece.data in _DRAWN and not heard.conditions:  # "칠한 곳에서 코스피가 오르면"
            heard.joined = "drawn"
        elif piece.data == "met" and not heard.conditions:  # "조건이 맞을 때 코스피가 오르면"
            heard.joined = "both"
        elif piece.data == "met" and self._link in ("and", "or"):  # "코스피가 오르고 조건이 맞으면"
            heard.joined = "both" if self._link == "and" else "either"

    def _on_text(self, piece: Piece, following: Piece | None) -> None:
        """ "“거래량 급증” 조건이 맞으면"의 따옴표는 알릴 말이 아니라 어느 조건인지를 가리킨다."""
        if following and following.kind == "filler" and following.data in ("own", "met"):
            self._heard.which = piece.data
            self._heard.used.remove(piece)

    # ---- 시각 -----------------------------------------------------------------

    def _on_edge(self, piece: Piece, _: Piece | None) -> None:
        self._edge = piece.data
        self._heard.used.remove(piece)
        self._heard.edged = True

    def _on_clock(self, piece: Piece, following: Piece | None) -> None:
        """ "9시 5분부터 2시 50분까지", "10시 전에", "10시 이후에", "10시가 되면"."""
        clock, side = piece.data
        since = side == "when"
        edge, self._edge = self._edge, ""
        if edge and not (edge == "end" and side == "before"):  # "매수 시작을 10시로", "끝은 3시로"
            side = "after" if edge == "start" else "until"
        if side in ("when", "just"):  # "3시 되기 직전에"는 2시 59분에 닫히는 봉이다
            clock, side = Clock(clock.minute - (side == "just")), "at"
        early = clock.minute < _OPEN.minute + (side == "before") and side != "after"  # "새벽 3시에 팔아 줘", "9시 전에"
        if early or self._names_range(piece):
            self._heard.used[-1] = replace(piece, kind="not_yet", data=_NOT_OPEN if early else _NO_RANGE)
            self._from = None
            return
        if following and following.kind == "clock" and piece.josa in _OBJECT:  # "11시를 1시로"의 11시
            self._heard.gone.append(Condition(f'between_time("{clock.code}", "<{clock.code}>")', self._cut([piece])))
            self._heard.used.remove(piece)
            return
        if following and following.kind == "clock" and side in ("after", "at") and not edge:
            self._from = clock
            return
        if self._from:
            start, end = self._from, clock
        elif side == "before":  # 그 시각에 닫힌 봉으로 사면 그 시각을 넘긴다
            start, end = _OPEN, Clock(clock.minute - 1)
        else:
            start, end = (_OPEN, clock) if side == "until" else (clock, _CLOSE)
        only = side == "at" and self._from is None
        if only and clock == _OPEN:  # 9시에 닫히는 봉은 없다. 첫 봉은 9시 1분에 닫힌다
            start = clock = Clock(clock.minute + 1)
        self._from = None
        unsaid = "start" if start is _OPEN else "end" if end is _CLOSE and side == "after" else ""
        self._add_time(start.code, f"<{clock.code}>" if only else end.code, piece, unsaid, since=since)

    def _names_range(self, clock: Piece) -> bool:
        """ "9시부터 9시 30분까지의 최고가"처럼 시각이 거래할 시간이 아니라 최고가를 잴 시간인지."""
        rest = [p for p in self._pieces if p.start >= clock.end and self._text[p.start : p.end] != "의"]
        joined = self._text[clock.start : rest[0].start].rstrip().endswith("의") if rest else False
        return joined and (rest[0].kind == "extreme" or rest[0].kind == "measure" and rest[0].data.unit == "가격")

    def _on_day_part(self, piece: Piece, following: Piece | None) -> None:
        """ "점심시간 11시 반부터 1시까지"의 점심시간은 뒤에 말한 시간의 이름일 뿐이다."""
        if following and following.kind == "clock" and not _SIDED.search(self._text[piece.start : piece.end]):
            self._heard.used[-1] = replace(piece, kind="filler", data=None)
        else:
            self._add_time(*piece.data, piece)

    def _on_closing(self, piece: Piece, _: Piece | None) -> None:
        self._add_time(*_CLOSING, piece)

    def _add_time(self, start: str, end: str, piece: Piece, unsaid: str = "", since: bool = False) -> None:
        heard = self._heard
        heard.used = [p for p in heard.used if p.kind != "clock" and p is not piece]
        made = Condition(f'between_time("{start}", "{end}")', self._cut([piece]), unsaid=unsaid, since=since)
        self._ownerless = 0
        if made.said.endswith("도") and self._deed(piece) in _EVEN:  # "오후에도 사 줘"
            heard.even.append(made)
            return
        last = heard.conditions[-1] if heard.conditions and heard.conditions[-1].is_time else None
        if last and (last.unsaid, unsaid) == ("end", "start") and _clocks(last)[0] <= _clocks(made)[1]:  # "9시 반 이후 11시 이전"
            code = f'between_time("{_clocks(last)[0]}", "{_clocks(made)[1]}")'
            heard.conditions[-1] = Condition(code, f"{last.said} {made.said}")
            return
        if last and (_clocks(last)[1] < _clocks(made)[0] or _clocks(made)[1] < _clocks(last)[0]):  # "10시 전이랑 2시 이후에는"
            heard.conditions[-1] = replace(last, joint="or")
        heard.conditions.append(made)

    # ---- 조건 -----------------------------------------------------------------

    def _on_verb(self, piece: Piece, _: Piece | None) -> None:
        if self._text[piece.start : piece.end].endswith(_TURNS_BACK):  # "30 아래로 떨어졌다가 올라오면"은 올라오는 순간이다
            clause = self._heard.clause
            clause.compare, clause.back = "", (len(clause.lines), len(clause.amounts))
        elif piece.data == "일어남" and self._link == "noun" and self._heard.conditions and not self._heard.clause.lines:
            return  # "5% 오른 종목 나오면 알려 줘"의 "나오면"은 앞에서 다 말한 조건이다
        elif piece.link:
            self._close(piece, piece.data)

    def _on_copula(self, piece: Piece, _: Piece | None) -> None:
        clause = self._heard.clause
        spoken = [p for p in self._heard.used[:-1] if p.kind not in _QUIET]
        if piece.link == "and" and spoken and self._is_size(spoken[-1]) and not (clause.lines or clause.compare or len(clause.amounts) > 1):
            self._heard.used.pop()
            self._finish()  # "10주씩이고 손절은 3%로"의 10주는 조건이 아니라 사는 양이다
            return
        if piece.negated and clause.amounts and not clause.compare:  # "2배가 안 되면"은 2배보다 적을 때다
            clause.compare, piece = "<", replace(piece, negated=False)
        self._close(piece, "이음")

    def _on_ready(self, piece: Piece, _: Piece | None) -> None:
        """골든크로스처럼 그대로 조건이 되는 말. "나오면"이나 "구간에 들어가면"이 뒤따르면 그 말까지 읽는다."""
        following = next((p for p in self._pieces if p.start >= piece.end and p.kind != "filler"), None)
        inside = piece.josa == "에서" and piece.data.code in ("@close > @open", "@close < @open")  # "음봉에서 터진 건"
        if inside or not following or following.kind not in ("verb", "copula"):
            self._close(replace(piece, link="and" if inside else "then"), "일어남")

    def _close(self, piece: Piece, verb: str) -> None:
        """동사를 만났다. 모은 말로 조건을 만들고, 만들 수 없으면 까닭과 함께 옮기지 못한 말로 적는다."""
        heard = self._heard
        verb = self._untied() if verb == "이음" else verb
        heard.worded = heard.quoted
        heard.links.append(piece.link)
        self._set_aside_order(piece, verb)
        settled = [s.new for s in heard.settings]
        free = {a.unit for a in heard.clause.amounts if all(a is not value for value in settled)}
        heard.clause.amounts = [  # "손절 2%로 하고 3% 오르면"의 조건은 3%만 쓴다
            a for a in heard.clause.amounts if a.unit not in free or all(a is not value for value in settled)]
        amounts = list(heard.clause.amounts)
        heard.clause.selling = self._sells(piece)
        heard.clause.exit = "" if piece.link == "or" or any(c.move or piece.negated and c.held for c in heard.conditions) else self._exit(piece)
        heard.clause.again = any(self._text[p.start : p.end] == "다시" for p in heard.used)
        spoken = self._text[piece.start : piece.end]
        heard.clause.pierced, heard.clause.upward = _PIERCED.search(spoken) is not None, _UPWARD.search(spoken) is not None
        heard.clause.broken = verb == "깨짐" and _BROKEN.match(spoken) is not None
        heard.clause.stays = "있" in spoken or _STATE.match(self._text, piece.end) is not None
        try:
            made = self._condition(piece, verb)
        except Unclear as why:
            heard.failed = True
            self._lose(heard.used, self._why(heard.used) or str(why))
        else:
            taken = [a for a in amounts if all(a is not left for left in heard.clause.amounts)]
            for s in heard.settings:  # "손절은 2% 떨어지면"의 2%는 조건이 이미 썼다
                s.spent |= any(s.new is a for a in taken)
            self._loose += [p for p in heard.used if p.kind in _STRANGE] + self._spare()
            if made and piece.even and self._deed(piece) in _EVEN:  # "코스피가 떨어져도 사 줘"는 떨어질 때 사라는 조건이 아니다
                heard.even.append(made)
            elif made:
                heard.conditions += [*filter(None, [heard.clause.waited]), *self._other_markets(made), made]
                self._ownerless = 0 if heard.named or piece.link == "then" else self._ownerless + 1
                self._link = piece.link
        self._closed = piece.end
        self._new_clause()

    def _no_way(self) -> bool:
        """ "2% 넘게 고꾸라지면"처럼 오르고 내리는 쪽을 말하는 자리의 말을 모르는지. 모르고 "2% 넘게"만 남기면 오른 때에 산다."""
        spoken = [p for p in self._heard.used if p.kind != "filler"]
        rates = [p for p in spoken if p.kind == "amount" and p.data.unit == "%"]
        return bool(rates) and not self._heard.clause.lines and any(
            p.kind == "compare" and then.kind == "unknown" for p, then in pairwise(spoken))

    def _untied(self) -> str:
        """이음말을 읽지 못한 동사. "2% 넘게 떨어진 채로 있으면"의 방향은 여기에만 있다. 버리면 오른 때에 사는 조건이 된다."""
        verb = "이음"
        for piece in self._heard.used:
            if piece.kind == "verb":  # "30 아래로 떨어졌다가"는 이미 지나간 방향이다
                verb = "이음" if self._text[piece.start : piece.end].endswith(_TURNS_BACK) else piece.data
        return verb

    def _set_aside_order(self, verb: Piece, said: str) -> None:
        """ "한미반도체 10주 SK하이닉스가 3% 오르면 사 줘"처럼 조건보다 먼저 말한 종목과 양을 떼어 둔다. 양은 조건의 값이 아니다."""
        heard, clause = self._heard, self._heard.clause
        at = next((n for n, (name, size) in enumerate(pairwise(heard.used))
                   if name.kind in _NAMES and self._is_size(size)), None)
        orders_only = [p.data for p in self._pieces if p.start >= verb.end and p.kind == "action"][:1] in ([], ["사기"])
        if at is None or not orders_only:
            return
        if _states(heard.used[at + 2 : at + 3]) and heard.used[at + 2].kind == "compare":
            return
        name, size = heard.used[at], heard.used[at + 1]
        counted = _SIZED.search(self._text[size.start : size.end])  # "10주씩", "50만 원어치"
        whole = (len(clause.amounts) > 1 or heard.has("ready") or said in ("오름", "급등", "내림", "급락")
                 or clause.lines and all(line.unit not in ("수량", "금액") for line in clause.lines))  # 이 양이 없어도 조건이 되는지
        if not counted and not whole:  # "삼성전자 10만 주 거래량 터지면"
            return
        clause.amounts = [a for a in clause.amounts if a is not size.data]
        heard.used.remove(size)
        heard.size = size.data
        heard.target = next((p.data for p in heard.named if p.start == name.start), heard.target)
        if not any(p.kind in (*_NAMES, "market") for p in heard.used[at + 1 :]):  # "카카오 5주는 2% 오르면"의 2%는 카카오의 것이다
            heard.subject = heard.target

    def _is_size(self, piece: Piece) -> bool:
        """사는 양일 수 있는 조각인지. "4만 원"은 가격이고 "50만 원어치"는 양이다."""
        if piece.kind != "amount" or piece.josa in ("이", "가", "보다"):
            return False
        worth = piece.data.unit == "원" and _SIZED.search(self._text[piece.start : piece.end])
        return piece.data.unit == "주" or bool(worth)

    def _sells(self, verb: Piece) -> bool:
        """이 조건 다음에 나오는 할 일이 파는 것인지."""
        return self._deed(verb) in ("팔기", "손익 팔기", "고쳐 내기", "stop_loss", "take_profit")

    def _exit(self, verb: Piece) -> str:
        """이 조건이 손절이나 익절의 것이면 그 규칙의 이름. 규칙은 "2% 떨어지면 손절"처럼 뒤에 오거나 "손절은 2% 떨어지면"처럼 앞에 온다.

        "3% 오르면 손절을 1%로 바꿔 줘"의 손절은 고칠 곳이다.
        """
        rule = self._heard.settings[-1] if self._heard.settings else None
        if rule and rule.place in ("stop_loss", "take_profit") and (rule.new is None or any(a is rule.new for a in self._heard.clause.amounts)):
            return rule.place
        done = self._done(verb)
        if done is None or done.josa not in ("", "하고") or any(p.kind == "stop" and verb.end <= p.start < done.start for p in self._pieces):
            return ""
        after = [p for p in self._pieces if p.start >= done.end and p.kind not in ("filler", "joint", "comma")][:3]
        if [p.kind for p in after] in (["amount"], ["amount", "place", "amount"], ["amount", "action", "amount"]) and after[0].data.unit == "%":
            return ""  # "3% 상승 / 손절 2% / 익절 5%"의 손절은 2%의 것이다. 3%에 손절하라는 말이 아니다
        if done.data == "손익 팔기":
            return "stop_loss" if "손절" in self._text[done.start : done.end] else "take_profit"
        return done.data if done.data in ("stop_loss", "take_profit") else ""

    def _deed(self, after: Piece) -> str:
        """이 조각 다음에 처음 나오는 할 일."""
        done = self._done(after)
        return done.data if done else ""

    def _done(self, after: Piece) -> Piece | None:
        return next((p for p in self._pieces if p.start >= after.end and p.kind in ("action", "place")), None)

    def _condition(self, piece: Piece, verb: str) -> Condition | None:
        """조각들로 조건 하나를. 하루 손실이나 최대 매수 가격이면 조건이 아니라 바라는 일로 적고 None."""
        heard, clause = self._heard, self._heard.clause
        said = self._cut([p for p in heard.used if p.kind not in ("filler", "joint", "comma")])
        joint = "or" if piece.link == "or" else "and"
        strange = [p for p in heard.used if p.kind == "unknown"]
        if any(heard.has(kind) for kind in _HOPELESS) or any(p.josa in _ABOUT for p in strange) \
                or strange and not heard.named or verb == "이음" and self._no_way() \
                or any(p.kind == "unknown" and then.kind == "amount" for p, then in pairwise(heard.used)):  # "이격도 105"
            self._lost = next((self._text[p.start : p.end].removesuffix(p.josa) for p in strange if p.josa in ("이", "가")), "")
            raise Unclear  # 무엇의 이야기인지 모르는 조건은 짐작하지 않고 통째로 남긴다: "엔비디아 오르면"
        if self._lost and not heard.named and clause.base not in ("산 가격", "산 뒤"):  # "하이닉수가 3% 오르고 거래량이 3배면"
            raise Unclear(f"앞에서 말한 ‘{self._lost}’의 조건인 것 같아서 넣지 않았어요.")
        if heard.has("pair"):
            raise Unclear("볼린저밴드의 상단인지 하단인지 알려 주세요.")
        if heard.has("rank"):
            raise Unclear("몇 번째로 많은지는 조건으로 쓸 수 없고, 묶음에서 살 종목을 고를 때만 쓸 수 있어요.")
        moved = any(a.unit == "%" for a in clause.amounts) or not clause.amounts and verb in ("오름", "내림")
        if clause.base == "산 뒤" and moved:  # "매수 후 4% 상승하면", "사고 나서 떨어지면"
            clause.base = "산 가격"
        timed = any(a.unit == "분" for a in clause.amounts)
        if verb == "보유" and not timed:  # "기아를 들고 있으면", "들고 있는 거 3시에 팔아"
            whose = _only_stock(heard)
            if piece.link == "noun":
                heard.target, whose = heard.target or whose, None
            return Condition("not holding(@)" if piece.negated else "holding(@)", said, whose, joint=joint)
        kept = any(s.place == "max_hold" for s in heard.settings) and verb in ("넘음", "이음")  # "보유 시간 2시간 넘으면"
        if clause.base == "산 뒤" or (verb in ("지남", "보유") or kept) and timed:
            held = clause.take("분") or heard.after
            if held is None:
                raise Unclear("산 뒤로 몇 분이 지나면 팔지 알려 주세요.")
            return Condition(f"position(@).held >= {held.code}", said, _only_stock(heard), joint=joint, held=held)
        if clause.base == "신호 가격" or verb == "비쌈":
            rate = clause.take("%")
            if rate is None:
                raise Unclear("몇 % 넘게 비싸지면 사지 않을지 알려 주세요.")
            self._request.wishes.append(Wish("max_slip", said, amount=rate, target=_only_stock(heard)))
            heard.answered = True
            return None
        if verb == "잃음" or any(s.place == "daily_loss_limit" for s in heard.settings):
            return self._loss(said, joint)
        if verb == "얻음" and any(a.unit == "원" for a in clause.amounts):
            raise Unclear("번 돈을 금액으로 세는 조건은 없어요. '3% 오르면 팔아 줘'처럼 비율로 말해 주세요.")
        if verb == "얻음":  # "5% 먹으면"
            clause.base, verb = "산 가격", "오름"
        self._drop_old(said)
        listed = all(p.data.kind == "index" and p.josa in _WITH for p in heard.named[:-1])  # "코스피나 코스닥이 오르면"
        if not listed and len({p.data for p in heard.named if p.josa not in _OBJECT and p.data != heard.target}) > 1:
            raise Unclear("두 종목을 서로 견주는 조건은 아직 옮기지 못해요.")
        if clause.selling and piece.negated and (waited := self._waited()):
            when = self._cut([p for p in heard.used if p.data is waited or p.kind == "span"])
            clause.exit = ""  # "30분 안에 1% 안 오르면 손절"은 시간이 정하는 규칙이다. 손절로 읽으면 1%의 쪽이 뒤집힌다
            clause.base, clause.waited = "산 가격", Condition(f"position(@).held >= {waited.code}", when, _only_stock(heard), held=waited)
        subject = heard.subject if heard.named or heard.subject != heard.target else None
        if ready := next((p.data for p in heard.used if p.kind == "ready"), None):
            code, note = _filled(ready, heard)
            move, vague, bought = None, "", ""
        else:
            past = verb in ("넘음", "깨짐") or clause.compare in ("위", "아래")
            if past and not clause.lines and [a.unit for a in clause.amounts] == ["봉"]:  # "60봉 깨지면"
                clause.lines.append(_with_bars(AVERAGE, clause.take("봉").code))
            if not clause.lines and (again := self._still(verb)):
                clause.lines += again
                subject = subject if heard.named else self._topic[1]
            lines = list(clause.lines)
            built = build(clause, verb)
            code, move, vague, note, bought = built.code, built.move, built.vague, built.note, built.bought
            if clause.exit and move and not heard.named and piece.negated:  # "2% 못 넘으면 손절"은 언제까지인지 모르면 산 순간부터 맞는다
                raise Unclear("언제까지 기다릴지 알 수 없어요. '30분 지나도 1% 안 오르면 팔아 줘'처럼 시간을 함께 말해 주세요.")
            if clause.exit and move and not heard.named and (move < 0) != (clause.exit == "stop_loss"):  # "2% 오르면 손절"
                raise Unclear("산 가격보다 오르면 익절이고 내리면 손절이에요. 어느 쪽인지 다시 말해 주세요.")
            if clause.unsized and not note and f"{USUAL_BARS})" in code and not heard.has("pace"):
                note = f"봉 수를 말하지 않아서 최근 {USUAL_BARS}봉으로 봤어요."
            if clause.unsized and not note and heard.has("pace"):
                note = "봉 수를 말하지 않아서 짧은 평균은 5봉, 긴 평균은 20봉으로 봤어요."
            elif VWAP in lines and heard.has("average") and not note:
                note = "평균 가격은 오늘 평균 체결가(VWAP)로 봤어요."
            self._topic = (lines, subject) if lines else self._topic
        if subject and subject.kind == "index" and not heard.named and "@" in code.replace(CHANGE.code, ""):
            subject = None  # "코스닥이 오르거나 거래량이 2배면"의 거래량은 코스닥의 것이 아니다
        if subject and subject.kind == "index":
            if "@" in code.replace(CHANGE.code, ""):
                raise Unclear("코스피와 코스닥은 전날 대비 등락률만 조건으로 쓸 수 있어요.")
            code, move, bought = code.replace("@", f"{subject.key}."), None, ""
        if piece.negated:
            code, move, bought = opposite(code), None, bought and opposite(bought)
        every = any(ALL.fullmatch(self._text[p.start : p.end].removesuffix(p.josa)) for p in heard.used)
        return Condition(code, said, subject, joint, move, many=clause.many, vague=vague, note=note, bought=bought,
                         among="every" if every else "any" if heard.has("any") else "")

    def _waited(self) -> Amount | None:
        """ "사고 30분 안에 1% 안 오르면 팔아"의 30분. 산 때부터 센다. 지금부터 30분 전과 견주면 사자마자 판다.

        "10분 전보다", "최근 10분 동안"은 지금부터 거꾸로 센 것이고, 다른 종목이 움직인 시간은 산 때와 상관이 없다.
        """
        heard, clause = self._heard, self._heard.clause
        if clause.lines or clause.base not in ("", "산 가격") or any(p.data != heard.target for p in heard.named):
            return None
        waited = heard.after or clause.period
        if waited is None or waited.unit != "분" or any(self._text[p.start : p.end] == "최근" or p.data == "전보다" for p in heard.used):
            return None
        heard.after = clause.period = None
        return waited

    def _other_markets(self, made: Condition) -> list[Condition]:
        """ "코스피나 코스닥이 1% 오르면"의 코스피 쪽 조건. 코스닥 쪽은 made 다."""
        heard = self._heard
        if made.subject is None or made.subject.kind != "index":
            return []
        others = [p for p in heard.named if p.data.kind == "index" and p.data != made.subject]
        either = heard.has("any") or heard.has("joint", "or") or any(p.josa in ("나", "이나") for p in others)
        return [replace(made, subject=p.data, code=made.code.replace(f"{made.subject.key}.", f"{p.data.key}."),
                        joint="or" if either else "and") for p in others]

    def _still(self, verb: str) -> list[Line]:
        """앞에서 말하던 값을 이어 쓰는 조건이면 그 값. 숫자만 바꾸어 말했거나("70 넘으면") 방향만 바꾸어 말했다("아래로 뚫으면")."""
        clause, (lines, _) = self._heard.clause, self._topic
        if any(a.unit == "" for a in clause.amounts):
            return lines[:1]
        turned = not clause.amounts and not clause.base and (clause.compare in ("위", "아래") or verb in ("넘음", "깨짐"))
        return lines if turned and all(line.unit == "가격" for line in lines) else []

    def _loss(self, said: str, joint: str) -> Condition | None:
        """ "오늘 손실이 3만 원을 넘으면"은 뒤의 동사에 따라 한도가 되고, "2% 손해 보면"은 파는 조건이다."""
        self._heard.settings.clear()
        if amount := self._heard.clause.take("원"):
            self._heard.lost = amount
            return None
        rate = self._heard.clause.take("%")
        if rate is None:
            raise Unclear("얼마를 잃었을 때인지 알려 주세요.")
        return Condition(f"{RETURN.code} <= -{abs(rate.value)}%", said, joint=joint, move=-abs(rate.value))

    def _on_joint(self, piece: Piece, following: Piece | None) -> None:
        heard = self._heard
        lines = [p for p in heard.used if p.kind in ("measure", "average", "extreme")]
        shown = bool(heard.colors) or any(p.josa in _OBJECT for p in lines)
        # "20봉선 그리고 5만 원 넘으면 표시해 줘"의 20봉선은 조건을 말하다 만 것이 아니라 그리라는 것이다
        shown |= bool(lines) and heard.used[-2] is lines[-1] and following is not None and (
            following.kind == "amount" and following.data.unit in ("원", "%", ""))
        drawing = heard.clause.lines and shown and not heard.conditions and not heard.clause.compare
        if self._text[piece.start : piece.end] == "그리고" and drawing:  # "VWAP 선 보라색으로 그리고 …"는 그리라는 말이다
            heard.used[-1] = replace(piece, kind="action", data="그리기")
            self._on_action(heard.used[-1], following)
            return
        if self._is_open():  # "거래량 3배 그리고 RSI 30 이하면"
            self._close(replace(piece, link=piece.data), "이음")
        elif piece.data == "or" and self._heard.conditions:
            self._heard.conditions[-1] = replace(self._heard.conditions[-1], joint="or")

    def _on_unfilled(self, piece: Piece, _: Piece | None) -> None:
        self._heard.unfilled = True

    def _on_interval(self, piece: Piece, _: Piece | None) -> None:
        self._request.wishes.append(Wish("interval", self._cut([piece]), amount=piece.data))
        self._heard.used.remove(piece)  # 여기서 다 썼으므로 옮기지 못한 말로 남지 않는다
        self._heard.answered = True

    def _on_constitution(self, piece: Piece, _: Piece | None) -> None:
        self._request.talk = "constitution"

    def _on_color(self, piece: Piece, _: Piece | None) -> None:
        self._heard.colors.append((piece.data, len(self._heard.conditions)))

    def _on_also(self, piece: Piece, _: Piece | None) -> None:
        self._heard.also = True

    def _on_fresh(self, piece: Piece, _: Piece | None) -> None:
        self._heard.fresh = True

    def _on_afresh(self, piece: Piece, _: Piece | None) -> None:
        self._heard.afresh = True

    def _on_opposite(self, piece: Piece, _: Piece | None) -> None:
        if not self._request.wishes:
            self._heard.used[-1] = replace(piece, kind="not_yet", data=NO_OPPOSITE)

    def _on_about(self, piece: Piece, _: Piece | None) -> None:
        if self._heard.conditions:  # "매도는 3% 오를 때, 매수는 …"
            self._finish()
        self._heard.about = piece.data

    # ---- 바라는 일 --------------------------------------------------------------

    def _on_action(self, piece: Piece, following: Piece | None) -> None:
        heard = self._heard
        if piece.data == "남기기" and not (heard.named and heard.named[-1].josa == "만" and heard.named[-1].data.kind != "index"):
            rest = next((p for p in self._pieces if p.start >= piece.end and p.kind not in ("filler", "comma")), None)
            told = heard.clause.lines or heard.named or heard.settings
            if told and rest and (rest.kind, rest.data) != ("action", "빼기"):  # "손절만 남기고 익절은 빼 줘"
                self._new_wish(Heard(subject=heard.subject))
                return
            heard.used[-1] = replace(piece, kind="not_yet" if told else "unknown", data=_ONLY_THESE)  # "1주만 남기고 팔아"
            return
        if piece.data in ("안 정하기", "안 바꾸기") and heard.settings and following and following.kind == "amount":
            heard.used[-1] = replace(piece, kind="instead", data=None)  # "익절은 5%로 하지 말고 4%로 해 줘"
            self._on_instead(piece, following)
            return
        if self._excepts(piece):  # "점심시간 빼고 …하면 사 줘", "코스피가 떨어진 날은 하지 말고 …하면 사 줘"
            heard.used[-1] = piece = replace(piece, data="안 사기")
        shown = self._request.wishes and self._request.wishes[-1].kind in ("only_alert", *_DRAWN)
        if piece.data == "안 사기" and shown and not heard.conditions and not heard.named:
            self._new_wish(Heard(subject=heard.subject))  # "…하면 알려만 줘. 사지는 말고"의 뒤는 같은 말이다
            return
        if piece.data == "알리기" and heard.has("action", "안 사기", "안 팔기"):  # "사지 말고 알려 줘"
            heard.used[-1] = piece = replace(piece, data="알리기만")
        if piece.data in _STEPS:
            heard.step, piece = _STEPS[piece.data], replace(piece, data="바꾸기")
            heard.used[-1] = piece
        if piece.data == "안 사기" and self._names_another(piece):
            heard.used[-1] = replace(piece, kind="instead", data=None)  # "한미반도체는 사지 말고 테크윙을 사 줘"
            self._on_instead(piece, following)
            return
        if piece.data == "그대로 두기" or piece.data.startswith("안 "):
            heard.kept = self._kept(piece)
        if piece.data == "빼기":
            found = (kind for kind, words in DRAWN.items() if words.search(self._text[: piece.start]))
            heard.drawn = next(found, "")
        numbers = piece.data in ("바꾸기", "정하기") and not heard.clause.compare  # "거래량 조건을 5배로 바꿔"
        if self._is_open() and not numbers and piece.data != "들고 있기":
            spoken = [p for p in heard.used if p.kind not in ("filler", "action")]
            size = spoken[-1] if spoken[-1].kind == "amount" and spoken[-1].data.unit in ("주", "원") else None
            if size and len(heard.clause.amounts) > 1:  # "RSI 30 이하 10주 매수"의 10주는 조건이 아니라 사는 양이다
                heard.clause.amounts.remove(size.data)
                heard.used.remove(size)
            else:
                size = None
            self._close(replace(piece, link="then"), "이음")
            if size:
                heard.clause.amounts.append(size.data)
                heard.used += [size, piece]
        if not self._waits(piece):
            self._act(piece.data, piece.end)

    def _excepts(self, action: Piece) -> bool:
        """말한 때를 빼고 나머지 때에 사라는 말인지."""
        heard, said = self._heard, self._text[action.start : action.end]
        then = next((p.data for p in self._pieces if p.start >= action.end and p.kind == "action"), "")
        told = heard.conditions and not heard.settings and not heard.clause.lines and not heard.drawn
        if not told or then != "사기" or not said.endswith(("고", "곤", "는", "면")):
            return False
        when = _THAT_DAY.search(self._text[: action.start]) is not None  # "코스닥이 떨어지는 날은 빼고"
        return action.data == "안 정하기" or action.data == "빼기" and (when or all(c.is_time for c in heard.conditions))

    def _names_another(self, action: Piece) -> bool:
        """조건 없이 한 종목은 사지 말고 다른 종목을 사라는 말인지."""
        heard = self._heard
        rest = [p for p in self._pieces if p.start >= action.end and p.kind not in ("filler", "comma")]
        rest = [p.data if p.kind == "action" else p.kind for p in rest[:3]]
        one = len(heard.named) == 1 and heard.named[0].data.kind == "stock" and not heard.conditions
        return one and rest[:1] == ["name"] and rest[-1] in ("사기", "바꾸기") and rest[1:-1] in ([], ["amount"])

    def _kept(self, action: Piece) -> str:
        """ "손절은 그대로 두고"의 손절."""
        words = [p for p in self._heard.used[:-1] if p.kind not in ("comma", "joint", "stop")]
        if self._start is None or not words:
            return ""
        return self._text[self._start : words[-1].end].removesuffix(words[-1].josa).strip()

    def _waits(self, piece: Piece) -> bool:
        """ "3% 오르면 사지 말고 알려 줘", "안 팔리면 가격 고치지 말고 알려 줘": 앞의 말은 뒤의 동사가 쓴다."""
        if piece.data not in ("안 사기", "안 팔기", "안 고쳐 내기") or not self._text[: piece.end].endswith("고"):
            return False
        rest = [p for p in self._pieces if p.start >= piece.end and p.kind not in ("filler", "comma", "text")]
        waited = ("칠하기", "표시하기", "알리기", "알리기만", *(("그대로 두기",) if piece.data == "안 고쳐 내기" else ()))
        return bool(rest) and rest[0].kind == "action" and rest[0].data in waited

    def _act(self, action: str, end: int) -> None:
        """동사까지 읽은 말로 바라는 일을 만든다."""
        heard = self._heard
        if action == "빼기" and self._starts_over(end):  # "이거 다 지우고 기아가 3% 오르면 5주 사는 걸로 짜 줘"
            self._begun = end
            self._new_wish(Heard(fresh=True))
            return
        eased, self._eased = self._eased, action in ("빼기", "상관없기")
        if eased and action == "사기" and not heard.conditions and not heard.even and all(p.kind in _QUIET for p in heard.used):
            self._new_wish(Heard(subject=heard.subject))  # "코스피는 상관없이 사 줘"의 "사 줘"는 새로 하는 말이 아니다
            return
        if heard.conditions and heard.about and (action == "정하기" or (action, heard.about) == ("바꾸기", "팔기")):
            action = heard.about  # "매수는 2시까지만 해 줘", "매도는 5% 오를 때로 바꿔 줘"
        self._at_price(action)
        early = next((p for p in heard.used if p.kind == "not_yet" and p.data == BEFOREHAND), None)
        if early and action in ("사기", "팔기"):  # "2% 오르기 전에 사 줘"는 언제 살지 되묻는다
            heard.failed, heard.clause.amounts = True, []
            self._lose([p for p in heard.used if p.start <= early.start and p.kind not in _NAMES], BEFOREHAND)
            heard.used = [p for p in heard.used if p.start > early.start or p.kind in _NAMES]
        heard.failed |= bool(heard.own) and any(p.kind == "unknown" and p.josa in ("이", "가") for p in heard.used)  # "친구가 사면"
        heard.failed |= any(p.kind == "unknown" and self._unread_if(p) for p in heard.used)  # "차트가 예쁘면"
        plain = not (heard.unfilled or heard.conditions or heard.failed)
        bare = plain and all(p.kind in ("color", *_QUIET) for p in heard.used)
        if self._drawn and (bare and action in _CHARTS or plain and action == "사기" and not heard.has("place")):
            heard.conditions = list(self._drawn.conditions)  # "…하면 빨간색으로 표시하고 알려 줘", "…하면 알려 주고 10주 사 줘"
            heard.before, heard.window = self._drawn.before, self._drawn.window
        elif bare and action in _CHARTS and self._order and not heard.own:  # "…하면 10주 사고 노란색으로 칠해 줘"
            heard.used.insert(0, Piece("filler", heard.used[0].start, heard.used[0].start, "own"))
        start = heard.used[0].start if self._start is None else self._start
        heard.said = self._text[start:end].strip(" .!?\n")
        heard.tail = self._text[self._closed : end] if heard.conditions else ""
        heard.now = not heard.conditions and not heard.even and not heard.own and NOW.search(self._text[self._begun : end]) is not None
        heard.bought = re.search("종목|주식", self._text[self._begun : end]) is not None  # "종목을 테크윙으로 바꿔 줘"
        self._begun = end
        stopper = next((p.data for p in heard.used if p.kind == "not_yet"), None)
        numbers = action in _CHARTS and heard.has("instead") and not heard.conditions
        made: list[Wish] = []
        together: list[Wish] = []  # 같은 조건으로 함께 사는 주문들
        try:
            if stopper and (action in _TRADES or heard.own or heard.settings or stopper in (_ONLY_THESE, ALL_BUT)):  # "절반만 팔아 줘"를 모두 파는 규칙으로 옮기지 않는다
                raise Unclear(stopper)
            if action in _FOR_STOCKS and (piece := self._lost_stock(action)):  # "삼성전지도 5주 사 줘"로 지금 사는 종목의 양을 바꾸지 않는다
                lost = self._text[piece.start : piece.end].removesuffix(piece.josa)
                self._request.lost_name, self._request.lost_group = lost, piece.kind == "no_theme"
                raise Unclear(self._why([piece]) or f"‘{lost}’{ending(lost, '이/가')} 어떤 종목인지 몰라서 넣지 않았어요.")
            made = [w for wish in orders.wishes(action, heard) for w in self._for_owners(wish)]
        except Unclear as why:
            if heard.has("no_theme"):  # "급등주 잡아 줘"
                self._lose(heard.used, self._why(heard.used))
            else:
                self._request.unread.append(Unread(heard.said, stopper or str(why)))
        else:
            last = self._request.wishes[-1] if self._request.wishes else None
            together = [w for w in made if w.kind == "buy"]
            if together and action == "사기":
                together = self._join_orders(together)
            if action in _CHARTS and made and made[-1].conditions:
                self._drawn = made[-1]
            if made and last and (last.kind, last.place, made[0].place) == ("remove", "color", "color"):
                self._request.wishes.pop()  # "노란색 표시 지우고 파란색으로 해 줘"는 색을 바꾸는 것이다
                made[0].old_color = last.color
            if numbers and made and last and last.kind == made[0].place and not last.conditions and not last.text:
                self._request.wishes.pop()  # "알림도 70 말고 75에서 울리게"의 "알림도"
            if action == "그리기" and heard.clause.lines:  # "RSI 보여 주고 70 넘을 때 표시해 줘"의 70은 RSI다
                self._topic = (list(heard.clause.lines), heard.subject if heard.named else None)
            if action == "남기기":  # "기아는 빼고 현대차만 남겨 줘"의 앞부분은 같은 말이다
                self._request.wishes = [w for w in self._request.wishes if (w.kind, w.place) != ("remove", "stock")]
            if any(w.kind == "only_alert" for w in made):  # "매매는 하지 마. 알림만 줘"의 두 문장은 같은 말이다
                self._request.unread = [u for u in self._request.unread if u.why != orders.STOP_WHEN]
            self._request.wishes += [*(heard.swapped if made else []), *made]
            if action == "설명하기":  # "급증이라는 게 기준이 뭐야"에 모르는 말이 있어도 옮길 것은 없다
                heard.used, self._loose = [], [p for p in self._loose if p.start < start]
            self._leave(bool(made) or heard.failed or heard.answered, action in _TRADES)
        bought = {w.target for w in together}  # "한미반도체를 사고 2% 오르면 팔아"의 2%는 한미반도체의 것이다. 함께 산 것이 여럿이면 모두의 것이다
        subject = None if len(bought) > 1 else next(iter(bought), None) or heard.subject
        self._new_wish(Heard(subject=subject, also=heard.also, fresh=heard.fresh))

    def _starts_over(self, end: int) -> bool:
        """지금 코드를 통째로 지우고 새 규칙을 쓰라는 말의 앞부분인지."""
        heard = self._heard
        told = heard.conditions or heard.named or heard.settings or heard.clause.lines or heard.colors
        buys = any(p.kind == "action" and p.data == "사기" for p in self._pieces if p.start >= end)
        return buys and not told and WHOLE.search(self._text[self._begun : end].strip()) is not None

    def _at_price(self, action: str) -> None:
        """ "4만 원에 사서 5만 원에 팔아"의 금액은 양이 아니라 가격이고, "5%에 팔아"는 산 가격보다 그만큼 올랐을 때다."""
        heard = self._heard
        amounts = [p for p in heard.used if p.kind == "amount" and p.data in heard.clause.amounts]
        at = next((p for p in amounts if p.data.unit in ("원", "%") and p.josa in ("에", "에서")), None)
        if not at or heard.conditions or heard.settings or action not in ("사기", "팔기"):
            return
        if at.data.unit == "%":
            if action == "팔기" and not at.data.signed:
                heard.clause.amounts.remove(at.data)
                code = f"{RETURN.code} >= {at.data.code}"
                heard.conditions.append(Condition(code, self._cut([at]), move=at.data.value))
            return
        side, word = ("<=", "이하") if action == "사기" else (">=", "이상")
        heard.clause.amounts.remove(at.data)
        heard.used.remove(at)
        note = f"{self._cut([at]).removesuffix(at.josa)} {word}일 때 {'사는' if action == '사기' else '파는'} 것으로 봤어요."
        heard.conditions.append(Condition(f"{CLOSE.code} {side} {at.data.code}", self._cut([at]), note=note))

    def _for_owners(self, wish: Wish) -> list[Wish]:
        """ "기아 손절 1%, 현대차 손절 2%로 하고 코스피가 1% 오르면 5주씩 사 줘"는 기아와 현대차를 사라는 말이다."""
        if wish.kind != "buy" or wish.target or wish.subject or not wish.conditions:
            return [wish]
        owners = dict.fromkeys(w.target for w in self._request.wishes
                               if w.kind == "change" and w.place in EXITS and w.target)
        return [replace(wish, target=owner, joined=at > 0) for at, owner in enumerate(owners)] or [wish]

    def _join_orders(self, buys: list[Wish]) -> list[Wish]:
        """한 문장에서 여러 번 사라고 했을 때 조건을 나누어 갖는다. 같은 조건으로 함께 사는 주문들을 돌려준다.

        "3% 오르면 A 10주 사고 B 5주 사 줘"의 조건도, "A 10주, B 5주 코스피가 오르면 사 줘"의 조건도 둘 모두의 것이다.
        """
        first, self._order = self._order, self._order or buys[0]
        rule, together = buys[-1], list(buys)
        self._take_opened(rule)
        if first and first.conditions and first.target and rule.target and not rule.conditions:
            rule.conditions, rule.before, rule.window, rule.joined = first.conditions, first.before, first.window, True
            together = [w for w in self._request.wishes if w.kind == "buy" and w.conditions == first.conditions] + buys
        elif rule.conditions and self._unfinished:
            for at, buy in enumerate(self._unfinished):  # "현대차 5주, 기아 10주 3% 오르면"은 저마다 3% 오를 때다
                buy.conditions = [replace(c, subject=buy.target) if c.subject == rule.target else c
                                  for c in rule.conditions]
                buy.before, buy.window, buy.joined = rule.before, rule.window, at > 0
            together, self._unfinished = self._unfinished + buys, []
        earlier = any(w.kind == "buy" and w.conditions for w in self._request.wishes)
        for buy in buys:
            if earlier and buy.conditions and not any(c.said.endswith("만") for c in buy.conditions):
                buy.joined = True  # 둘 가운데 하나만 맞아도 산다. "오를 때만 사 줘"는 앞의 규칙에 붙는 조건이다
        return together

    def _take_opened(self, rule: Wish) -> None:
        """ "기아 3주. 거래량 5배 터지면 매수"의 앞 문장처럼 언제 살지를 말하지 않은 주문은, 뒤에서 말한 조건으로 사라는 것이다."""
        if rule.conditions and not rule.target:
            rule.target = self._titled
        opened = [w for w in self._request.wishes
                  if w.kind == "buy" and w.target and rule.target in (None, w.target) and not (w.before or w.own or w.now)
                  and (not w.conditions or not w.amount and all(c.is_time and not c.one_bar for c in w.conditions))]
        if not rule.conditions or not opened or rule.amount and any(w.amount for w in opened):
            return
        mine = opened.pop()
        if mine.conditions:  # "기아를 오전에만 사고 싶어. 3% 오르면 10주 사 줘"
            rule.conditions = [*mine.conditions[:-1], replace(mine.conditions[-1], joint="and"), *rule.conditions]
        self._request.wishes = [w for w in self._request.wishes if w is not mine]
        rule.target, rule.amount, rule.also = mine.target, rule.amount or mine.amount, rule.also or mine.also
        rule.count, rule.rank = rule.count or mine.count, rule.rank or mine.rank
        self._unfinished = opened

    def _own_exits(self) -> None:
        """손절과 익절의 주인을 정한다. 종목을 말하지 않았으면, 앞에서 사기로 한 종목 가운데 아직 그 값이 없는 것의 것이다.

        "기아 5주 사고 손절 1%, 현대차 3주 사고 손절 2%"는 저마다의 것이고, "기아 5주, 현대차 3주 사 줘. 손절 2%"는 모두의 것이다.
        """
        wishes = self._request.wishes
        bought = [w for w in wishes if w.kind == "buy" and not w.only and (w.target or w.subject)]
        everyone = list(dict.fromkeys(w.target or w.subject for w in bought))
        before: list[Subject] = []  # 여기까지 사기로 한 종목
        given: dict[str, list[Subject]] = {kind: [] for kind in EXITS}  # 이미 그 값이 있는 종목
        out: list[Wish] = []
        for wish in wishes:
            if any(wish is buy for buy in bought):
                before += [s for s in (wish.target or wish.subject,) if s not in before]
            for c in wish.conditions if wish.kind == "sell" else []:  # "기아가 1% 떨어지면 팔고"
                rate = ("take_profit" if c.move > 0 else "stop_loss") if c.move else ""
                owner = wish.target or c.subject
                given.get("max_hold" if c.held else rate, []).extend([owner] if owner else before)
            if wish.kind != "change" or wish.place not in EXITS or not before:
                out.append(wish)
                continue
            mine = [wish.target] if wish.target else [s for s in before if s not in given[wish.place]] or before
            given[wish.place] += mine
            if wish.target or mine == everyone and len(bought) > 1:
                out.append(wish)
            else:
                out += [replace(wish, target=owner) for owner in ([bought[0].target] if len(bought) == 1 else mine)]
        self._request.wishes = [w for w in out if w.kind != "keep" or w.text or len(out) == 1]

    # ---- 끝맺기 ----------------------------------------------------------------

    def _finish(self) -> None:
        """문장이 끝났다. 동사 없이 "손절은 2%", "20주", "5배로"라고만 하면 그렇게 정하라는 말로 본다."""
        heard, wishes = self._heard, self._request.wishes
        words = [p for p in heard.used if p.kind not in _QUIET]
        aims = bool(words) and words[-1].josa in _AIM
        if self._is_open() and not aims:  # "조건은 RSI 35 이하"
            self._close(replace(words[-1], link="then"), "이음")
            words = []
        kinds = {p.kind for p in words}
        conditions = heard.before + heard.conditions
        waiting = next((w for w in reversed(wishes) if w.kind == "buy" and not w.target), None)
        last = next((w for w in reversed(wishes) if w.kind != "interval"), None)
        spare = [p.data for p in self._spare()]
        unsized = next((w for w in reversed(wishes) if w.kind == "buy" and not w.amount), None)
        if unsized and heard.settings and not conditions:  # "사 줘 10주 손절 2%"
            unsized.amount = next((a for a in spare if a.unit in ("주", "원")), None)
        times = bool(conditions) and all("between_time" in c.code for c in conditions)
        needs = ("buy", "sell", "alert", "highlight", "mark")
        bare = last if last and last.kind in needs and not last.conditions else None
        size = words[-1].data if words and words[-1].kind == "amount" and words[-1].data.unit in ("주", "원") else None
        end = heard.used[-1].end if heard.used else len(self._text)
        swaps = kinds == {"name"} and heard.has("instead")  # "한미반도체 대신 삼성전자로"
        if heard.conditions and not heard.about and (heard.edged or heard.gone):  # "끝은 3시까지", "11시 말고 1시까지로"
            self._act("정하기", end)
            return
        lost = heard.failed and size and kinds == {"amount"}  # "엔비디아 3% 오르면 20주"의 20주로 지금 사는 양을 바꾸지 않는다
        if lost or conditions and (heard.about or heard.size or size and kinds <= {"name", "amount", "rank"}):
            self._act(heard.about or "사기", end)  # "매수는 2시까지만", "3% 오르면 10주"
            return
        if size and heard.own and kinds <= {"name", "amount"}:  # "조건이 맞으면 10주"
            self._act("사기", end)
            return
        if size and kinds == {"amount"} and unsized:  # "3% 오르면 사 줘 10주"
            unsized.amount = size
            self._new_wish(Heard(subject=heard.subject, also=heard.also, fresh=heard.fresh))
            return
        painted = last and last.kind in ("plot", "highlight", "mark") and not last.color
        if painted and kinds == {"color"} and not heard.failed:  # "60이평도 추가해 줘 파란색으로"
            last.color = heard.colors[-1][0]
            self._new_wish(Heard(subject=heard.subject, also=heard.also, fresh=heard.fresh))
            return
        if heard.settled and conditions and bare and bare.kind == "buy":  # "10주 매수해 줘. 조건은 4% 이상 급등이고 손절 2"
            bare.conditions, bare.before, bare.window = heard.conditions, heard.before, heard.window
            heard.conditions, heard.before, heard.window = [], [], None
        if heard.settled or not conditions and (heard.settings or kinds == {"amount"} or swaps or aims):
            self._act("정하기", end)
            return
        if waiting and size and not waiting.amount and kinds == {"name", "amount"} and not conditions:
            # "RSI 30 이하 매수, 삼성전자 10주"
            waiting.target, waiting.amount = next(p.data for p in words if p.kind == "name"), size
        elif kinds == {"name", "amount"} and not conditions:  # "한화오션 10주"
            self._act("사기", end)
            return
        elif kinds == {"name"} and waiting:  # "RSI 30 이하 매수, 삼성전자"
            waiting.target = words[-1].data
        elif kinds == {"name"} and len(words) == 1 and any(p.start >= end and p.kind not in _QUIET for p in self._pieces):
            self._titled = words[0].data  # "종목 한화시스템. 3% 오르면 10주 매수"
        elif conditions and bare:
            bare.conditions = conditions  # "10주 사 줘. 3% 오르면"
            self._leave(True, False)
        elif times and last and last.kind == "buy" and last.conditions:  # "사 줘, 단 10시~2시만"
            last.conditions = [*last.conditions[:-1], replace(last.conditions[-1], joint="and"), *conditions]
            self._leave(True, False)
        else:
            self._request.pending += conditions
            self._leave(False, False)
        self._new_wish(Heard(subject=heard.subject, also=heard.also, fresh=heard.fresh))

    def _leave(self, understood: bool, trades: bool) -> None:
        """쓰이지 않은 말을 옮기지 못한 말로 적는다."""
        heard = self._heard
        if understood:
            self._loose += [p for p in heard.used if p.kind in _STRANGE]
            if trades and not heard.settled:
                self._loose += self._spare() + [p for p in heard.used if p.kind in _PARTS and not heard.settings]
        else:
            self._loose += [p for p in heard.used if p.kind not in _QUIET]
        for run in _runs(self._loose, self._pieces):
            self._lose(run, self._why(run))

    def _spare(self) -> list[Piece]:
        """이 조건에서 쓰이지 않은 값들. "손절은 1%, 2시간 지나면 매도"의 1%는 손절의 값이다."""
        heard = self._heard
        settled = [value for s in heard.settings for value in (s.old, s.new)]
        amounts = [p for p in heard.used if p.kind == "amount" and p.data in heard.clause.amounts]
        return [p for p in amounts if all(p.data is not value for value in settled)]

    def _lose(self, pieces: list[Piece], why: str) -> None:
        if said := self._cut([p for p in pieces if p.kind not in ("filler", "joint", "comma", "stop")]):
            self._request.unread.append(Unread(said, why))
        lost = next((p for p in pieces if p.kind == "no_theme" or p.kind == "unknown" and self._calls_stock(p)), None)
        if lost and not self._request.lost_name:
            self._request.lost_name = self._text[lost.start : lost.end].removesuffix(lost.josa)
            self._request.lost_group = lost.kind == "no_theme"

    def _unread_if(self, piece: Piece) -> bool:
        """읽지 못한 조건의 끝인지: "예쁘면", "이상할 때"."""
        return self._text[piece.start : piece.end].endswith(("면", "거든", "때"))

    def _lost_stock(self, action: str) -> Piece | None:
        """사라고 한 종목의 자리에 있는 모르는 이름이나 없는 테마. 없으면 None."""
        if self._heard.named or self._heard.target:  # "한미반도체를 테크잉으로 바꿔 줘"의 테크잉
            return next((p for p in self._heard.used if action == "바꾸기" and p.kind == "unknown" and p.josa in ("로", "으로")
                         and self._names.similar(self._text[p.start : p.end].removesuffix(p.josa))), None)
        for piece, then in zip_longest(self._heard.used, self._heard.used[1:]):
            if piece.kind == "no_theme":
                return piece
            if piece.kind == "unknown" and self._calls_stock(piece) and not self._unread_if(piece):
                word = self._text[piece.start : piece.end].removesuffix(piece.josa)
                sized = then is not None and (then.kind == "place" or self._is_size(then))  # "테슬라 10주", "테슬라 손절을"
                if sized or piece.josa in ("도", "을", "를") or self._names.similar(word):
                    return piece
        return None

    def _calls_stock(self, piece: Piece) -> bool:
        """모르는 말이 종목 이름의 자리에 있는지: "하이닉수가 오르면", "삼성전지 3% 오르면"."""
        if piece.end - piece.start <= len(piece.josa) + 1:
            return False
        ahead = [p for p in self._pieces if p.start < piece.start]
        leads = not ahead or ahead[-1].kind in ("comma", "stop", "joint", "action") or ahead[-1].link in ("then", "and", "or")
        then = next((p.kind for p in self._pieces if p.start >= piece.end), "")
        return piece.josa in _ABOUT or leads and not piece.josa and then in (
            "amount", "measure", "average", "ready", "verb", "any", "place")

    def _why(self, pieces: list[Piece]) -> str:
        """이 조각들을 옮길 수 없는 까닭. 모르면 빈 글자."""
        kinds = {p.kind for p in pieces}
        if "no_theme" in kinds:
            return f"그런 테마는 없어요. 있는 테마: {', '.join(self._names.themes)}"
        if "other_color" in kinds:
            return f"없는 색이라 기본 색으로 넣었어요. 쓸 수 있는 색: {COLORS_TOLD}"
        return next((p.data for p in pieces if p.kind in ("not_yet", "aside", "sold", "unmet")), "")

    def _cut(self, pieces: list[Piece]) -> str:
        return self._text[pieces[0].start : pieces[-1].end].strip() if pieces else ""


# 코드를 고치라는 말이 아닌 것. 이름은 rules._TALK 과 같다. 앞의 것은 조건처럼 보이는 말이 함께 있어도 그 말로 본다
_SURE_TALK = (("fix", FIX), ("undo", UNDO), ("advice", FORETELL))
_IDLE_TALK = (("advice", ADVICE), ("run", RUN), ("help", HELP), ("help", ASKS))


def _talk(text: str) -> str:
    return next((talk for talk, words in _SURE_TALK if words.search(text)), "")


_SIDED = re.compile("(?:에|만|도|는|때|면|장)$")  # "점심에는", "오전에만"처럼 그 자체로 시간대를 말한 것


def _clocks(time: Condition) -> list[str]:
    """시간대의 시작과 끝."""
    return re.findall(r"\d\d:\d\d", time.code)


def _only_stock(heard: Heard) -> Subject | None:
    """이 말에서 부른 종목. "기아는 신호 가격보다 1% 넘게 비싸지면"의 기아."""
    return next((p.data for p in reversed(heard.named) if p.data.kind != "index"), None)


_THAT_DAY = re.compile(r"(?:날|때|동안|경우)(?:에는|은|는|엔|에)?\s*$")
_SIZED = re.compile("어치|씩")
_PIERCED = re.compile("뚫|돌파|회복|치고|깨고")
_UPWARD = re.compile("회복|웃돌|상회|올라|오르")
_BROKEN = re.compile("깨(?!고 (?:내려|내리|떨어))")
_STATE = re.compile(r"\s?(?:상태|채|상황)")  # "떨어진 상태면"
_MEAN_PRICE = re.compile(r"평균\s?(?:가격|가)")  # 봉 수 없이 말한 "평균 가격"은 이동평균이 아니라 VWAP 다


def _states(pieces: list[Piece | None]) -> bool:
    """값 바로 뒤에 "오르면", "이상"이 와서 조건이 되는지."""
    return bool(pieces) and pieces[0] is not None and pieces[0].kind in ("verb", "compare", "copula")


_UNITS = {"stop_loss": ("%", ""), "take_profit": ("%", ""), "max_hold": ("분", ""), "amount": ("주", "원", "배", "")}


def _suits(place: str, amount: Amount) -> bool:
    """이 자리에 쓸 수 있는 단위인지. "10주 사고 손절 2%"의 10주는 손절의 값이 아니다."""
    return amount.unit in _UNITS.get(place, (amount.unit,))


def _filled(ready: Ready, heard: Heard) -> tuple[str, str]:
    """골든크로스 앞에 "5봉 20봉"이나 평균 두 개를 말했으면 그 봉 수로 바꾼다. (식, 어떻게 알아들었는지)"""
    lines = [line.code for line in heard.clause.lines]
    bars = [a.code for a in heard.clause.amounts if a.unit == "봉"]
    if len(lines) != 2 and len(bars) == 2:
        heard.clause.amounts.clear()
        lines = [f"sma(@close, {n})" for n in bars]
    if len(lines) != 2:
        return ready.code, ready.note
    return ready.code.replace("sma(@close, 5)", lines[0]).replace("sma(@close, 20)", lines[1]), ""


def _runs(loose: list[Piece], pieces: list[Piece]) -> list[list[Piece]]:
    """남은 조각을 문장에서 이어진 것끼리 묶는다."""
    runs: list[list[Piece]] = []
    last = -2
    for at, piece in enumerate(pieces):
        if piece not in loose:
            continue
        if at == last + 1:
            runs[-1].append(piece)
        else:
            runs.append([piece])
        last = at
    return runs


def _with_bars(line: Line, bars: str) -> Line:
    spoken = bars.strip("<>") if bars[0] == "<" else f"{bars}봉"
    return Line(line.code.replace("{n}", bars), line.unit, line.name.replace("{n}봉", spoken))


# "최근 20봉 말고 오늘 최고가"에서 오늘 최고가의 식 → 빼야 할 것
_EXTREMES = {f"@day_{side}[1]": _with_bars(line, str(USUAL_BARS))
             for side, line in zip(("high", "low"), EXTREMES.values())}
