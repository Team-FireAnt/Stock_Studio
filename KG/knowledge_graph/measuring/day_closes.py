"""소식이 그 회사의 종가에 처음 들어가는 날(명세 7.7) (검증 1, 4).

17시에 나온 소식은 하루 봉의 종가에 저녁 거래가 든 회사에는 그날의 것이고,
그렇지 않은 회사에는 다음 거래일의 것이다.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np

from knowledge_graph.graph.graph import Graph
from knowledge_graph.trading_calendar import find_day_close, find_regular_close

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DayCloses:
    """`regular`는 거래일마다 정규장이, `latest`는 저녁 거래까지 끝나는 때다.

    `has_evening`의 줄은 거래일, 칸은 회사의 자리다. 우리 하루 봉이 저녁
    거래까지 담는 회사면 참이고, 그날 저녁에 실제로 거래됐는지는 보지 않는다.
    사고팔 수 있었는데 값이 그대로면 반응이 없던 것이다. `is_unclear`는 어느
    회사의 것에 저녁 거래가 들었는지 모르는 날이다.
    """

    regular: np.ndarray
    latest: np.ndarray
    has_evening: np.ndarray
    is_unclear: np.ndarray

    def find_sessions(
        self, moments: np.ndarray | int, companies: np.ndarray | int
    ) -> np.ndarray:
        """그 시각의 소식이 그 회사에 몇 번째 거래일의 것인지.

        마지막 날이 끝난 뒤면 거래일의 수와 같다. 첫날보다 앞선 것은 모두
        첫날의 것이 되는데, 견줄 앞날이 없는 첫날들은 어차피 재지 않는다.
        """
        sessions, days, is_evening = self._find_evenings(moments)
        return sessions + (is_evening & ~self.has_evening[days, companies])

    def find_first_sessions(self, moments: np.ndarray | int) -> np.ndarray:
        """그 소식이 가장 먼저 들어가는 회사의 날."""
        return self._find_evenings(moments)[0]

    def find_last_sessions(self, moments: np.ndarray | int) -> np.ndarray:
        """그 소식이 가장 늦게 들어가는 회사의 날."""
        sessions, days, is_evening = self._find_evenings(moments)
        return sessions + (is_evening & ~self.has_evening.all(axis=1)[days])

    def find_close(self, day: int, company: int) -> int:
        has_evening = self.has_evening[day, company]
        return int((self.latest if has_evening else self.regular)[day])

    def is_clear(self, first_day: int, last_day: int) -> bool:
        """양끝을 넣어, 모르는 날이 하나도 없는지."""
        return not self.is_unclear[first_day : last_day + 1].any()

    def _find_evenings(
        self, moments: np.ndarray | int
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """저녁 거래까지 보았을 때의 날과, 정규장이 끝난 뒤인지."""
        sessions = np.searchsorted(self.latest, moments, side="right")
        days = np.minimum(sessions, len(self.latest) - 1)
        is_evening = (sessions == days) & (self.regular[days] <= moments)
        return sessions, days, is_evening


def create_day_closes(
    graph: Graph, days: Sequence[date], evening_codes: Collection[str]
) -> DayCloses:
    """`evening_codes`는 KRX가 저녁 장을 열기 전에도 저녁 거래가 든 종목이다."""
    is_listed = np.array(
        [company.code in evening_codes for company in graph.companies.nodes],
        bool,
    )
    is_for_all = np.array([day >= _FIRST_KRX_EVENING for day in days], bool)
    return DayCloses(
        regular=np.array([find_regular_close(day) for day in days], np.int64),
        latest=np.array([find_day_close(day) for day in days], np.int64),
        has_evening=is_for_all[:, None] | is_listed,
        is_unclear=np.array(
            [_UNCLEAR_FIRST <= day <= _UNCLEAR_LAST for day in days], bool
        ),
    )


def create_regular_closes(graph: Graph, days: Sequence[date]) -> DayCloses:
    """예전 기준. 모든 회사의 하루를 늘 15:30에서 가른다."""
    regular = np.array([find_regular_close(day) for day in days], np.int64)
    shape = len(days), len(graph.companies)
    return DayCloses(
        regular, regular, np.ones(shape, bool), np.zeros(len(days), bool)
    )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 이날부터 KRX에도 저녁 장이 있어 모든 종목의 종가가 저녁의 값이다
_FIRST_KRX_EVENING = date(2026, 9, 14)
# 넥스트레이드의 종목이 10개에서 796개로 늘던 때. 종목마다 언제부터인지 모른다.
_UNCLEAR_FIRST = date(2025, 3, 4)
_UNCLEAR_LAST = date(2025, 3, 31)
