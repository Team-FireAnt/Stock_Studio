"""Claude API에 묻고 정해진 모양의 JSON 하나를 받는다. AI를 부르는 곳은 여기뿐이다.

보내는 것은 사람이 쓴 말, 전략 코드, 종목의 이름과 저장된 사실뿐이다. 메일 주소, 별명, 계좌는 보내지 않는다.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Literal

import anthropic

from app import config

log = logging.getLogger(__name__)

_TRIES_AGAIN = 1  # 잠깐 끊긴 것만 SDK가 다시 해 본다. 사람이 기다리고 있어서 오래 붙들지 않는다
_FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AiUnavailable(Exception):
    """AI의 답을 쓸 수 없다. 까닭은 서버의 기록에만 남긴다."""


class Claude:
    def __init__(self, api_key: str, *, http_client: anthropic.DefaultAsyncHttpxClient | None = None) -> None:
        self._client = anthropic.AsyncAnthropic(api_key=api_key, timeout=config.AI_TIMEOUT_SECONDS, max_retries=_TRIES_AGAIN, http_client=http_client)

    async def close(self) -> None:
        await self._client.close()

    async def ask(self, system: str, messages: list[dict[str, Any]], schema: dict[str, Any], *, effort: Literal["low", "medium", "high"]) -> dict[str, Any]:
        """답을 받고, 이어서 물을 수 있게 그 답을 messages 뒤에 그대로 붙인다.

        앞의 말을 고치면 API가 받지 않으므로 messages는 뒤에 더하기만 한다.
        """
        try:
            answer = await self._client.beta.messages.create(
                model=config.AI_MODEL,
                max_tokens=config.AI_MAX_TOKENS,
                # 안전 장치가 거절하면 API가 알아서 다른 모델로 답하게 한다.
                betas=[_FALLBACK_BETA],
                fallbacks="default",
                # 설명서는 늘 같아서 API가 기억해 두게 한다. 그래서 여기에는 때마다 달라지는 것을 넣지 않는다.
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
                messages=messages,
            )
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as error:
            log.error("Claude API refused our key: %s", error.status_code)
            raise AiUnavailable from error
        except (anthropic.BadRequestError, anthropic.NotFoundError) as error:
            # 잔액, 모델 이름, 요청의 모양처럼 사람이 고쳐야 하는 것이다.
            log.error("Claude API refused the request: %s %s", error.status_code, error.message[:200])
            raise AiUnavailable from error
        except anthropic.APIStatusError as error:
            log.warning("Claude API failed: %s", error.status_code)
            raise AiUnavailable from error
        except anthropic.APIError as error:
            log.warning("could not reach Claude API: %s", type(error).__name__)
            raise AiUnavailable from error
        usage = answer.usage
        log.info(
            "asked %s: %s, input %s, from cache %s, output %s tokens",
            answer.model, answer.stop_reason, usage.input_tokens, usage.cache_read_input_tokens, usage.output_tokens,
        )  # fmt: skip
        if answer.stop_reason != "end_turn":  # 거절했거나, 너무 길거나, 모양을 지키지 못했다
            raise AiUnavailable(answer.stop_reason)
        texts = [block.text for block in answer.content if block.type == "text"]
        try:
            found = json.loads(texts[-1])
        except (IndexError, ValueError) as error:
            log.warning("Claude API gave no JSON")
            raise AiUnavailable from error
        messages.append({"role": "assistant", "content": answer.content})
        return found


def shape(**fields: Any) -> dict[str, Any]:
    """모든 칸이 꼭 있어야 하는 JSON의 모양. 모르는 값은 null로 받는다."""
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}
