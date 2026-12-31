"""Claude에게 기사를 읽힌다. ANTHROPIC_API_KEY가 있을 때만 쓴다 (검증 5, 30).

받은 답은 여기서 믿지 않는다. 맞는지는 `article_check`와 `same_event_check`가
기사와 견줘 확인한다. 기사를 AI에 넣어도 되는지 약관의 답을 받기 전에는
([확인] 1, 2) 진짜 기사를 보내지 않는다.
"""

import json
from collections.abc import Mapping
from typing import Any

import anthropic
from anthropic import Anthropic
from anthropic.types.beta import BetaMessage

from knowledge_graph.errors import ReaderError
from knowledge_graph.parameters import Parameters
from knowledge_graph.reading.article_reader import ReaderAnswer
from knowledge_graph.reading.claude_instructions import (
    create_article_instruction,
    create_article_schema,
    create_same_event_instruction,
    create_same_event_schema,
)
from knowledge_graph.reading.questions import (
    ArticleQuestion,
    SameEventQuestion,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# 첫 번째에게 묻는다. 임상이나 해킹 기사처럼 안전 장치가 잘못 막은 것은
# 나머지가 차례로 이어받는다. 첫 번째는 보낸 글을 30일 보관해야 쓸 수 있다.
CLAUDE_MODELS = (
    "claude-opus-5-6",
    "claude-opus-5-5",
    "claude-opus-5",
    "claude-opus-4-8",
)


def create_claude_client(key: str, parameters: Parameters) -> Anthropic:
    return Anthropic(
        api_key=key,
        timeout=float(parameters.reader_timeout_seconds),
        max_retries=parameters.reader_retry_count,
    )


class ClaudeReader:
    """답하지 않았거나 답이 끝까지 오지 않았으면 ReaderError다."""

    def __init__(self, client: Anthropic, max_tokens: int) -> None:
        self._client = client
        self._max_tokens = max_tokens

    @property
    def models(self) -> tuple[str, ...]:
        return CLAUDE_MODELS

    def read_article(self, question: ArticleQuestion) -> ReaderAnswer:
        material = {
            "published_on": str(question.published_on),
            "title": question.title,
            "text": question.text,
        }
        instruction = create_article_instruction(question.kinds)
        schema = create_article_schema(question.kinds)
        return self._ask(instruction, material, schema)

    def compare_events(self, question: SameEventQuestion) -> ReaderAnswer:
        material = {
            "new": {
                "summary": question.new_summary,
                "text": question.new_text,
            },
            "known": {
                "summary": question.known_summary,
                "text": question.known_text,
            },
        }
        instruction = create_same_event_instruction()
        return self._ask(instruction, material, create_same_event_schema())

    def _ask(
        self,
        instruction: str,
        material: Mapping[str, Any],
        schema: Mapping[str, Any],
    ) -> ReaderAnswer:
        """기사는 JSON 하나로 감싸서, 글 속의 따옴표로 빠져나오지 못한다."""
        first, *others = CLAUDE_MODELS
        try:
            message = self._client.beta.messages.create(
                model=first,
                fallbacks=[{"model": model} for model in others],
                betas=[_FALLBACK_FEATURE],
                max_tokens=self._max_tokens,
                system=[
                    {
                        "type": "text",
                        "text": instruction,
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                messages=[
                    {
                        "role": "user",
                        "content": json.dumps(material, ensure_ascii=False),
                    }
                ],
                output_config={
                    "effort": _EFFORT,
                    "format": {"type": "json_schema", "schema": schema},
                },
            )
        except anthropic.APIStatusError as error:
            raise ReaderError(
                f"claude: expected an answer but got status "
                f"{error.status_code}, request {error.request_id}"
            ) from error
        except anthropic.APIConnectionError as error:
            raise ReaderError(
                "claude: expected an answer but the connection failed"
            ) from error
        return _read_message(message)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_FALLBACK_FEATURE = "server-side-fallback-2026-07-01"
# 얼마나 깊이 생각할지. 정답지(명세 5.7)로 재서 고친다.
_EFFORT = "medium"


def _read_message(message: BetaMessage) -> ReaderAnswer:
    """길이가 넘쳤거나 거절한 답은 칸이 덜 찼을 수 있어 쓰지 않는다."""
    if message.stop_reason != "end_turn":
        raise ReaderError(
            f"claude: expected a finished answer but got "
            f"{message.stop_reason}, message {message.id}"
        )
    texts = [block.text for block in message.content if block.type == "text"]
    if not texts:
        raise ReaderError(
            f"claude: expected text but got none, message {message.id}"
        )
    return ReaderAnswer(texts[-1], message.model)
