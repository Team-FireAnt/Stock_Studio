"""제목만 봐도 뻔한 기사는 AI에게 묻지 않고 뺀다(명세 9.3의 2번).

남기는 경우가 있는 것(주가 이야기 속의 이유, 회사가 낸 전망)은 여기에 넣지
않는다. 규칙을 더할 때는 명세 5.7대로 정답지 전체를 다시 맞혀 본다.
"""

import re

from knowledge_graph.kinds import (
    SKIP_MARKET_SUMMARY,
    SKIP_OPINION,
    SKIP_PERSON,
    SKIP_STOCK_LIST,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def find_obvious_skip(title: str) -> str | None:
    """빼는 이유. 뻔하지 않으면 None이고, 그때는 AI가 읽는다."""
    for pattern, reason in _OBVIOUS_TITLES:
        if pattern.search(title):
            return reason
    return None


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_OBVIOUS_TITLES = (
    (re.compile(r"목표\s*주가|투자\s*의견"), SKIP_OPINION),
    (re.compile(r"^\s*\[(부고|인사|동정)\]"), SKIP_PERSON),
    (re.compile(r"(코스피|코스닥|증시).*(마감|개장)"), SKIP_MARKET_SUMMARY),
    (re.compile(r"(마감|개장)\s*시황"), SKIP_MARKET_SUMMARY),
    (re.compile(r"(상한가|하한가|거래량|상승률|하락률)\s*(상위|종목)"),
     SKIP_STOCK_LIST),
)
