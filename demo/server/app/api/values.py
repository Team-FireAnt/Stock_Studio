"""요청에 담겨 오는 값의 모양. 저장하거나 답에 그대로 적을 수 없는 값은 여기서 422 로 걸러진다."""
from __future__ import annotations

from typing import Annotated

from pydantic import Field

Id = Annotated[int, Field(ge=0, lt=2**63)]  # SQLite 가 담을 수 있는 정수는 여기까지다
# 길이를 정하면 UTF-8 로 적을 수 없는 반쪽짜리 글자도 pydantic 이 함께 거른다. 짧은 값에도 길이를 정하는 까닭이다
Word = Annotated[str, Field(max_length=60)]  # 종목코드, 날짜, 시각, 이름
Source = Annotated[str, Field(max_length=100_000)]
