"""지식 그래프의 예외.

메시지는 영어로, 어디서 무엇을 기대했고 무엇이 왔는지 적는다.
"""


class GraphError(Exception):
    """지식 그래프가 하던 일을 계속할 수 없다."""


class QuestionError(GraphError):
    """물음에 적힌 값을 읽을 수 없다. `name`은 그 값의 이름이다."""

    def __init__(self, name: str, message: str) -> None:
        super().__init__(f"{name}: {message}")
        self.name = name


class GraphBehindError(GraphError):
    """물은 쪽이 이미 본 번호까지 제때 따라가지 못했다."""


class DisclosureError(GraphError):
    """공시 하나의 표를 읽지 못했다. 그 공시만 건너뛴다."""


class ReaderError(GraphError):
    """AI가 답하지 않았다. 나중에 다시 묻는다."""


class ReaderAbsentError(ReaderError):
    """AI를 쓰지 않기로 하고 돌리는 중이다. 앞에 받아 둔 답만 쓴다."""


class PriceError(GraphError):
    """주가를 읽지 못했다. 주가가 필요한 답은 "모름"이 된다."""


class CollectorError(GraphError):
    """받는 곳이 답하지 않았다. 그동안은 "없음"이 아니라 "모름"이다."""


class SourceDisabledError(GraphError):
    """약관을 확인하기 전이라 꺼 둔 수집기를 켜려고 했다."""


class SecondWriterError(GraphError):
    """번호를 붙이는 프로그램이 이미 하나 돌고 있다."""


class ResetNeededError(GraphError):
    """받는 쪽이 가진 번호가 더는 없다. 처음부터 다시 받아야 한다."""
