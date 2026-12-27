"""Claude 에 묻기. demo/.env 에 ANTHROPIC_API_KEY 가 있을 때만 쓴다.

무엇을 보낼지는 부르는 쪽(drafter, teller)이 정한다. 답을 쓸 수 없으면 Unavailable 을 내고, 그때는 service 가 규칙으로 대신 답한다.
anthropic 패키지는 불러오는 데 2초쯤 걸려서, 열쇠 없이 켤 때 기다리지 않도록 쓰는 곳에서 불러온다.
"""
from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any
from typing import Literal as OneOf

from ..config import Settings

if TYPE_CHECKING:
    from anthropic import Anthropic, APIError
    from anthropic.types.beta import BetaMessage

log = logging.getLogger("stock-studio.ai")

MAX_TOKENS = 16_000  # 답을 쓰기 전에 생각하는 양까지 들어간다
TIMEOUT_S = 90.0
_URL = "https://api.anthropic.com"


class Unavailable(Exception):
    """Claude 의 답을 쓸 수 없다. 글자는 사용자에게 보여 줄 까닭이고 "…해서"로 끝난다."""


class Claude:
    def __init__(self, client: Anthropic, model: str):
        self._client = client
        self._model = model

    def send(self, system: str, messages: list[dict[str, Any]], schema: dict[str, Any], effort: OneOf["low", "medium"],
             tools: Sequence[dict[str, Any]] = ()) -> BetaMessage:
        """요청 한 번. system 은 바뀌지 않는 글만 담아서 캐시에 남긴다. messages 는 뒤에 덧붙이기만 해야 한다."""
        from anthropic import APIError
        try:
            answer = self._client.beta.messages.create(
                model=self._model, max_tokens=MAX_TOKENS, thinking={"type": "adaptive"},
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}], messages=messages,
                output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
                **({"tools": list(tools)} if tools else {}),
                # 안전 검사가 멈춘 요청을 서버가 다른 모델로 한 번 더 답한다
                fallbacks="default", betas=["server-side-fallback-2026-07-01"],
            )
        except APIError as error:
            log.warning("Claude 호출 실패: %s", type(error).__name__)
            raise Unavailable(_reason(error)) from error
        used = answer.usage
        log.info("Claude %s: 입력 %s, 캐시에서 %s, 출력 %s 토큰",
                 answer.stop_reason, used.input_tokens, used.cache_read_input_tokens, used.output_tokens)
        return answer


def connect(settings: Settings) -> Claude | None:
    """열쇠가 없으면 None. 셸에 떠 있는 다른 열쇠나 주소를 쓰지 않도록 둘 다 적어서 넘긴다."""
    if not settings.anthropic_api_key:
        return None
    from anthropic import Anthropic
    client = Anthropic(api_key=settings.anthropic_api_key, base_url=_URL, timeout=TIMEOUT_S, max_retries=1)
    return Claude(client, settings.anthropic_model)


def answered(message: BetaMessage) -> dict[str, Any] | None:
    """끝까지 쓴 답. 길이가 넘쳐 잘렸거나 정한 모양이 아니면 None 이고, 다시 보내면 될 수 있다."""
    if message.stop_reason == "refusal":
        raise Unavailable("Claude가 이 말에는 답하지 않아서")
    texts = [block.text for block in message.content if block.type == "text"]
    return json.loads(texts[-1]) if message.stop_reason == "end_turn" and texts else None


def _reason(error: APIError) -> str:
    from anthropic import APIStatusError
    if not isinstance(error, APIStatusError):  # 시간이 다 되었거나 길이 끊겼다
        return "Claude에 연결하지 못해서"
    if error.status_code in (401, 403):
        return "Claude API 열쇠가 맞지 않아서"
    return "Claude에 요청이 몰려서" if error.status_code in (429, 529) else "Claude가 요청을 처리하지 못해서"


def strict(properties: dict[str, Any]) -> dict[str, Any]:
    """모든 칸을 채워야 하는 JSON 객체의 모양."""
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}
