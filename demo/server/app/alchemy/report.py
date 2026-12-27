"""오류와 경고를 모으는 곳. 단계마다 같은 Reporter 를 넘겨받아 적는다."""
from __future__ import annotations

from collections.abc import Sequence

from ..contracts import Check, Diagnostic, Fix, Span, TextEdit
from .korean import josa
from .source import Source, show

# 검사 항목과 이름은 docs/alchemy.md 8절의 표와 같다.
CHECKS = (
    ("syntax", "문법"), ("stock", "종목 코드"), ("type", "타입"), ("future", "미래 데이터 참조"), ("order", "주문 수량 제한"),
    ("duplicate", "중복 주문 방지"), ("stop_loss", "손절 조건"), ("constitution", "거래 헌법 한도"),
)
_CHECK_OF = {
    "E_DELIMITER": "syntax", "E_SYNTAX": "syntax", "E_LITERAL": "syntax", "E_UNSUPPORTED": "syntax",
    "E_STOCK": "stock", "E_GRAPH": "stock",
    "E_UNIT": "type", "E_TYPE": "type", "E_NAME": "type", "E_WINDOW": "type", "E_ARGUMENT": "type",
    "E_HISTORY": "future", "E_ORDER_LIMIT": "order", "E_DUPLICATE_ORDER": "duplicate", "E_STOP_LOSS": "stop_loss",
    "E_CONSTITUTION": "constitution",
}
MAX_ITEMS = 50  # 엉뚱한 글자를 통째로 붙여 넣어도 목록이 끝없이 길어지지 않게 한다


class TooLarge(Exception):
    """펼친 전략이 너무 크다. compile 이 오류로 바꾸어 알린다."""


class Reporter:
    def __init__(self, source: Source):
        self.source = source
        self.items: list[Diagnostic] = []
        self.facts: dict[str, str] = {}  # 통과한 검사 옆에 보여 줄 짧은 설명
        self.blocks_guessed = False  # { } 의 수가 안 맞거나 빠져서, 블록이 어디까지인지 들여쓰기를 보고 짐작했는지
        self._unknown: set[str] = set()
        self._failed: dict[str, list[Diagnostic]] = {}
        self._seen: set[tuple[str, int, int]] = set()

    def error(self, code: str, span: Span, message: str, hint: str = "", *, fixes: Sequence[Fix] = (),
              related: Sequence[tuple[str, Span]] = (), check: str = "") -> None:
        """check 는 코드만으로 검사 항목을 알 수 없을 때만 넣는다(이름을 푸는 단계에서 낸 E_UNSUPPORTED)."""
        check = check or _CHECK_OF[code]
        if item := self._add(code, span, message, hint, fixes, related, check):
            self._failed.setdefault(check, []).append(item)

    def warn(self, code: str, span: Span, message: str, hint: str = "", *, fixes: Sequence[Fix] = ()) -> None:
        self._add(code, span, message, hint, fixes, (), "")

    def _add(self, code: str, span: Span, message: str, hint: str, fixes: Sequence[Fix],
             related: Sequence[tuple[str, Span]], check: str) -> Diagnostic | None:
        key = (code, span.start, span.end)
        if key in self._seen:  # fn 을 여러 번 부르면 같은 자리를 다시 검사한다
            return None
        self._seen.add(key)
        item = Diagnostic(code, message, span, hint, tuple(fixes), tuple(related), check)
        self.items.append(item)
        return item

    def cannot_judge(self, *checks: str) -> None:
        """앞 단계의 오류 때문에 판단할 수 없는 검사. 이미 오류를 찾은 검사는 그대로 실패다."""
        self._unknown.update(checks)

    @property
    def full(self) -> bool:
        """화면에 보여 줄 만큼 이미 모았는지. 그 뒤로는 비슷한 이름을 찾는 것처럼 오래 걸리는 일을 하지 않는다."""
        return len(self.items) >= MAX_ITEMS

    @property
    def failed(self) -> frozenset[str]:
        """통과하지 못한 검사들. 하나도 없으면 비어 있다."""
        return frozenset(self._failed)

    def diagnostics(self) -> tuple[Diagnostic, ...]:
        """소스에 나온 순서. 너무 많으면 오류를 먼저 남기고 앞의 것만 준다."""
        errors_first = sorted(self.items, key=lambda d: (not d.is_error, d.span.start))
        return tuple(sorted(errors_first[:MAX_ITEMS], key=lambda d: (d.span.start, d.span.end)))

    def checks(self) -> tuple[Check, ...]:
        out = []
        for id_, label in CHECKS:
            if bad := self._failed.get(id_):
                first = min(bad, key=lambda d: d.span.start)
                more = f" (모두 {len(bad)}건)" if len(bad) > 1 else ""
                out.append(Check(id_, label, False, f"{first.span.line}행: {first.message}{more}"))
            elif id_ in self._unknown:
                out.append(Check(id_, label, None, "앞의 오류를 고치면 검사해요."))
            else:
                out.append(Check(id_, label, True, self.facts.get(id_, "")))
        return tuple(out)


def replace(label: str, span: Span, text: str) -> Fix:
    """한 자리를 다른 글자로 바꾸는 고칠 방법."""
    return Fix(label, (TextEdit(span.start, span.end, text),))


def change(span: Span, text: str) -> Fix:
    """한 자리를 다른 코드로 바꾸는 고칠 방법. 버튼에 그 코드를 그대로 보여 준다."""
    return replace(f"{josa(show(text), '으로/로')} 바꾸기", span, text)


def wrap(label: str, span: Span, before: str, after: str) -> Fix:
    """한 자리의 앞뒤에 글자를 넣는 고칠 방법."""
    return Fix(label, (TextEdit(span.start, span.start, before), TextEdit(span.end, span.end, after)))
