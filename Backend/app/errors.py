"""사람에게 그대로 보여 줄 까닭이 있는 거절."""

from __future__ import annotations

from typing import Any


class Refused(Exception):
    """`code`는 화면이 가르는 이름, `message`는 그대로 보여 줄 문장이다(interfaces 2장).

    나머지 칸(`near`, `rule`, `current`, `check`)은 답의 맨 바깥에 함께 담는다.
    """

    def __init__(self, status: int, code: str, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.extra = extra

    def body(self) -> dict[str, Any]:
        return {"error": {"code": self.code, "message": self.message}, **self.extra}


def not_found(message: str = "찾는 것이 없어요.") -> Refused:
    """남의 것과 없는 것을 같은 말로 답한다. 있는지조차 알려 주지 않는다."""
    return Refused(404, "not_found", message)


def bad_input(message: str) -> Refused:
    return Refused(422, "bad_input", message)
