"""바라는 일(Wish)을 하나씩 코드에 적용한다.

하나가 실패하면 그 하나만 되돌린다. 까닭은 unread 에, 물어봐야 할 것은 asked 에 남으므로 요청이 말없이 사라지지 않는다.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence

from ..contracts import CompileEnv, Diagnostic
from . import buying, drawing, editing, selling
from .memory import bought_by, waits
from .pieces import Subject
from .wishes import Unread, Wish
from .work import Ask, Cannot, NotYet, Work

_HANDLERS: dict[str, Callable[[Work, Wish], None]] = {
    "buy": buying.buy,
    "sell": selling.sell, "max_slip": selling.max_slip, "if_unfilled": selling.if_unfilled, "guard": selling.guard,
    "highlight": drawing.highlight, "mark": drawing.mark, "alert": drawing.alert, "only_alert": drawing.only_alert,
    "plot": drawing.plot, "hline": drawing.hline,
    "change": editing.change, "remove": editing.remove, "loosen": editing.loosen, "swap": editing.swap, "interval": editing.interval,
    "rename": editing.rename, "explain": editing.explain, "keep": editing.keep,
}
_FIRST = {"interval": 0, "swap": 1, "buy": 2}  # 봉의 길이를 알아야 "20분"이 몇 봉인지 알고, 사는 규칙이 있어야 파는 규칙을 붙인다
_UNREADABLE = ("E_DELIMITER", "E_SYNTAX", "E_LITERAL")


class Writer:
    def __init__(self, source: str, env: CompileEnv):
        self.work = Work.on(source, env)
        self.before = self.work.code
        self.was_ok = bool(self.work.code.buys()) and self.work.compiled().ok  # 고치기 전에도 실행할 수 있었는지
        self.unread: list[Unread] = []
        self.asked: list[Ask] = []
        self.waiting: list[str] = []  # 사는 규칙이 생기면 넣을 말
        self._unsettled: list[Subject | None] = []  # 언제 살지 되물은 종목

    @property
    def unreadable(self) -> Diagnostic | None:
        """지금 코드의 문법 오류. 구문 트리가 온전하지 않으면 어디를 고쳐야 할지 알 수 없다. 핸들러가 아직 없는 것은 괜찮다."""
        framed = self.work.code.framed(self.work.minutes)
        return next((d for d in self.work.compiled(framed).diagnostics if d.code in _UNREADABLE), None)

    def apply(self, wishes: Iterable[Wish], recalled: Sequence[Wish] = ()) -> None:
        """recalled 는 앞에서 미뤄 둔 일들이다(memory). 봉의 길이만 먼저 정하고 나머지는 이번 말 뒤에 붙인다."""
        code, minutes = self.work.code, self.work.minutes
        first = not code.buys()
        # "…때는 사지 마"나 "오전에만 살래. 3% 오르면 10주 사 줘"의 시간은 사는 규칙이 생긴 뒤에 붙인다
        turn = sorted(wishes, key=lambda w: (_FIRST.get(w.kind, 3), w.only or first and w.only_when))
        for wish in _in_turn([*(w for w in recalled if w.kind == "interval"), *turn]):
            self._apply(wish)
            if self.asked and self.asked[-1].id == "rewrite":  # 보기를 고르면 이 말이 통째로 다시 오므로 절반만 옮겨 두지 않는다
                self.work.code, self.work.minutes, self.work.said, self.work.asks = code, minutes, [], {}
                self.asked, self.unread, self.waiting = self.asked[-1:], [], []
                return
        if self.work.code.handler is None:
            self.waiting = [w.said for w in turn if w.kind == "interval"] + self.waiting
        elif self.work.code.buys():
            self._add_recalled(recalled)

    def _add_recalled(self, recalled: Sequence[Wish]) -> None:
        start = len(self.work.said)
        for wish in recalled:
            if wish.kind == "interval":
                self.work.said.append(f"{self.work.minutes}분봉으로 썼어요.")
            else:
                self._apply(wish)
        if told := self.work.said[start:]:
            self.work.said[start:] = ["앞에서 말한 것도 함께 넣었어요.", *told]

    def _apply(self, wish: Wish) -> None:
        work = self.work
        code, minutes, said, asks = work.code, work.minutes, list(work.said), dict(work.asks)
        try:
            _HANDLERS[wish.kind](work, wish)
            for gone in wish.gone:
                editing.give_up(work, gone, code)
            work.check(code)
            work.retold(code)
            return
        except Cannot as why:
            if waits(wish) and (isinstance(why, NotYet) or wish.target and bought_by(work, wish) in self._unsettled):
                self.waiting.append(wish.said)
            else:
                self.unread.append(Unread(wish.said, str(why)))
        except Ask as ask:
            ask.said = wish.said
            self.asked.append(ask)
            self._unsettled += [bought_by(work, wish)] if ask.id in ("when", "also") else []
        work.code, work.minutes, work.said, work.asks = code, minutes, said, asks


def _in_turn(wishes: list[Wish]) -> Iterable[Wish]:
    """ "5봉을 20봉으로, 20봉을 60봉으로"는 뒤의 것부터 바꿔야 5봉이 60봉이 되지 않는다."""
    waiting = list(wishes)
    while waiting:
        first = next((w for w in waiting if w.kind != "change" or w.amount is None and w.line is None or all(
            w is other or other.kind != "change" or (other.old_line != w.line if w.old_line else other.old != w.amount)
            for other in waiting)), waiting[0])
        waiting.remove(first)
        yield first
