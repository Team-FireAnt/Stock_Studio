"""화면이 보내는 말을 읽을 때 재생기와 장중 봉이 함께 쓰는 것"""

from typing import Annotated

from pydantic import Field, ValidationError

MAX_CODES = 20
Code = Annotated[str, Field(pattern=r"^[0-9A-Z]{6}$")]
Codes = Annotated[list[Code], Field(min_length=1, max_length=MAX_CODES)]


def to_error_message(error: ValidationError) -> dict:
    reasons = [f"{'.'.join(map(str, item['loc']))}: {item['msg']}" for item in error.errors()]
    return {"type": "error", "message": "; ".join(reasons)}
