"""사용자가 바라는 일. 문장을 읽는 쪽(reader)이 만들고, 코드를 고치는 쪽(writer)이 읽는다."""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Literal as OneOf

from .amounts import Amount
from .phrasebook import Line
from .pieces import Subject

LAST_BUY = "15:20"  # 이 시각부터는 새로 사지 않는다


@dataclass(frozen=True, slots=True)
class Condition:
    """조건 하나. code 의 `@`는 종목 자리, `<20분>`은 봉 수 자리다(phrasebook 의 규칙)."""

    code: str
    said: str  # 사용자가 쓴 말
    subject: Subject | None = None  # 문장에 없으면 None. 코드를 보고 정한다
    joint: OneOf["and", "or"] = "and"  # 다음 조건과 잇는 말
    move: Decimal | None = None  # 기준을 말하지 않은 "3% 오르면"의 3. 파는 규칙에서는 산 가격과 견준다. 내리면 음수다
    held: Amount | None = None  # "산 지 30분이 지나면"
    many: int = 1  # 묶음에서 이만큼의 종목이 맞으면
    vague: str = ""  # 숫자를 말하지 않아 대신 정한 것. 답에 적고 되묻는다: "급증", "오름" 같은 말
    note: str = ""  # 어떻게 알아들었는지
    bought: str = ""  # 같은 움직임을 산 가격에서 잰 식. 기준을 말하지 않은 파는 조건은 이 식으로 쓴다
    unsaid: OneOf["", "start", "end"] = ""  # "1시까지만"처럼 시간대의 한쪽만 말했을 때, 말하지 않은 쪽
    among: OneOf["", "any", "every"] = ""  # 여러 종목 가운데 "하나라도", "둘 다". 말하지 않았으면 빈 글자
    since: bool = False  # "10시가 되면". 홀로 있으면 10시의 봉 하나이고, 다른 조건과 함께면 그때부터 계속이다
    replaces: str = ""  # "11시 말고 1시로"의 11시. 시간대의 어느 쪽을 바꿀지 고른다

    @property
    def is_time(self) -> bool:
        """시간대 하나인지."""
        return self.code.startswith("between_time(")

    @property
    def one_bar(self) -> bool:
        """ "10시에"처럼 봉 하나만 가리키는 시각인지."""
        return re.fullmatch(r'between_time\("(\d\d:\d\d)", "<\1>"\)', self.code) is not None

    def onward(self) -> Condition:
        """ "10시가 되면"을 그때부터 계속으로 넓힌다. 다른 조건은 그대로 돌려준다."""
        if not self.since or not self.one_bar:
            return self
        start = self.code.split('"')[1]
        return replace(self, code=f'between_time("{start}", "{LAST_BUY}")', unsaid="end", since=False)


@dataclass(slots=True)
class Wish:
    """동사 하나로 끝나는 요청."""

    kind: OneOf[
        "buy", "sell", "max_slip", "if_unfilled", "guard", "only_alert", "highlight", "mark", "alert", "plot", "hline",
        "remove", "loosen", "change", "keep", "swap", "interval", "rename", "explain",
    ]
    said: str = ""
    conditions: list[Condition] = field(default_factory=list)
    before: list[Condition] = field(default_factory=list)  # "…하면 10분 안에"의 앞쪽 조건
    window: Amount | None = None
    target: Subject | None = None  # 사고팔 종목이나 묶음. 고치는 말이면 누구의 손절이나 수량인지
    amount: Amount | None = None  # 사는 양이나 새 값
    step: int = 0  # "3주 늘려 줘"면 1, "3주 줄여 줘"면 -1. 새 값이 아니라 그만큼 옮긴다
    old: Amount | None = None  # "3%를 5%로"의 3%
    count: int | None = None  # 묶음에서 많아야 몇 종목
    place: str = ""  # 고치거나 뺄 곳의 이름(phrasebook.PLACES). 조건이면 "condition"
    line: Line | None = None  # 그릴 선, 또는 고치거나 뺄 조건이 재는 값
    pace: OneOf["", "short", "long"] = ""  # "짧은 평균은 10봉으로". 코드에 있는 평균 가운데 봉 수가 가장 적거나 많은 것이다
    exact: bool = False  # "60분선 조건"처럼 봉 수까지 말했는지. 그러면 봉 수가 같은 것부터 찾는다
    old_line: Line | None = None  # "20봉 평균을 60봉 평균으로"의 20봉 평균
    subject: Subject | None = None  # 그 선이나 조건이 보는 종목
    color: str = ""
    old_color: str = ""
    text: str = ""  # 따옴표 안의 말: 새 이름, 알림에 쓸 말, 고칠 카드의 문장. 그대로 둘 것이면 그것을 부른 말
    also: bool = False  # "삼성전자도 사 줘": 지금 규칙에 더한다
    joined: bool = False  # 같은 말에서 앞에 사는 규칙이 또 있었는지. 그 종목을 전부터 사고 있었으면 그 규칙을 고친다
    fresh: bool = False  # "새로 써 줘": 지금 규칙을 버린다
    afresh: bool = False  # "지금 조건 대신 …하면 사 줘": 사는 조건만 새로 쓴다
    turned: bool = False  # "…하면 사는 걸로 바꿔 줘": 지금 조건에 더하라는 말이 아닐 수 있다
    now: bool = False  # "지금 10주 사 줘": 전략이 아니라 주문을 바라는 말이다
    rank: str = ""  # 묶음에서 먼저 살 종목을 고르는 기준(phrasebook.RANKS)
    only: bool = False  # "떨어지면 사지 마", "5배일 때만 칠해 줘": 새로 만들지 않고 지금 있는 것을 고친다
    gone: list[Wish] = field(default_factory=list)  # "A일 때 말고 B일 때"의 A를 빼는 일. 이 일이 되었을 때만 함께 한다
    every: bool = False  # "시간 조건 싹 다 빼 줘": 여럿이어도 묻지 않는다
    sole: bool = False  # "오전에는 기아만 사 줘"처럼 그 종목만 사라고 했는지
    kept: OneOf["", "사는", "파는"] = ""  # "…하면 사지 말고 알려 줘"처럼 알리기만 하라고 했을 때, 그대로 둔다고 알릴 규칙
    failed: bool = False  # 조건을 말했는데 옮기지 못했는지. 양만 남은 말로 지금 규칙의 양을 바꾸면 안 된다
    half: bool = False  # "또는"으로 이은 조건 가운데 옮기지 못한 것이 있는지. 남은 것만 지금 규칙에 더하면 뜻이 좁아진다
    own: str = ""  # "조건이 맞으면", "알림이 울리면"처럼 코드에 이미 있는 조건을 가리켰으면 그 종류(phrasebook.OWN)
    which: str = ""  # 보기에서 고른 조건의 이름

    @property
    def only_when(self) -> bool:
        """ "오전에만 살래"처럼 무엇을 살지 말하지 않고 시간대만 말했는지."""
        return bool(self.conditions) and all(c.is_time for c in self.conditions) and not (self.target or self.amount)


@dataclass(frozen=True, slots=True)
class Unread:
    """옮기지 못한 말과 그 까닭."""

    said: str
    why: str = ""


@dataclass(slots=True)
class Request:
    """한 번의 메시지에서 읽은 것."""

    text: str
    wishes: list[Wish] = field(default_factory=list)
    unread: list[Unread] = field(default_factory=list)
    pending: list[Condition] = field(default_factory=list)  # 조건만 말하고 무엇을 할지는 말하지 않았다
    talk: str = ""  # 코드를 고치라는 말이 아닌 것. rules._TALK 의 이름
    lost_name: str = ""  # 종목을 말한 자리에 있는데 종목명에 없는 말
    lost_group: bool = False  # 그 말이 "반도체주"처럼 묶음을 부른 것인지
