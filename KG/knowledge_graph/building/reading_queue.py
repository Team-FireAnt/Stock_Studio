"""AI에게 여러 질문을 한꺼번에 묻는다 (검증 5, 9).

답을 기다리는 동안 공시와 다른 기사는 계속 들어간다. 답은 DB에 쌓이고, 넣는
쪽은 답이 다 온 기사만 넣는다.
"""

from collections.abc import Iterable
from concurrent.futures import Executor, Future

from knowledge_graph.clock import now
from knowledge_graph.moments import convert_seconds
from knowledge_graph.reading.question_desk import OpenQuestion


class ReadingQueue:
    """`pool`이 스레드의 수만큼 나란히 묻는다. `close`하면 함께 닫는다."""

    def __init__(self, pool: Executor, wait_seconds: float) -> None:
        self._pool = pool
        self._wait = convert_seconds(wait_seconds)
        self._asking: dict[str, Future] = {}
        self._ask_again_at: dict[str, int] = {}

    def ask(self, questions: Iterable[OpenQuestion]) -> None:
        """묻고 있거나 방금 답하지 않은 질문은 다시 묻지 않는다."""
        self._collect_finished()
        for question in questions:
            is_waiting = now() < self._ask_again_at.get(question.key, 0)
            if question.key not in self._asking and not is_waiting:
                future = self._pool.submit(question.ask)
                self._asking[question.key] = future

    def close(self) -> None:
        """묻고 있던 답은 받아서 적고, 시작하지 않은 질문은 버린다."""
        self._pool.shutdown(cancel_futures=True)

    def _collect_finished(self) -> None:
        """답이 온 질문은 다시 올라오지 않는다. 올라오면 답하지 않은 것이다."""
        moment = now()
        self._ask_again_at = {
            key: at for key, at in self._ask_again_at.items() if at > moment
        }
        finished = [key for key, item in self._asking.items() if item.done()]
        for key in finished:
            future = self._asking.pop(key)
            self._ask_again_at[key] = moment + self._wait
            # 답하지 않은 것 말고 다른 까닭으로 실패했으면 여기서 드러난다
            future.result()
