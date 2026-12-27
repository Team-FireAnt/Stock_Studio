"""동사 하나와, 그 동사를 만나기 전까지 들은 말로 바라는 일(Wish)을 만든다.

    … 한미반도체를 / 10주 / 사 줘      → buy
    손절을 / 2%로 / 바꿔 줘           → change stop_loss
    코스피 / 조건은 / 빼 줘           → remove
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from itertools import pairwise

from .amounts import Amount, Clock
from .conditions import JUMP, REACHES, Clause, Unclear, opposite
from .phrasebook import CHANGE, CLOSE, COLORS_TOLD, EVERY, WHOLE, Line
from .pieces import Piece, Subject
from .wishes import LAST_BUY, Condition, Wish

NO_COLOR = f"없는 색이에요. 쓸 수 있는 색: {COLORS_TOLD}"
STOP_WHEN = "언제 그럴지 알려 주세요. '10시 전에는 사지 마'처럼요."
CHANGE_WHAT = "무엇을 어떻게 바꿀지 알려 주세요. '손절을 2%로 바꿔 줘'처럼요."
EXITS = ("stop_loss", "take_profit", "max_hold")
LIMITS = ("daily_loss_limit", "daily_buy_limit", "max_order_amount")
_OBJECT = ("을", "를")
_CHARTS = {"칠하기": "highlight", "표시하기": "mark", "알리기": "alert", "알리기만": "alert"}
_LAST_SELL = Clock(15 * 60 + 19)  # "3시에 팔아"는 3시부터 이때까지 파는 것이다
_LEAD = 9  # "3시 전에 팔아"는 몇 분 전부터 팔지. 그 봉까지 넣어 10분이다
_LATEST = Clock(15 * 60 + 15)  # 이보다 늦게 팔기 시작하면 다 팔 시간이 모자란다
_DAILY = re.compile("하루|일일|오늘|당일")
_EACH_WON = re.compile(r"어치|씩|종목\s?(?:당|마다)|한\s?종목에")
_BETWEEN = re.compile(r'between_time\("(\d\d):(\d\d)", "(<?)(\d\d):(\d\d)>?"\)')
_LAST_BAR = 'between_time("<-15:19>", "15:19")'  # 새로 살 수 있는 마지막 봉. 3시 20분에 닫힌 봉부터는 주문을 내지 않는다
AIMS = ("으로", "로", "까지", "으로만", "로만", "까지만", "까지로")  # "20주로 늘려 줘"는 새 값이고 "3주 늘려 줘"는 그만큼이다
_OWN = re.compile("각각|각자|따로")
_ALL_OF = re.compile(r"(?:둘|셋|넷)\s?다|모두|전부|(?<![가-힣])다\s")
_ON_CHART = ("칠하기", "표시하기", "그리기", "알리기", "알리기만")
# 사고판 것은 모의투자가 스스로 알리고 차트에도 표시한다
_BY_ITSELF = {"alert": "모의투자에서 사고팔면 따로 적지 않아도 알려 드려요.", "mark": "따로 적지 않아도 산 곳과 판 곳이 차트에 표시돼요.",
              "highlight": "따로 적지 않아도 산 곳과 판 곳이 차트에 표시돼요."}
_AFTER_TRADE = "사고판 뒤의 일을 보는 조건은 없어요. 가격이나 시간으로 말해 주세요."
_ONE_OF_OWN = "사는 조건 가운데 하나만 골라 쓰지는 못해요. '거래량이 평소의 3배를 넘으면'처럼 그 조건을 다시 말해 주세요."
WITH_OWN = "이미 있는 조건과 새 조건을 함께 보려면, 조건을 모두 한 문장으로 다시 말해 주세요."
_OR_OWN = "이미 있는 조건에 새 조건을 ‘또는’으로 잇지는 못해요. 조건을 모두 한 문장으로 다시 말해 주세요."
_DRAWN_BY = {"칠하기": "highlight", "표시하기": "mark", "그리기": "plot", "알리기": "alert", "알리기만": "alert"}
_TURNED = re.compile(r"(?:사는|매수하는)\s?(?:걸|거|것으)로\s?(?:바꿔|바꾸|변경|고쳐|고치)|사(?:게|도록)\s?(?:바꿔|바꾸|변경|고쳐|고치)")
_LABELED = re.compile(r"(?:선|그래프|알림|알람|표시|색)\s?(?:의\s?)?(?:이름|제목)")


@dataclass(slots=True)
class Setting:
    """ "손절을 2%에서 3%로"처럼 고칠 곳과 값."""

    place: str
    old: Amount | None = None
    new: Amount | None = None
    spent: bool = False  # 조건이 이 값을 썼는지: "손절은 2% 떨어지면"
    whose: Subject | None = None  # "기아는 손절 1%"의 기아
    aimed: bool = False  # "2%로"처럼 새 값인지. "0.5% 올려 줘"는 그만큼 옮기라는 말이다


@dataclass(slots=True)
class Heard:
    """동사 하나를 만나기 전까지 들은 것. reader 가 채운다."""

    said: str = ""
    # 다 만든 조건
    conditions: list[Condition] = field(default_factory=list)
    before: list[Condition] = field(default_factory=list)  # "…하면 10분 안에"의 앞쪽 조건
    even: list[Condition] = field(default_factory=list)  # "코스피가 떨어져도". 언제 살지가 아니라, 그럴 때도 사라는 말이다
    gone: list[Condition] = field(default_factory=list)  # "A일 때 말고 B일 때"의 A
    dropped: list[Wish] = field(default_factory=list)  # "거래량 말고 RSI가 30 이하면"의 거래량 조건을 빼는 일
    swapped: list[Wish] = field(default_factory=list)  # "SK하이닉스 말고 삼성전자가 3% 오르면"의 종목을 바꾸는 일
    edged: bool = False  # "매수 시작을", "끝은"처럼 시간대의 한쪽 끝을 불렀는지
    window: Amount | None = None
    failed: bool = False  # 옮기지 못한 조건이 있었는지
    links: list[str] = field(default_factory=list)  # 조건마다 뒤와 이어진 방식. 옮기지 못한 조건의 것도 들어 있다
    answered: bool = False  # 동사를 만나기 전에 바라는 일을 이미 적었는지. "0.5% 넘게 비싸지면", "5분봉으로"
    # 아직 조건이 되지 않은 말
    clause: Clause = field(default_factory=Clause)
    used: list[Piece] = field(default_factory=list)
    named: list[Piece] = field(default_factory=list)  # 이 조건 안에서 말한 종목
    # 동사가 쓸 것
    subject: Subject | None = None  # 지금 말하고 있는 종목
    target: Subject | None = None  # "한미반도체를"
    settings: list[Setting] = field(default_factory=list)
    size: Amount | None = None  # "10주 살 건데"
    lost: Amount | None = None  # "손실이 3만 원을 넘으면"
    after: Amount | None = None  # "30분 뒤에"
    drawn: str = ""  # 빼 달라는 것이 차트에 그린 것이면 그 종류(phrasebook.DRAWN)
    colors: list[tuple[str, int]] = field(default_factory=list)  # (색, 그 앞에서 말한 조건의 수)
    unfilled: bool = False  # "팔리지 않으면"
    also: bool = False
    fresh: bool = False
    afresh: bool = False  # "지금 조건 대신"
    about: str = ""  # "매수는 …"의 매수
    step: int = 0  # "늘려 줘"면 1, "줄여 줘"면 -1
    now: bool = False  # "지금 10주 사 줘"
    bought: bool = False  # 사는 "종목"의 이야기인지
    tail: str = ""  # 마지막 조건 뒤에 한 말
    kept: str = ""  # "손절은 그대로 두고"의 손절
    worded: str = ""  # 조건보다 먼저 말한 따옴표 안의 글자: "문구는 “급등”으로 하고 3% 오르면 알려 줘"
    which: str = ""  # 보기에서 고른 조건의 이름: "“거래량 급증” 조건이 맞으면"
    joined: str = ""  # 이미 있는 조건에 새 조건을 이은 방식: "조건이 맞고 코스피가 오르면"은 both, "맞거나"면 either

    def has(self, kind: str, *data: str) -> bool:
        return any(p.kind == kind and (not data or p.data in data) for p in self.used)

    def datas(self, kind: str) -> list:
        return [p.data for p in self.used if p.kind == kind]

    @property
    def own(self) -> str:
        """ "조건이 맞으면"처럼 코드에 이미 있는 조건을 가리켰으면 그 종류(phrasebook.OWN). 다른 조건을 말했으면 빈 글자다."""
        if self.conditions or self.before or self.failed:
            return ""
        told = [data for data in self.datas("filler") if data and data != "traded"]
        told = ["own" if data in ("met", "both", "either") else data for data in told]
        told.sort(key=lambda kind: not kind.endswith("!"))  # "조건이 맞으면 알림 말고 사 줘"는 알림의 조건으로 산다
        return next(iter(told), "own" if any(s.place == "entry" for s in self.settings) else "")

    @property
    def traded(self) -> bool:
        """ "팔 때", "손절되면", "샀을 때", "사고 나서"처럼 사고판 때를 가리켰는지."""
        return self.has("sold") or "traded" in self.datas("filler") or self.clause.base == "산 뒤"

    def torn(self, link: str) -> bool:
        """link 로 이은 조건 가운데 옮기지 못한 것이 있는지."""
        return self.failed and link in self.links[:-1]

    @property
    def quoted(self) -> str:
        return next(iter(self.datas("text")), self.worded)

    @property
    def settled(self) -> list[Setting]:
        """값까지 말한 것들."""
        return [s for s in self.settings if s.new]


def wishes(action: str, heard: Heard) -> list[Wish]:
    """옮길 수 없으면 까닭을 담아 Unclear 를 낸다. "손절 2%로 하고 당일 청산"처럼 함께 정한 값도 빠뜨리지 않는다."""
    if heard.joined == "either" and heard.conditions and action != "팔기":
        raise Unclear(_OR_OWN)
    if heard.gone or heard.dropped:
        return _instead(action, heard)
    if action == "상관없기":
        return _loosen(heard)
    if action == "그대로 두기" or action.startswith("안 ") and action not in ("안 사기", "안 팔기"):
        return _leave_alone(action.removeprefix("안 "), heard)
    if action in ("빼기", "더하기", "그리기", "그만", "안 사기") or not heard.unfilled and action in ("바꾸기", "정하기"):
        return _wishes(action, heard)
    aside = [s for s in heard.settled if not s.spent and (s.place in EXITS or action != "사기")]
    return _wishes(action, heard) + settle(heard, aside)


def _instead(action: str, heard: Heard) -> list[Wish]:
    """ "A일 때 말고 B일 때 사 줘". B를 적고 A를 뺀다. 둘 다 시각이면 A는 어느 쪽을 바꿀지만 말해 준다."""
    gone, heard.gone, dropped, heard.dropped = heard.gone, [], heard.dropped, []
    selling = action in ("팔기", "손익 팔기") or heard.about == "팔기"
    if not heard.conditions and not heard.before:  # "코스피가 오를 때만 말고 그냥 사 줘"
        if heard.failed or action not in ("사기", "바꾸기", "정하기", "빼기"):
            raise Unclear
        return dropped + [Wish("remove", heard.said, [c], place="condition", subject=c.subject) for c in gone]
    if gone and gone[-1].is_time and heard.conditions and heard.conditions[-1].is_time:
        heard.conditions[-1] = replace(heard.conditions[-1], replaces=gone.pop().code.split('"')[1])
    out, place = wishes(action, heard), "sell" if selling else _CHARTS.get(action, "condition")
    if out:
        out[0].gone = dropped + [Wish("remove", heard.said, [c], place=place, subject=c.subject) for c in gone]
    return out


def _wishes(action: str, heard: Heard) -> list[Wish]:
    if heard.unfilled and action in ("알리기", "알리기만", "고쳐 내기", "팔기", "정하기", "바꾸기", "더하기"):
        return [Wish("if_unfilled", heard.said, target=_whom(heard), text="alert" if action.startswith("알리기") else "reprice")]
    if (unmet := heard.datas("unmet")) and action in ("그만", "안 사기"):
        raise Unclear("지금도 조건이 맞을 때만 사요.")
    if unmet and action in ("사기", "팔기", "손익 팔기", *_ON_CHART):
        raise Unclear(unmet[0])
    match action:
        case "사기":
            return _buy(heard)
        case "손익 팔기" if not heard.conditions and (rate := _spare_rate(heard)):  # "5%에서 익절하고 2%에서 손절해 줘"
            heard.clause.amounts = [a for a in heard.clause.amounts if a is not rate]
            place = "stop_loss" if heard.said.rfind("손절") > heard.said.rfind("익절") else "take_profit"
            return [Wish("change", heard.said, place=place, amount=replace(rate, value=abs(rate.value)), target=_whom(heard))]
        case "팔기" | "손익 팔기":
            return _sell(heard)
        case "들고 있기":  # "1시간 넘게 들고 있지 마"
            held = heard.clause.take("분")
            if held is None:
                raise Unclear("얼마나 오래 들고 있을지 알려 주세요. '산 지 1시간 지나면 팔아 줘'처럼요.")
            return [Wish("sell", heard.said, [_held(heard, held)])]
        case "고쳐 내기":  # "팔 때는 가격을 낮춰서라도 팔아 줘". 조건이 있으면 "3% 떨어지면 다시 팔아"다
            return _sell(heard) if heard.conditions else [Wish("if_unfilled", heard.said, text="reprice")]
        case "그만" | "안 사기":
            return _stop(heard, action)
        case "안 팔기":
            raise Unclear("팔지 않을 때를 정하는 규칙은 아직 없어요. '3시에 팔아 줘'처럼 언제 팔지를 말해 주세요.")
        case "칠하기" | "표시하기" | "알리기" | "알리기만" if heard.has("instead") and not heard.conditions and _paired(heard):
            return [_number(heard, pieces, _CHARTS[action]) for pieces in _by_unit(heard)]  # "70 말고 75에서 울리게"
        case "칠하기" | "표시하기" | "알리기":
            return _mark(heard, _CHARTS[action])
        case "알리기만":
            unsold = heard.has("action", "안 팔기")  # "5% 오르면 팔지 말고 알려 줘"
            if heard.conditions or heard.failed:
                return [replace(w, kept="파는" if unsold else "사는") for w in _mark(heard, "alert")]
            if unsold:
                raise Unclear("파는 규칙을 알림으로 바꾸는 것은 아직 못해요. 익절을 하지 않으려면 '익절은 빼 줘'라고 말해 주세요.")
            called = _called(heard)
            return [Wish("only_alert", heard.said, subject=called and called.data, text=heard.quoted)]
        case "그리기":
            return _draw(heard)
        case "빼기":
            return _remove(heard)
        case "더하기":
            return _add(heard)
        case "바꾸기" | "정하기":
            return change(heard)
        case "설명하기":
            return [Wish("explain", heard.said)]
        case "남기기":  # "현대차만 남겨 줘"
            return [Wish("buy", heard.said, target=heard.named[-1].data, sole=True)]
    return []


def _spare_rate(heard: Heard) -> Amount | None:
    """다른 규칙의 값으로 쓰이지 않은 마지막 비율."""
    rates = [a for a in heard.clause.amounts if a.unit == "%" and all(a is not s.new for s in heard.settled)]
    return rates[-1] if rates else None


def _leave_alone(action: str, heard: Heard) -> list[Wish]:
    """하지 말라는 말: "가격은 고치지 말고", "알림은 보내지 마", "손절은 그대로 두고"."""
    if heard.unfilled or action == "고쳐 내기":
        return [Wish("if_unfilled", heard.said, text="alert")]
    if action == "손익 팔기":
        return [Wish("remove", heard.said, place="stop_loss" if "손절" in heard.said else "take_profit")]
    if drawn := _DRAWN_BY.get(action):
        if heard.conditions:
            raise Unclear("언제 알리거나 그리지 않을지 정하는 조건은 없어요. 있는 것을 빼려면 '알림은 빼 줘'처럼 말해 주세요.")
        heard.drawn = drawn
    if heard.settled and action == "정하기":  # "익절은 5%로 하지 마"
        raise Unclear("그 값으로 바꾸지 않았어요. 바꿀 값이 있으면 '익절을 4%로 바꿔 줘'처럼 말해 주세요.")
    if drawn or action in ("더하기", "정하기"):  # "익절은 넣지 마"
        return _remove(heard)
    return [Wish("keep", heard.said, text=heard.kept)]


# ---- 사고팔기 -------------------------------------------------------------------


def _buy(heard: Heard) -> list[Wish]:
    out = []
    for s in heard.settled:  # "하루에 100만 원까지만 사 줘"
        if s.place in LIMITS and s.new.unit == "원" and _is_limit(heard, s.new):
            heard.clause.amounts.remove(s.new)
            out.append(Wish("guard", heard.said, place=s.place, amount=s.new))
    if out and not heard.conditions:
        return out
    if swap := _swapped(heard):  # "한미반도체는 사지 말고 테크윙을 5주 사 줘"
        return [replace(swap, amount=heard.clause.take("주", "원"))]
    if heard.answered and not heard.conditions and not heard.target and not heard.datas("amount"):  # "신호보다 1% 비싸도 사 줘"
        return []
    if heard.after:
        raise Unclear("조건이 맞은 뒤 기다렸다가 사는 규칙은 아직 없어요. 조건이 맞으면 바로 사거나, '10분 안에 …하면'처럼 말해 주세요.")
    if heard.step and (heard.conditions or heard.traded):  # "1% 떨어지면 5주 더 사 줘", "샀으면 5주 더 사 줘"
        raise Unclear("이미 산 종목을 더 사는 규칙은 아직 없어요. 산 종목은 팔 때까지 다시 사지 않아요.")
    if heard.traded and not heard.conditions:  # "팔리면 다시 사 줘"
        raise Unclear(_AFTER_TRADE)
    if heard.own and heard.has("aside") and not heard.datas("amount"):  # "살 때는 시장가로 사 줘". 시장가 이야기는 따로 한다
        return []
    if any("position(" in c.code for c in heard.before + heard.conditions + heard.even):
        raise Unclear("산 뒤의 시간이나 수익률은 파는 규칙에만 쓸 수 있어요.")
    if any(c.code == "holding(@)" and not c.subject for c in heard.conditions):  # "들고 있을 때 1% 떨어지면 더 사 줘"
        raise Unclear("이미 산 종목을 더 사는 규칙은 아직 없어요. 산 종목은 팔 때까지 다시 사지 않아요.")
    heard.conditions = [c for c in heard.conditions if c.code != "not holding(@)" or c.subject]  # 언제나 그렇게 쓴다
    told = next((s.new for s in heard.settled if s.place == "amount"), None)  # "수량은 10주로 하고 3% 오르면 사 줘"
    if any(p.kind == "amount" and p.data in heard.clause.amounts and p.josa in ("이", "가", "보다") for p in heard.used):
        raise Unclear("값이 어떻게 될 때인지 알아듣지 못했어요. '20만 원 아래로 내려가면 5주 사 줘'처럼 말해 주세요.")
    count, size = heard.clause.take("종목"), heard.clause.take("주", "원") or heard.size or told
    rank, usual = next(iter(heard.datas("rank")), ("", None))
    if heard.has("instead"):  # "두 종목 말고 세 종목까지", "거래량 많은 순 말고 많이 오른 순으로"
        count, rank = heard.clause.take("종목") or count, next(iter(heard.datas("rank")[-1:]), ("", None))[0]
    if size and _replaces(heard, size) and (other := heard.clause.take(size.unit) or heard.has("instead") and heard.clause.take("주", "원")):
        return [Wish("change", heard.said, place="amount", target=heard.target or _whom(heard), old=size, amount=other)]  # "10주 말고 20주"
    if size and heard.step and not heard.conditions and not heard.failed:  # "5주 더 사 줘", "10주에서 5주 더 사 줘"
        more = heard.clause.take(size.unit)
        return [Wish("change", heard.said, place="amount", target=heard.target, old=more and size, amount=more or size, step=1)]
    if heard.also and heard.even and not heard.conditions:  # "추가로 5% 떨어질 때도 사 줘"
        heard.conditions, heard.even = heard.even, []
    if _both_ways(heard.conditions):
        raise Unclear(_NEVER)
    conditions = [_orderable(c) for c in _onward(heard)]
    target, also = heard.target, heard.also
    last = heard.named[-1] if heard.named and not heard.conditions else None
    if last and not target and last.data.kind != "index":  # "삼성전자도 같은 조건으로 사 줘"
        target, also = last.data, also or last.josa == "도"
    called = _called(heard)
    if conditions and not target and called:  # "현대차는 10시 이후에만 사 줘"
        target = called.data
    if heard.even:
        out.append(Wish("loosen", heard.said, heard.even, target=target))
        if not (conditions or heard.before or heard.failed or size or count or rank):
            return out
    spoken = [heard.subject, *(c.subject for c in reversed(heard.before + conditions))]
    subject = next((s for s in spoken if s and s.kind != "index"), None)  # "삼성SDI가 오르고 코스닥도 오르면"은 삼성SDI를 산다
    buy = Wish("buy", heard.said, conditions, heard.before, heard.window, target, size,
               count=int(count.value) if count else usual, rank=rank, subject=subject,
               also=also, fresh=heard.fresh, now=heard.now, own=heard.joined if heard.joined and conditions else _own(heard),
               which=heard.which, failed=heard.failed, half=heard.torn("or"), sole=called is not None and called.josa == "만",
               afresh=heard.afresh, turned=_TURNED.search(heard.said) is not None)
    return out + (_each(buy, heard.tail) if not target else [buy])


def _loosen(heard: Heard) -> list[Wish]:
    """ "코스피가 떨어져도 괜찮아", "코스피는 상관없이 사 줘"."""
    if heard.even:
        return [Wish("loosen", heard.said, heard.even)]
    if heard.conditions or heard.settings:
        return _remove(heard)
    subject = heard.named[-1].data if heard.named else None
    if not subject and not heard.clause.lines and not heard.quoted:
        raise Unclear("무엇을 보지 않을지 알려 주세요. '거래량은 상관없이 사 줘'처럼요.")
    return [Wish("loosen", heard.said, place="condition", line=line, subject=subject, text=heard.quoted)
            for line in heard.clause.lines or [None]]


def _whom(heard: Heard) -> Subject | None:
    called = _called(heard)
    return called and called.data


def _called(heard: Heard) -> Piece | None:
    """마지막 조건 뒤에, 또는 시각과 함께 부른 종목: "코스피가 떨어지면 기아는 사지 마"의 기아."""
    return next((p for p in reversed(heard.named) if p.data.kind != "index"), None)


def _each(buy: Wish, tail: str) -> list[Wish]:
    """ "A가 1% 오르고 B가 2% 오르면 각각 5주씩"은 종목마다 제 조건으로, "둘 다 5주씩"은 조건이 모두 맞을 때 둘을 함께 산다."""
    stocks = list(dict.fromkeys(c.subject for c in buy.conditions if c.subject and c.subject.kind == "stock"))
    own, together = _OWN.search(tail), _ALL_OF.search(tail)
    if len(stocks) < 2 or not own and not together:
        return [buy]
    if not own:
        *others, last = buy.conditions
        noted = replace(last, note=last.note or "조건이 모두 맞으면 함께 사는 것으로 봤어요.")
        return [replace(buy, conditions=[*others, noted], target=Subject("stocks", tuple(s.key for s in stocks)))]
    out = []
    for at, stock in enumerate(stocks):
        mine = [c for c in buy.conditions if c.subject not in stocks or c.subject == stock]
        mine[-1] = replace(mine[-1], joint="and", note=mine[-1].note or "종목마다 제 조건이 맞을 때 사는 것으로 봤어요.")
        out.append(replace(buy, conditions=mine, target=stock, joined=at > 0, fresh=buy.fresh and not at))
    return out


def _own(heard: Heard) -> str:
    """코드에 이미 있는 조건의 종류. "거래량 조건이 맞으면"처럼 그 가운데 하나만 부르는 말은 옮기지 못한다."""
    if heard.own and (heard.clause.lines or any(p.data.kind == "index" for p in heard.named)):
        raise Unclear(_ONE_OF_OWN)
    return heard.own


def _onward(heard: Heard) -> list[Condition]:
    """ "10시가 되면 삼성전자가 3% 오를 때"의 10시는 그 봉 하나가 아니라 그때부터 계속이다."""
    if len(heard.before) + len(heard.conditions) < 2:
        return heard.conditions
    return [replace(c.onward(), note=f"‘{c.said}’은 그때부터 계속 보는 것으로 적었어요.") if c.since else c
            for c in heard.conditions]


def _orderable(condition: Condition) -> Condition:
    """ "3시 20분에 사 줘"는 마지막으로 살 수 있는 봉으로 옮긴다. 그 뒤의 시각에는 살 수 없다."""
    found = _BETWEEN.fullmatch(condition.code)
    start = f"{found[1]}:{found[2]}" if found else ""
    if start < LAST_BUY:
        return condition
    if start > LAST_BUY or not found[3]:  # "3시 20분 이후에"
        raise Unclear("3시 20분부터는 새로 사지 않아요. 그 전의 시각을 말해 주세요.")
    return replace(condition, code=_LAST_BAR, note="3시 20분부터는 새로 사지 않아서, 그 바로 앞의 봉에서 사는 것으로 적었어요.")


def _replaces(heard: Heard, size: Amount) -> bool:
    """ "10주 말고"나 "10주는 많으니까"처럼 예전 양을 먼저 말했는지."""
    return heard.has("instead") or any(p.data is size and p.josa in ("은", "는") for p in heard.used)


_NEVER = "오르면서 내릴 수는 없어서 함께 맞지 않는 조건이에요. '3% 오르거나 2% 떨어지면'처럼 말해 주세요."


def _both_ways(conditions: list[Condition]) -> bool:
    """ "3% 오르고 2% 떨어지면"처럼 함께 맞을 수 없는 조건을 "그리고"로 이었는지."""
    return any(a.move and b.move and a.move * b.move < 0 and a.joint == "and" and a.subject == b.subject
               for a, b in pairwise(conditions))


def _is_limit(heard: Heard, amount: Amount) -> bool:
    """ "50만 원까지만"은 한도이고 "50만 원씩"은 한 번에 사는 양이다."""
    at = next((i for i, p in enumerate(heard.used) if p.data is amount), None)
    if at is None:  # 앞의 조건과 함께 말한 값이다
        return False
    return heard.used[at].josa.startswith("까지") or at + 1 < len(heard.used) and heard.used[at + 1].kind == "compare"


def _sell(heard: Heard) -> list[Wish]:
    if heard.lost:
        raise Unclear("금액으로 정하는 손절은 없어요. '2% 떨어지면 팔아 줘'처럼 비율로 말해 주세요.")
    if heard.settled and not heard.conditions:  # "3% 익절, 1.5% 손절로 팔아 줘"는 wishes 가 정한다
        return []
    # "들고 있는 거 3시에 다 팔아"의 앞은 새 조건이 아니다. 파는 것은 언제나 들고 있는 것이다
    heard.conditions = [c for c in heard.conditions if c.code != "holding(@)" or c.subject]
    conditions = [_until_sold(c, alone=len(heard.conditions) == 1) for c in heard.conditions]
    if _both_ways(conditions):  # "4% 오르면 익절 2% 떨어지면 손절"
        conditions = [replace(c, joint="or") for c in conditions]
    after = heard.after or (heard.clause.take("분") if heard.clause.base == "산 뒤" else None)  # "30분만 들고 있다가 팔아"
    if after and conditions:
        raise Unclear("조건이 맞은 뒤 기다렸다가 파는 규칙은 아직 없어요. 조건이 맞으면 바로 팔거나, '산 지 30분 지나면'처럼 말해 주세요.")
    if not any(c.held for c in conditions):  # "산 지 30분이 지나도 안 오르면"만 산 가격에서 본다. "떨어지면 팔아"는 전날보다 내린 것이다
        conditions = [replace(c, bought="") if c.vague else c for c in conditions]
    else:  # "산 지 30분이 지나도 안 오르면"은 산 가격보다 오르지 않은 것이라, 얼마나 올라야 하는지 묻지 않는다
        conditions = [replace(c, vague="") for c in conditions]
    if after:  # "사고 30분 뒤에 팔아"
        conditions = [_held(heard, after)]
        heard.used = [p for p in heard.used if p.data not in ("뒤에", "산 뒤")]
    return [Wish("sell", heard.said, conditions, heard.before, heard.window, heard.target)]


def _held(heard: Heard, time: Amount) -> Condition:
    return Condition(f"position(@).held >= {time.code}", heard.said, held=time)


def _until_sold(condition: Condition, alone: bool) -> Condition:
    """파는 시각은 장이 끝나기 전까지 이어진다. "3시에 팔아"는 3시부터, "3시 전에 팔아"는 3시가 되기 조금 전부터다."""
    found = _BETWEEN.fullmatch(condition.code)
    if not found or not found[3] and not (alone and found[0].startswith('between_time("09:00"')):
        return condition
    start, end = (int(found[n]) * 60 + int(found[n + 1]) for n in (1, 4))
    asked = start if found[3] else end - _LEAD
    start = asked if asked <= _LATEST.minute else _LAST_SELL.minute - _LEAD
    note = "" if start == asked else f"3시 20분부터는 주문을 내지 않아서, {start // 60 - 12}시 {start % 60}분부터 파는 것으로 적었어요."
    code = f'between_time("{Clock(start).code}", "{_LAST_SELL.code}")'
    return replace(condition, code=code, note=condition.note or note)


def _stop(heard: Heard, action: str) -> list[Wish]:
    """사지 않을 때를 정하는 말. "오르면 사지 마"는 오르지 않을 때만 사는 조건이 된다. "2시에 그만 사"는 2시부터 계속이다."""
    if heard.lost:
        return [Wish("guard", heard.said, place="daily_loss_limit", amount=heard.lost)]
    if limits := [s for s in heard.settled if s.place in LIMITS]:  # "한 번에 100만 원 넘게는 사지 마"
        return [Wish("guard", heard.said, place=s.place, amount=s.new) for s in limits]
    if not heard.conditions:
        if heard.failed or heard.answered:
            return []
        if (called := _called(heard)) and not heard.traded:  # "현대차는 사지 마"
            return [Wish("remove", heard.said, place="stock", subject=called.data)]
        raise Unclear(_AFTER_TRADE if heard.traded else STOP_WHEN)
    if held := next((c.held for c in heard.conditions if c.held), None):  # "10분 지나면 사지 마"는 기다리는 시간을 정하는 말이다
        return [Wish("change", heard.said, place="window", amount=held)]
    if all(c.code == "holding(@)" and not c.subject for c in heard.conditions):  # "이미 들고 있으면 또 사지 마"
        raise Unclear("산 종목은 팔 때까지 다시 사지 않아요. 지금도 그래요.")
    conditions = [replace(c, since=c.since or action == "그만").onward() for c in heard.conditions]
    if moment := next((c for c in conditions if c.one_bar), None):  # "10시에는 사지 마"
        raise Unclear(_until_when(moment))
    flipped = [replace(_settled(c), code=opposite(c.code), joint="or" if c.joint == "and" else "and") for c in conditions]
    called = _called(heard)
    return [Wish("buy", heard.said, [*flipped[:-1], replace(flipped[-1], joint="and")],
                 target=heard.target or called and called.data, only=True, half=heard.torn("and"))]


def _until_when(moment: Condition) -> str:
    """ "10시에는 사지 마"에 되묻는 말. 그대로 따라 할 수 있는 말을 함께 적는다."""
    found = _BETWEEN.fullmatch(moment.code)
    start = int(found[1]) * 60 + int(found[2])
    start -= start == 9 * 60 + 1  # "9시에"는 첫 봉이라 9시 1분으로 적혀 있다
    if start >= _LAST_SELL.minute:
        return "3시 20분부터는 원래 새로 사지 않아요."
    end = Clock(min(start + 60, _LAST_SELL.minute + 1)).code
    return f"언제까지 사지 않을지 알려 주세요. '{Clock(start).code} 이후에는 사지 마'나 '{Clock(start).code}부터 {end}까지는 사지 마'처럼요."


def _settled(condition: Condition) -> Condition:
    """뒤집을 조건에서는 "얼마나 떨어지면"을 되묻지 않는다. 고른 숫자가 뒤집은 식에 들어가면 뜻이 반대가 된다."""
    if condition.vague not in ("오름", "내림", "급등", "급락"):
        return condition
    note = f"{condition.vague}은 전날보다 {JUMP}% 이상 움직인 것으로 봤어요." if condition.vague.startswith("급") else ""
    return replace(condition, vague="", note=condition.note or note)


# ---- 차트 ---------------------------------------------------------------------


def _mark(heard: Heard, kind: str) -> list[Wish]:
    colors = [color for color, _ in heard.colors]
    color = colors[-1] if colors else ""
    level = heard.clause.take("원") if kind == "alert" and not heard.conditions and not heard.failed else None
    if level:  # "5만 5천 원에도 알려 줘"
        heard.conditions = [Condition(f"{CLOSE.code} {REACHES} {level.code}", heard.said, heard.subject)]
    both = "both" if heard.joined else ""
    if len(colors) > 1 and heard.conditions:
        return [Wish(kind, heard.said, conditions, color=color, own=both) for color, conditions in _by_color(heard)]
    if heard.conditions:
        only = heard.conditions[-1].said.endswith("만")  # "5배 넘을 때만 칠해"
        return [Wish(kind, heard.said, _onward(heard), heard.before, heard.window, color=color, text=heard.quoted, own=both,
                     only=only)]
    if heard.failed:
        return []
    if heard.traded:
        raise Unclear(_BY_ITSELF[kind])
    if colors and kind == "highlight" and not heard.own:
        return [_recolor(heard, colors)]
    return [Wish(kind, heard.said, subject=heard.named[-1].data if heard.named else None, color=color, text=heard.quoted,
                 own=_own(heard), which=heard.which)]


def _by_color(heard: Heard) -> list[tuple[str, list[Condition]]]:
    """ "RSI 30 이하면 파란색 70 이상이면 빨간색"을 색마다 나눈다. "빨간색은 3% 오를 때"처럼 색을 먼저 말하기도 한다."""
    colors, places = zip(*heard.colors)
    ends = (*places[1:], len(heard.conditions)) if places[0] == 0 else places
    parts = [heard.conditions[start:end] for start, end in pairwise((0, *ends))]
    if heard.before or not all(parts) or ends[-1] != len(heard.conditions):
        raise Unclear("어느 조건에 어느 색을 칠할지 몰라요. '3% 오르면 빨간색으로, 3% 내리면 파란색으로 칠해 줘'처럼 말해 주세요.")
    return list(zip(colors, parts))


def _recolor(heard: Heard, colors: list[str]) -> Wish:
    if heard.has("other_color"):  # "노란색 말고 하늘색으로"
        raise Unclear(NO_COLOR)
    return Wish("change", heard.said, place="color", color=colors[-1], old_color=colors[0] if len(colors) > 1 else "",
                line=next(iter(heard.clause.lines), None), pace=_pace(heard), every=heard.has("pair"))  # "60봉선은 빨간색으로"


def _draw(heard: Heard) -> list[Wish]:
    if heard.conditions or not heard.clause.lines and not heard.clause.amounts and (heard.own or heard.traded):
        return _mark(heard, "highlight")
    subject = heard.subject if heard.named else None
    color, lines, level = next(iter(heard.datas("color")), ""), heard.clause.lines, heard.clause.take("원")
    colors = _colors(heard, len(lines) + bool(level))
    first = colors.pop(_level_at(heard)) if level else ""  # "5만 원에 가로선 그리고 20봉선은 파란색으로"
    out = [Wish("plot", heard.said, line=line, subject=subject, color=own) for line, own in zip(lines, colors)]
    if level:
        out.append(Wish("hline", heard.said, amount=level, color=first))
    if not out and color:  # "노란색 말고 초록색으로 보여 줘"
        return [_recolor(heard, heard.datas("color"))]
    if not out and not heard.failed:
        raise Unclear("무엇을 그릴지 알려 주세요. '20봉 평균'이나 'VWAP'처럼요.")
    return out


def _level_at(heard: Heard) -> int:
    """그릴 것들 가운데 가격이 몇 번째인지."""
    kinds = [p.kind for p in heard.used if p.kind in _DRAWABLE or p.kind == "amount" and p.data.unit == "원"]
    return kinds.index("amount") if "amount" in kinds else -1


def _colors(heard: Heard, count: int) -> list[str]:
    """그릴 것마다 말한 색: "20봉선 파란색, 60봉선 빨간색". 색을 먼저 말하기도 하고, 나란히 부른 것들은 뒤에 말한 색을 함께 쓴다."""
    told = [p for p in heard.used if p.kind in (*_DRAWABLE, "color") or p.kind == "amount" and p.data.unit == "원"]
    if not count or sum(p.kind != "color" for p in told) != count:
        return [next(iter(heard.datas("color")), "")] * count
    out: list[str] = []
    first = told[0].kind == "color"
    for at, piece in enumerate(told):
        if piece.kind == "color":
            continue
        near = told[at - 1 :: -1] if first else told[at + 1 :]
        beside = first or bool(near) and near[0].kind == "color" or piece.josa in _LISTED
        out.append(next((p.data for p in near if p.kind == "color"), "") if beside else "")
    return out


# ---- 고치기 --------------------------------------------------------------------


def _remove(heard: Heard) -> list[Wish]:
    if (colors := heard.datas("color")) and heard.drawn != "alert":
        return [Wish("remove", heard.said, place="color", color=colors[0])]
    if heard.has("pair") and not heard.conditions:  # "볼린저밴드 빼 줘"
        return [Wish("remove", heard.said, place="band")]
    subject = heard.named[-1].data if heard.named else None
    every = EVERY.search(heard.said) is not None
    if heard.conditions and _SOLD.search(heard.said):  # "60봉 평균이 깨지면 파는 거 없애 줘"
        return [Wish("remove", heard.said, [c], place="sell", subject=c.subject) for c in heard.conditions]
    if heard.conditions and all(s.place in ("entry", "time") for s in heard.settings):  # "코스피 오를 때만 사는 조건은 빼 줘"
        heard.settings.clear()
    if heard.drawn and not heard.conditions:  # "최고가 선 빼 줘"
        renamed = any(s.place == "name" for s in heard.settings)  # "초록선 이름은 이십봉선으로 하고 알림은 빼 줘"
        lines = [] if renamed else [line for line in heard.clause.lines if line != CLOSE]  # "평균 가격 선"은 한 가지다
        return [Wish("remove", heard.said, place=heard.drawn, line=line, subject=subject, exact=not heard.clause.unsized,
                     pace=_pace(heard)) for line in lines or [None]]
    if heard.clause.lines:  # "매수 조건에서 거래량 빼 줘"
        heard.settings = [s for s in heard.settings if s.place != "entry"]
    if heard.settings:
        return [Wish("remove", heard.said, place=s.place, target=s.whose, every=every) for s in heard.settings]
    if heard.conditions:  # "코스피가 오를 때 조건은 빼 줘"
        return [Wish("remove", heard.said, [c], place="condition", subject=c.subject, every=every) for c in heard.conditions]
    if not subject and not heard.quoted and not heard.clause.lines:
        if heard.clause.take("분"):  # "30분 제한은 빼 줘"
            return [Wish("remove", heard.said, place="max_hold")]
        raise Unclear("코드를 통째로 지우지는 않아요. 편집기에서 직접 지우거나, '새 전략으로 …'라고 말하면 새로 써 드려요."
                      if WHOLE.search(heard.said) else "무엇을 뺄지 알려 주세요. '거래량 조건은 빼 줘'처럼요.")
    if subject and subject.kind != "index" and not heard.quoted and not heard.clause.lines and "조건" not in heard.said:
        return [Wish("remove", heard.said, place="stock", subject=subject)]
    return [Wish("remove", heard.said, place="condition", line=line, subject=whose, text=heard.quoted, every=every,
                 exact=not heard.clause.unsized, pace=_pace(heard)) for line, whose in _listed(heard)]


def _listed(heard: Heard) -> list[tuple[Line | None, Subject | None]]:
    """ "거래량이랑 코스피 조건", "하이닉스 거래량이랑 한미반도체 최고가 조건": 말한 차례로 (무엇을, 누구의)를 짝짓는다."""
    out: list[tuple[Line | None, Subject | None]] = []
    owners, lines, whose = {p.start: p.data for p in heard.named}, iter(heard.clause.lines), None
    for piece in heard.used:
        if piece.kind == "instead":  # "코스피 말고 거래량 조건을"
            out, whose = [], None
        elif piece.start in owners:
            whose = owners[piece.start]
            out.append((None, whose))
        elif piece.kind in _DRAWABLE and (line := next(lines, None)):
            mine = whose if whose and (whose.kind != "index" or line == CHANGE) else None  # 지수에는 등락률만 있다
            if mine and out[-1] == (None, mine):
                out.pop()
            out.append((line, mine))
    return out or [(None, None)]


def _add(heard: Heard) -> list[Wish]:
    """ "거래량 3배 이상 조건도 추가해 줘", "손절 2% 넣어 줘", "20봉 평균 추가해 줘"."""
    if heard.conditions:
        return [Wish("buy", heard.said, heard.conditions, heard.before, heard.window)]
    if heard.named and heard.named[-1].data.kind == "index":
        raise Unclear("지수가 어떨 때인지 알려 주세요. '코스닥이 오를 때만 사 줘'처럼요.")
    if _BUYING.search(heard.said) and not heard.settings and not heard.clause.lines:  # "10주 사는 것도 넣어 줘"
        return [Wish("buy", heard.said, target=heard.named[-1].data if heard.named else None,
                     amount=heard.clause.take("주", "원"), own="own")]
    if re.search("조건|시간", heard.said) and not heard.settings and not heard.clause.lines and not heard.named:
        return [Wish("buy", heard.said)]  # "조건 하나 더해 줘. RSI 70 이하일 때만", "시간도 넣어 줘 9시 반부터 2시까지"
    if heard.named and not heard.settings and not heard.clause.lines:
        return [Wish("buy", heard.said, target=heard.named[-1].data, also=True)]  # "삼성전자 추가해 줘"
    return settle(heard) or _draw(heard)


def change(heard: Heard) -> list[Wish]:
    """ "손절을 2%로", "10분을 5분으로", "한미반도체를 리노공업으로"."""
    if any(s.place == "name" for s in heard.settings):
        raise Unclear("선이나 알림에 붙인 이름은 말로 바꾸지 못해요. 코드에서 따옴표 안의 글자를 고쳐 주세요." if _LABELED.search(heard.said) else
                      "새 이름을 함께 말해 주세요. '전략 이름을 하이닉스 따라잡기로 바꿔 줘'처럼요.")
    if worded := next((s.place for s in heard.settings if s.place.endswith(" text")), ""):
        return [_reworded(heard, worded)]
    if swap := _swapped(heard):
        heard.named = heard.named[1:]  # 뒤에 말한 값은 새 종목의 것이다: "기아 말고 현대차 손절을 3%로"
        rest = change(heard) if heard.settled or heard.clause.amounts else []
        return [replace(swap, place="value" if rest else ""), *rest]
    spoken = [p for p in heard.used if p.kind not in ("filler", "vague", "comma", "action")]
    if len(spoken) == 1 and heard.named and spoken[0].josa in ("로", "으로") and heard.has("action"):  # "리노공업으로 바꿔 줘"
        return [Wish("swap", heard.said, target=heard.named[0].data)]
    if heard.has("instead") and (bases := [b for b in heard.datas("basis") if b in _BASE_CODES]):  # "시가 말고 전일 종가 기준으로"
        return [Wish("change", heard.said, place="base", text=_BASE_CODES[bases[-1]])]
    if (ranks := heard.datas("rank")) and not heard.conditions:  # "거래량 많은 순 말고 많이 오른 순으로 골라 줘"
        count = heard.clause.take("종목")
        return [Wish("buy", heard.said, rank=ranks[-1][0], count=int(count.value) if count else None)]
    if colors := heard.datas("color"):
        return [_recolor(heard, colors)]
    if heard.has("other_color") and not heard.conditions:
        raise Unclear(NO_COLOR)
    if heard.settings:
        if not heard.settled:
            raise Unclear("얼마로 바꿀지 알려 주세요. '손절을 2%로 바꿔 줘'처럼요.")
        return settle(heard)
    last = heard.conditions[-1] if heard.conditions else None
    if last and (last.move or last.held) and (new := heard.clause.take("분" if last.held else "%")):
        return [_resettled(heard, last, new)]  # "3% 오르면 팔라고 한 거 4%로 고쳐 줘"
    if len(heard.conditions) == 2 and all(c.is_time for c in heard.conditions):  # "10시에 사는 거 11시로 바꿔 줘"
        old, new = heard.conditions
        if _SOLD.search(heard.said):
            return [Wish("sell", heard.said, [_until_sold(new, alone=True)], target=_whom(heard))]
        if _BOUGHT.search(heard.said):
            new = replace(new, replaces=old.code.split('"')[1])
            return [Wish("change", heard.said, [new], place="condition")]
    if heard.conditions:  # "SK하이닉스가 5% 오를 때로 바꿔 줘"
        return [Wish("change", heard.said, heard.conditions, heard.before, place="condition")]
    lines, amounts = heard.clause.lines, heard.datas("amount")
    kinds = [line.code.split("(")[0] for line in lines]
    if sorted(kinds) == ["ema", "sma"] and heard.clause.unsized:  # "이평 말고 지수이평으로". 봉 수는 그대로 둔다
        return [Wish("change", heard.said, place="average", text=kinds[1])]
    if heard.has("pace"):
        return _by_pace(heard)
    if len(lines) == 2 and lines[0].unit == lines[1].unit:  # "20봉 평균을 60봉 평균으로"
        return [Wish("change", heard.said, place="line", old_line=lines[0], line=lines[1])]
    if not amounts:
        if heard.answered:
            return []
        if heard.bought and len(heard.named) == 1 and heard.named[0].data.kind != "index" and heard.named[0].josa in ("로", "으로"):
            return [Wish("swap", heard.said, target=heard.named[0].data)]  # "종목을 테크윙으로 바꿔 줘"
        raise Unclear(CHANGE_WHAT)
    windowed = lines and (lines[0].unit == "수량" or lines[0].code.startswith(("highest", "lowest")))
    if windowed and len(amounts) == 1 and amounts[0].unit in ("봉", "분"):  # "거래량 평균은 30봉으로", "최고가를 1시간으로"
        return [Wish("change", heard.said, place="bars", line=lines[0], amount=amounts[-1])]
    if lines and amounts[-1].unit == "봉":  # "20봉 평균을 60봉으로"
        return [Wish("change", heard.said, place="line", old_line=lines[0], line=_rebarred(lines[0], amounts[-1].code))]
    return [_number(heard, pieces) for pieces in _by_unit(heard)]


def _pace(heard: Heard) -> str:
    """ "긴 평균선"의 long. 봉 수를 말했거나 짧은 것과 긴 것을 모두 말했으면 빈 글자."""
    told = heard.datas("pace")
    return told[0] if len(told) == 1 and heard.clause.unsized else ""


def _by_pace(heard: Heard) -> list[Wish]:
    """ "짧은 평균은 10봉, 긴 평균은 30봉으로". 지금 몇 봉인지는 코드를 봐야 안다."""
    told = [p for p in heard.used if p.kind == "pace" or p.kind == "amount" and p.data.unit in ("봉", "")]
    if [p.kind for p in told] != ["pace", "amount"] * len(heard.clause.lines):
        raise Unclear("짧은 평균과 긴 평균을 몇 봉으로 바꿀지 알려 주세요. '짧은 평균을 10봉으로 바꿔 줘'처럼요.")
    return [Wish("change", heard.said, place="line", old_line=line, line=_rebarred(line, bars.data.code), pace=pace.data)
            for line, pace, bars in zip(heard.clause.lines, told[::2], told[1::2])]


_BASE_CODES = {"전날": "prev_day_close", "시가": "day_open"}  # 얼마나 움직였는지를 어디에서 재는지
_DRAWABLE = ("measure", "average", "extreme")
_LISTED = ("", "과", "와", "랑", "이랑", "하고")
_BUYING = re.compile(r"사는\s?(?:거|것|걸|규칙|부분|조건)|(?:매수|주문)\s?(?:도|규칙)")
_THING = r"\s?(?:거|것|걸|건|규칙|조건|부분|줄|시각|시간)"
_SOLD = re.compile(r"(?:파는|팔리는|팔(?:라고|기로|게|도록)\s?(?:한|했던|하는|되는)|매도하는|청산하는|정리하는|터는|던지는|매도|청산)" + _THING)
_BOUGHT = re.compile(r"(?:사는|사(?:라고|기로|게|도록)\s?(?:한|했던|하는|되는)|매수하는|매수)" + _THING)


def _reworded(heard: Heard, place: str) -> Wish:
    """ "알림 문구를 “지금 확인”으로", "표시 글자 “위로” 말고 “돌파”로"."""
    told = heard.datas("text")
    if not told:
        name = "알림 문구를" if place == "alert text" else "표시 글자를"
        raise Unclear(f"새로 적을 말을 따옴표로 감싸 주세요. '{name} “지금 확인”으로 바꿔 줘'처럼요.")
    return Wish("change", heard.said, place=place, text=told[-1], which=told[0] if len(told) > 1 else "")


def _resettled(heard: Heard, last: Condition, new: Amount) -> Wish:
    """ "3% 오르면 파는 거 2%로"는 익절이고, "2% 떨어지면 사는 거 3%로"는 사는 조건이다. 말하지 않았으면 숫자로 찾는다."""
    kind = "max_hold" if last.held else "take_profit" if last.move > 0 else "stop_loss"
    sold, piece = last.held or _SOLD.search(heard.said), next(p for p in reversed(heard.used) if p.data == new)
    step = 0 if piece.josa in AIMS else heard.step
    if sold:
        return Wish("change", heard.said, place=kind, target=last.subject, amount=new, step=step)
    return Wish("change", heard.said, place="condition" if _BOUGHT.search(heard.said) else "", subject=last.subject,
                old=Amount(abs(last.move), "%"), amount=new, step=step)


def _number(heard: Heard, pieces: list[Piece], place: str = "") -> Wish:
    """ "3%를 5%로", "10주로", "2% 올려 줘"처럼 어디인지는 숫자로만 말한 것."""
    amount, line = pieces[-1].data, next(iter(heard.clause.lines), None)
    was = pieces[0].data if len(pieces) > 1 else None
    sized = amount.unit == "주" or amount.unit == "원" and _EACH_WON.search(heard.said) or was and was.unit == "주"
    whose = heard.named[-1].data if heard.named else None
    return Wish("change", heard.said, place=place or ("condition" if line else "amount" if sized else ""), line=line,
                text=heard.quoted, subject=whose, target=whose if sized else None,
                old=pieces[0].data if len(pieces) > 1 else None, amount=amount,
                step=0 if heard.has("instead") or pieces[-1].josa in AIMS else heard.step)  # "10주에서 3주 줄여 줘"는 7주다


def _by_unit(heard: Heard) -> list[list[Piece]]:
    """고칠 곳마다 [예전 값, 새 값]이나 [새 값]. "두 종목 말고 네 종목까지, 종목당 30만 원"은 두 곳을 고치라는 말이다."""
    if pairs := _paired(heard):
        return pairs
    pieces = [p for p in heard.used if p.kind == "amount"]
    if len(pieces) == 2 and pieces[0].josa in (*_OBJECT, "에서") and {p.data.unit for p in pieces} == {"주", "원"}:
        return [pieces]  # "10주를 5만 원으로"
    groups: dict[str, list[Piece]] = {}
    for piece in pieces:
        groups.setdefault(piece.data.unit, []).append(piece)
    apart = len(groups) > 1 and all(len(found) > 1 or unit in ("주", "원", "종목") for unit, found in groups.items())
    return list(groups.values()) if apart else [pieces]


def _paired(heard: Heard) -> list[list[Piece]]:
    """ "5봉 20봉 말고 10봉 60봉으로"는 5봉을 10봉으로, 20봉을 60봉으로 바꾸라는 말이다. 짝이 하나도 없으면 비어 있다."""
    pieces = [p for p in heard.used if p.kind == "amount"]
    middle = next((p.start for p in heard.used if p.kind == "instead"), 0)
    old, out = [p for p in pieces if p.start < middle], []
    for new in [p for p in pieces if p.start > middle]:
        was = next((p for p in old if _same_kind(p.data.unit, new.data.unit)), None)
        if was:
            old.remove(was)
        out.append([was, new] if was else [new])
    if len(out) > 1 and all(len(pair) > 1 and not any(p.data.unit for p in pair) for pair in out):  # "5 20 말고 10 60으로"
        out = [[replace(p, data=replace(p.data, unit="봉")) for p in pair] for pair in out]
    return out if any(len(pair) > 1 for pair in out) else []


def _same_kind(old: str, new: str) -> bool:
    """서로 바꿔 쓸 수 있는 단위인지. 사는 양은 주로도 금액으로도 말한다."""
    return old == new or not old or not new or {old, new} == {"주", "원"}


def settle(heard: Heard, settings: list[Setting] | None = None) -> list[Wish]:
    """ "익절은 5%, 손절은 2%"를 하나씩."""
    out = []
    for s in heard.settled if settings is None else settings:
        place, amount = s.place, s.new
        if place == "daily_loss_limit" and amount.unit == "%" and not _DAILY.search(heard.said):  # "손실은 2%에서 끊어 줘"
            place = "stop_loss"
        each = amount.unit == "주" or re.search("어치|원치|씩", heard.said) and not _is_limit(heard, amount)
        if place == "max_order_amount" and each:  # "한 번에 50만 원어치씩", "한 번에 2주"는 한도가 아니라 사는 양이다
            place = "amount"
        if place == "stop_loss":  # "손절은 -2%"
            amount = replace(amount, value=abs(amount.value))
        # "20주로 늘려 줘"는 새 값이고 "3주 늘려 줘"는 그만큼이다. "2배로 줄여 줘"는 두 배로 하라는 말이 아니다
        aimed = s.aimed and amount.unit != "배" or s.old and heard.has("instead") or s.new is not heard.settings[-1].new
        out.append(Wish("guard" if place in LIMITS else "change", heard.said, place=place, target=s.whose, old=s.old,
                        amount=amount, step=0 if aimed else heard.step))
    return out


def _swapped(heard: Heard) -> Wish | None:
    """ "한미반도체 말고 리노공업", "한미반도체를 리노공업으로", "코스피 대신 코스닥"."""
    names = heard.named  # "SK하이닉스 공급사"는 하나로 세어져 있다
    if len(names) != 2:
        return None
    between = [p for p in heard.used if names[0].start <= p.start < names[1].start  # "코스피 조건을 코스닥으로"
               and p.kind not in ("vague", "comma") and (p.kind != "filler" or p.josa)]
    plain = len(between) == 1 and names[0].josa in ("", "은", "는", "이", "가")  # "한미반도체는 너무 비싸다 하이닉스로 바꿔"
    if heard.has("instead") or names[1].josa in ("로", "으로") and (plain or any(p.josa in _OBJECT for p in between)):
        return Wish("swap", heard.said, subject=names[0].data, target=names[1].data)
    return None


def _rebarred(line: Line, bars: str) -> Line:
    """같은 선을 다른 봉 수로."""
    return Line(re.sub(r"[^ ,]+(?=\)$)", bars, line.code), line.unit, re.sub(r"\d+[봉분]", f"{bars}봉", line.name))
