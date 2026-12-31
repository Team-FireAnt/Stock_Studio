"""지어낸 회사와 테마 (검증 20).

회사마다 크기 순위를 하나씩 준다. 큰 회사일수록 계약, 테마, 뉴스에 자주
나온다. 그래야 진짜처럼 몇 곳에 선이 몰린다.
"""

import numpy as np

from knowledge_graph.storage.graph_rows import TableRows

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# DB의 번호는 자리와 다르다. 둘을 섞어 쓰면 드러나게 일부러 띄워 놓는다.
FIRST_COMPANY = 1_001
FIRST_THEME = 11_001


class CompanyPool:
    """자리마다 크기 순위가 있는 회사들. 순위는 0이 가장 크다."""

    def __init__(self, random: np.random.Generator, count: int) -> None:
        self._random = random
        self.ranks = random.permutation(count)

    def __len__(self) -> int:
        return len(self.ranks)

    @property
    def sales(self) -> np.ndarray:
        """매출의 크기. 견주기만 하므로 단위는 없다."""
        return (self.ranks + 1.0) ** -_SALES_SLOPE

    def choose(self, count: int, slope: float) -> np.ndarray:
        """`slope`가 1이면 순위의 역수대로 고르고, 0이면 고르게 고른다."""
        weights = (self.ranks + 1.0) ** -slope
        shares = weights / weights.sum()
        return self._random.choice(len(self), count, p=shares)

    def choose_members(self, count: int, slope: float) -> np.ndarray:
        """같은 회사를 두 번 고르지 않는다."""
        weights = (self.ranks + 1.0) ** -slope
        shares = weights / weights.sum()
        return self._random.choice(len(self), count, replace=False, p=shares)

    def find_by_rank(self, rank: int) -> int:
        return int(np.flatnonzero(self.ranks == rank)[0])


def create_company_rows(count: int) -> TableRows:
    """코드는 99로 시작해서 진짜 종목과 겹치지 않는다."""
    names = ("number", "name", "name_en", "code", "market", "country")
    rows = [
        (
            FIRST_COMPANY + i,
            f"가상회사{i}",
            None,
            f"99{i:04d}",
            "KOSPI" if i % 3 == 0 else "KOSDAQ",
            "KR",
        )
        for i in range(count)
    ]
    return TableRows(names, rows)


def create_theme_rows(count: int) -> TableRows:
    names = ("number", "code", "name", "source")
    rows = [
        (FIRST_THEME + i, f"T{i:03d}", f"가상테마{i}", "ls")
        for i in range(count)
    ]
    return TableRows(names, rows)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_SALES_SLOPE = 1.1
