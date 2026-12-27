"""종목 질문에 답할 때 쓰는 사실. 저장된 관계, 시세, 공시만 문장으로 옮기고, 까닭이나 앞일은 말하지 않는다.

주제마다 파일이 하나씩이고, Facts 는 그것을 모두 모은 것이다.

- facts_words      날짜와 금액, 등락을 말로 옮기는 법
- facts_base       사실을 담는 모양(Block, Line, Span)과 하루 기록을 읽는 법
- facts_relations  납품 관계와 테마            facts_together  함께 움직인 기록
- facts_prices     하루나 기간의 시세          facts_values    상한가나 시가총액 같은 값 하나
- facts_days       날을 찾거나 세는 것         facts_hours     하루 가운데의 때와 장이 열리는 시간
- facts_papers     공시와 기사                facts_compare   때끼리, 종목끼리 견주기
- facts_sums       산 가격이나 주식 수로 하는 셈
"""
from __future__ import annotations

from .facts_base import Block, Line
from .facts_compare import Compared
from .facts_days import Days
from .facts_prices import Prices
from .facts_sums import Sums
from .facts_together import Together
from .facts_values import Values

__all__ = ["Block", "Facts", "Line"]


class Facts(Prices, Values, Days, Together, Compared, Sums):
    """종목 하나나 여럿에 대해 저장된 사실."""
