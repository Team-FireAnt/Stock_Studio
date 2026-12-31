"""선을 고치기 전과 뒤를 견줘 달라진 것만 남긴다 (검증 20).

테마 하나가 바뀌면 거기에 속한 수십 곳을 살펴야 하지만 정말 달라지는 것은
적다. 달라진 것만 알면 다시 만들 표를 좁힐 수 있다.
"""

from dataclasses import dataclass

import numpy as np

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# 회사와 종류를 한 숫자로 묶을 때 쓰는 크기. 종류의 자리는 i1이다.
MAX_KINDS = 128


@dataclass(frozen=True)
class LineRecord:
    """한때의 선.

    `cells`는 (회사, 상대, 종류)를, `partners`는 (회사, 같은 테마에 있는
    회사)를 한 숫자로 묶은 것이다. `partners`는 작은 것부터다.
    """

    cells: np.ndarray
    values: np.ndarray
    partners: np.ndarray


@dataclass(frozen=True)
class PartnerChanges:
    """같은 테마에 함께 있게 됐거나(`is_added`) 더는 아니게 된 짝."""

    companies: np.ndarray
    partners: np.ndarray
    is_added: np.ndarray


@dataclass(frozen=True)
class LineChanges:
    """달라진 선. 회사의 자리(`sources`)가 작은 것부터다.

    `before`와 `after`는 선의 값이고, 그때 선이 없었으면 0이다.
    """

    sources: np.ndarray
    targets: np.ndarray
    kinds: np.ndarray
    before: np.ndarray
    after: np.ndarray
    partners: PartnerChanges


def compare_lines(
    before: LineRecord, after: LineRecord, company_count: int
) -> LineChanges:
    """같은 회사들의 두 때를 견준다."""
    cells, places = np.unique(
        np.concatenate((before.cells, after.cells)), return_inverse=True
    )
    old_values, new_values = np.zeros(len(cells)), np.zeros(len(cells))
    old_values[places[: len(before.cells)]] = before.values
    new_values[places[len(before.cells) :]] = after.values
    is_changed = old_values != new_values
    pairs, kinds = np.divmod(cells[is_changed], MAX_KINDS)
    sources, targets = np.divmod(pairs, company_count)
    return LineChanges(
        sources=sources,
        targets=targets,
        kinds=kinds,
        before=old_values[is_changed],
        after=new_values[is_changed],
        partners=_compare_partners(
            before.partners, after.partners, company_count
        ),
    )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _compare_partners(
    before: np.ndarray, after: np.ndarray, company_count: int
) -> PartnerChanges:
    """한데 늘어놓으면 양쪽에 다 있는 짝은 나란히 놓인다."""
    # 뒤의 것에는 맨 끝 자리에 1을 적어 둔다. 두 묶음이 이미 작은 것부터라서
    # stable은 합치기만 한다.
    marked = np.concatenate((before << 1, after << 1 | 1))
    marked.sort(kind="stable")
    pairs = marked >> 1
    is_paired = np.zeros(len(pairs) + 1, bool)
    is_paired[1:-1] = pairs[1:] == pairs[:-1]
    alone = np.flatnonzero(~(is_paired[1:] | is_paired[:-1]))
    companies, partners = np.divmod(pairs[alone], company_count)
    return PartnerChanges(companies, partners, marked[alone] & 1 == 1)
