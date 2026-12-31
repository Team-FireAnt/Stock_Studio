"""종목 코드의 모양(FE-JSON-08). 있는 종목인지는 시세 서버가 안다."""

from __future__ import annotations

import re

from app.errors import bad_input

_CODE = re.compile(r"[0-9A-Z]{6}")


def check_code(code: str) -> str:
    if not _CODE.fullmatch(code):
        raise bad_input("종목 코드의 모양이 맞지 않으니 종목을 다시 골라 주세요.")
    return code


def check_codes(codes: list[str], *, most: int, what: str, allow_empty: bool = False) -> list[str]:
    """겹친 것을 빼고 순서를 지킨다."""
    checked = list(dict.fromkeys(check_code(code) for code in codes))
    if not checked and not allow_empty:
        raise bad_input(f"{what}을 하나 이상 골라 주세요.")
    if len(checked) > most:
        raise bad_input(f"{what}은 {most}개까지 고를 수 있어요.")
    return checked
