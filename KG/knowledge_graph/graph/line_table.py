"""회사마다 이어진 선을 강한 것부터 늘어놓은 표 (검증 11, 12, 13, 20, 24).

선의 값 = 관계 종류의 값 × 굵기. 굵기는 소식이 가는 방향의 것이다. 테마를
지나는 길은 회사에서 회사로 가는 한 칸의 선으로 바꿔 놓는다.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, fields

import numpy as np

from knowledge_graph.graph.graph import NOTHING, Graph
from knowledge_graph.graph.line_changes import (
    MAX_KINDS,
    LineChanges,
    LineRecord,
    compare_lines,
)
from knowledge_graph.graph.live_rows import LiveRows
from knowledge_graph.kinds import (
    KIND_FAILED,
    SAME_CUSTOMER,
    SUPPLY,
    THEME,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Lines:
    """여러 회사에서 나가는 선. 회사마다 값이 큰 것부터다.

    `owners`는 어느 회사의 선인지(부를 때 준 순서)다. `themes`는 테마를
    지나는 선이면 그 테마의 자리, 아니면 -1이다.
    """

    owners: np.ndarray
    targets: np.ndarray
    values: np.ndarray
    strengths: np.ndarray
    kinds: np.ndarray
    themes: np.ndarray


class LineTable:
    """한 시각의 선. 필요한 회사만 그때 만들고 기억해 둔다."""

    live_rows_type: type[LiveRows] = LiveRows

    def __init__(self, graph: Graph, at: int) -> None:
        self._graph = graph
        self.at = at
        self._live_rows = self.live_rows_type(graph.relations, at)
        self._read_rules()
        shape = (len(graph.companies), self.width)
        self.targets = np.full(shape, NOTHING, np.int32)
        self.values = np.zeros(shape)
        self.strengths = np.zeros(shape)
        self.kinds = np.full(shape, NOTHING, np.int8)
        self.themes = np.full(shape, NOTHING, np.int32)
        self.is_first = np.zeros(shape, bool)
        self._partners = [_NO_PARTNERS] * shape[0]
        self._is_ready = np.zeros(shape[0], bool)

    @property
    def byte_count(self) -> int:
        columns = (self.targets, self.values, self.strengths, self.kinds)
        others = (self.themes, self.is_first, self._is_ready)
        others = (*others, *self._partners)
        lines = sum(column.nbytes for column in (*columns, *others))
        return lines + self._live_rows.byte_count

    @property
    def theme_kind(self) -> int:
        return self._theme_kind

    def is_same(self, other: "LineTable") -> bool:
        """두 표 모두 모든 회사의 선을 만들어 두었을 때만 부른다."""
        return all(
            np.array_equal(getattr(self, name), getattr(other, name))
            for name in _LINE_COLUMNS
        )

    def add_rows(self, rows: Sequence[int]) -> None:
        """그래프에 방금 더한 관계의 줄. 선은 `renew`를 불러야 바뀐다."""
        self._live_rows.add(rows, self.at)

    def prepare(self, companies: np.ndarray) -> None:
        """아직 만들지 않은 회사의 선만 만든다. 회사는 한 번씩만 준다."""
        waiting = companies[~self._is_ready[companies]]
        for first in range(0, len(waiting), _BATCH_SIZE):
            self._save_lines(waiting[first : first + _BATCH_SIZE])

    def renew(
        self, companies: np.ndarray, members: np.ndarray
    ) -> LineChanges:
        """관계가 바뀐 회사의 선을 다시 만들고, 달라진 것을 돌려준다.

        `members`는 그 회사들과 같은 테마에 있는 다른 회사다. 큰 테마는 수십
        곳이라서 선이 달라질 수 있는 회사만 다시 만든다. 회사는 한 번씩만
        준다. 아직 선을 만든 적이 없는 회사는 필요할 때 만들게 둔다.
        """
        members = members[self._is_ready[members]]
        has_line = self._has_theme_line(members, companies)
        companies = companies[self._is_ready[companies]]
        renewed = np.concatenate((companies, members[has_line]))
        everyone = np.sort(np.concatenate((companies, members)))
        before = self._record_lines(renewed, everyone)
        self._is_ready[renewed] = False
        self.prepare(renewed)
        self._renew_partners(members[~has_line])
        after = self._record_lines(renewed, everyone)
        return compare_lines(before, after, len(self.targets))

    def find_partners(self, company: int) -> np.ndarray:
        """같은 테마에 있는 회사 전부. 점수를 모르는 회사도 들어 있다."""
        self.prepare(np.array([company]))
        return self._partners[company]

    def find_many_partners(
        self, companies: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        """첫 배열은 몇 번째 회사의 것인지다. 선을 만들어 둔 회사만 준다."""
        found = [self._partners[company] for company in companies.tolist()]
        counts = [len(partners) for partners in found]
        owners = np.repeat(np.arange(len(found)), counts)
        return owners, np.concatenate([_NO_PARTNERS, *found])

    def is_partner(
        self, companies: np.ndarray, others: np.ndarray
    ) -> np.ndarray:
        """짝마다, 지금 같은 테마에 있는지.

        `companies`는 테마의 선을 만들어 둔 회사여야 한다.
        """
        if not len(companies):
            return np.zeros(0, bool)
        known = self._list_partners(np.unique(companies))
        pairs = companies * len(self.targets) + others
        places = np.searchsorted(known, pairs)
        return known[np.minimum(places, len(known) - 1)] == pairs

    def find_keys(self, cells: np.ndarray) -> np.ndarray:
        """선마다 상대와 종류를 묶은 숫자. 차례가 밀려도 바뀌지 않는다.

        `cells`는 표를 한 줄로 펼쳤을 때 몇 번째 칸인지다.
        """
        keys = self.targets.ravel()[cells] * MAX_KINDS
        return keys + self.kinds.ravel()[cells]

    def find_orders(
        self, companies: np.ndarray, keys: np.ndarray
    ) -> np.ndarray:
        """그 회사의 몇 번째 선이 `find_keys`의 그 선인지. 꼭 있어야 한다."""
        own_keys = self.targets[companies] * MAX_KINDS + self.kinds[companies]
        return np.argmax(own_keys == keys[:, None], axis=1)

    def find_theme_values(self, theme: int) -> tuple[np.ndarray, np.ndarray]:
        """테마에 속한 회사와, 테마에서 그 회사로 가는 선의 값.

        강한 것부터다. 점수를 모르거나 0 이하면 값이 0이다.
        """
        relations = self._graph.relations
        rows = self.find_theme_rows(np.array([theme]))
        members = relations["from_company"][rows].astype(np.int64)
        scores = np.nan_to_num(relations["strength"][rows])
        values = np.maximum(scores, 0) * self._kind_values[self._theme_kind]
        order = np.lexsort((members, -values))
        return members[order], values[order]

    def find_theme_rows(self, themes: np.ndarray) -> np.ndarray:
        """그 테마들에 지금 속한 회사의 줄."""
        return self._live_rows.find_by_theme(themes, self.at)[1]

    def _read_rules(self) -> None:
        graph = self._graph
        parameters = graph.parameters.find(self.at)
        names = graph.relation_kinds.names
        self.width = parameters.expand_width
        self._unknown_strength = parameters.supply_unknown_strength
        self._supply_kind = _find_kind(names, SUPPLY)
        self._theme_kind = _find_kind(names, THEME)
        self._kind_values = np.array(
            [
                self._find_kind_value(place, parameters.relation_kind_value)
                for place in range(len(names))
            ]
        )

    def _find_kind_value(
        self, place: int, values: Mapping[str, float]
    ) -> float:
        """탈락한 종류와 같은 고객사는 점수에 넣지 않는다."""
        row = self._graph.relation_kinds.find_row(place, self.at)
        if row.status == KIND_FAILED or row.name == SAME_CUSTOMER:
            return 0.0
        return float(values.get(row.name, 1.0))

    def _has_theme_line(
        self, members: np.ndarray, companies: np.ndarray
    ) -> np.ndarray:
        """`members`마다, `companies`로 가는 테마의 선이 있었거나 생기는지.

        둘 가운데 하나라도 테마의 점수를 모르면 선이 없다.
        """
        if not len(members):
            return np.zeros(0, bool)
        # 없음(-1)은 맨 뒤 칸을 보게 되므로 한 칸을 더 둔다
        is_end = np.zeros(len(self.targets) + 1, bool)
        is_end[companies] = True
        is_theme = self.kinds[members] == self._theme_kind
        had_line = (is_end[self.targets[members]] & is_theme).any(axis=1)
        own_rows = self._live_rows.find_by_company(companies, self.at)
        found = self._find_theme_members(companies, *own_rows)
        is_reached = np.zeros(len(self.targets), bool)
        is_reached[found.companies[found.strengths > 0]] = True
        return had_line | is_reached[members]

    def _record_lines(
        self, companies: np.ndarray, everyone: np.ndarray
    ) -> LineRecord:
        """`companies`의 선과, `everyone`의 같은 테마에 있는 회사."""
        cells, values = self._list_cells(companies)
        return LineRecord(cells, values, self._list_partners(everyone))

    def _list_partners(self, companies: np.ndarray) -> np.ndarray:
        """(회사, 같은 테마에 있는 회사)를 한 숫자로 묶은 것."""
        owners, partners = self.find_many_partners(companies)
        return companies[owners] * len(self.targets) + partners

    def _renew_partners(self, companies: np.ndarray) -> None:
        """선은 그대로이고 같은 테마의 회사만 달라졌을 때."""
        if not len(companies):
            return
        own_rows = self._live_rows.find_by_company(companies, self.at)
        members = self._find_theme_members(companies, *own_rows)
        self._save_partners(companies, members)

    def _list_cells(
        self, companies: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        """(회사, 상대, 종류)를 한 숫자로 묶은 것과 그 선의 값."""
        owners, orders = np.nonzero(self.targets[companies] >= 0)
        places = companies[owners]
        pairs = places * len(self.targets) + self.targets[places, orders]
        cells = pairs * MAX_KINDS + self.kinds[places, orders]
        return cells, self.values[places, orders]

    def _save_lines(self, companies: np.ndarray) -> None:
        """강한 것부터 `expand_width`개만 둔다."""
        own_rows = self._live_rows.find_by_company(companies, self.at)
        members = self._find_theme_members(companies, *own_rows)
        direct = self._find_direct_lines(companies, *own_rows)
        lines = _join_lines(
            direct, self._find_theme_lines(members, len(companies))
        )
        chosen, orders = self._choose_strongest(lines, len(companies))
        self._write_lines(companies, _take_lines(lines, chosen), orders)
        self._save_partners(companies, members)
        self._is_ready[companies] = True

    def _choose_strongest(
        self, lines: Lines, owner_count: int
    ) -> tuple[np.ndarray, np.ndarray]:
        """회사마다 값이 큰 선부터 `expand_width`개와, 몇 번째인지.

        값이 같으면 상대의 자리, 종류 순서라서 늘 같다. 회사마다 한 줄에 놓고
        따로 늘어놓는다. 모두를 한꺼번에 늘어놓으면 두 배 넘게 걸린다.
        """
        cells = lines.owners * len(self.targets) + lines.targets
        # 두 묶음이 저마다 작은 것부터라서 stable은 합치기만 한다
        rows = np.argsort(cells * MAX_KINDS + lines.kinds, kind="stable")
        owners = lines.owners[rows]
        places = _count_within(owners, owner_count)
        table = np.full((owner_count, places.max(initial=0) + 1), NOTHING)
        table[owners, places] = rows
        # 값은 늘 0보다 크다. 거꾸로 적으면 빈칸(0)이 맨 뒤로 간다.
        behind = np.zeros(table.shape)
        behind[owners, places] = -lines.values[rows]
        ranked = np.argsort(behind, axis=1, kind="stable")[:, : self.width]
        chosen = np.take_along_axis(table, ranked, axis=1)
        owners, orders = np.nonzero(chosen != NOTHING)
        return chosen[owners, orders], orders

    def _write_lines(
        self, companies: np.ndarray, lines: Lines, orders: np.ndarray
    ) -> None:
        places = companies[lines.owners]
        for name, empty in _LINE_COLUMNS.items():
            column = getattr(self, name)
            # 앞에 있던 더 많은 선이 뒤에 남지 않게 한다
            column[companies] = empty
            column[places, orders] = getattr(lines, name)
        pairs = lines.owners * len(self.targets) + lines.targets
        first = np.unique(pairs, return_index=True)[1]
        self.is_first[companies] = False
        self.is_first[places[first], orders[first]] = True

    def _save_partners(
        self, companies: np.ndarray, members: "_ThemeMembers"
    ) -> None:
        count = len(self.targets)
        is_partner = np.zeros(len(companies) * count, bool)
        is_partner[members.owners * count + members.companies] = True
        pairs = np.flatnonzero(is_partner)
        bounds = np.searchsorted(pairs, np.arange(1, len(companies)) * count)
        parts = np.split((pairs % count).astype(np.int32), bounds)
        for company, partners in zip(companies.tolist(), parts, strict=True):
            # 나눈 조각이 큰 배열을 붙들고 있지 않게 베낀다
            self._partners[company] = partners.copy()

    def _find_theme_members(
        self, companies: np.ndarray, owners: np.ndarray, rows: np.ndarray
    ) -> "_ThemeMembers":
        """회사마다 속한 테마들의 다른 회사와, 두 점수의 곱."""
        relations = self._graph.relations
        is_theme = relations["to_theme"][rows] >= 0
        owners, rows = owners[is_theme], rows[is_theme]
        themes, places = np.unique(
            relations["to_theme"][rows], return_inverse=True
        )
        groups, all_members = self._live_rows.find_by_theme(themes, self.at)
        counts = np.bincount(groups, minlength=len(themes))
        firsts = np.cumsum(counts) - counts
        # 회사가 속한 테마 하나마다, 그 테마에 속한 줄 전부를 짝지운다
        lines = np.repeat(np.arange(len(rows)), counts[places])
        orders = _count_within(lines, len(rows))
        members = all_members[firsts[places[lines]] + orders]
        others = relations["from_company"][members]
        is_other = others != companies[owners[lines]]
        lines, members = lines[is_other], members[is_other]
        own_scores = np.nan_to_num(relations["strength"][rows])
        scores = np.maximum(relations["strength"][members], 0)
        return _ThemeMembers(
            owners=owners[lines],
            companies=others[is_other].astype(np.int64),
            strengths=scores * np.maximum(own_scores, 0)[lines],
            themes=themes[places[lines]],
        )

    def _find_direct_lines(
        self, companies: np.ndarray, owners: np.ndarray, rows: np.ndarray
    ) -> Lines:
        """회사와 회사를 바로 잇는 선. 같은 종류는 짝마다 하나로 합친다."""
        relations = self._graph.relations
        is_direct = relations["to_theme"][rows] < 0
        owners, rows = owners[is_direct], rows[is_direct]
        sellers = relations["from_company"][rows]
        is_sent = sellers == companies[owners]
        others = np.where(is_sent, relations["to_company"][rows], sellers)
        strengths = np.where(
            is_sent,
            relations["strength"][rows],
            relations["strength_back"][rows],
        )
        count = len(self.targets)
        pairs = (owners * count + others) * MAX_KINDS
        pairs += relations["kind"][rows]
        unique_pairs, groups = np.unique(pairs, return_inverse=True)
        cells, kinds = np.divmod(unique_pairs, MAX_KINDS)
        return self._create_lines(
            owners=cells // count,
            targets=cells % count,
            strengths=self._combine_strengths(strengths, groups, kinds),
            kinds=kinds,
            themes=np.full(len(unique_pairs), NOTHING),
        )

    def _combine_strengths(
        self, strengths: np.ndarray, groups: np.ndarray, kinds: np.ndarray
    ) -> np.ndarray:
        """공급은 계약을 더하고, 나머지는 가장 큰 것을 쓴다."""
        count = len(kinds)
        is_known = ~np.isnan(strengths)
        known = np.where(is_known, strengths, 0.0)
        sums = np.bincount(groups, known, count)
        known_count = np.bincount(groups, is_known, count)
        largest = np.zeros(count)
        np.maximum.at(largest, groups, known)
        supply = np.where(
            known_count > 0, np.minimum(1.0, sums), self._unknown_strength
        )
        return np.where(kinds == self._supply_kind, supply, largest)

    def _find_theme_lines(
        self, members: "_ThemeMembers", owner_count: int
    ) -> Lines:
        """두 회사가 테마를 여럿 함께 가지면 가장 높은 하나만 쓴다.

        짝마다 칸을 하나씩 두고 가장 큰 값을 적는다. 큰 테마는 짝이 만 개가
        넘어서, 늘어놓고 묶으면 그것이 시간의 대부분이다.
        """
        count = len(self.targets)
        pairs = members.owners * count + members.companies
        strengths = np.nan_to_num(members.strengths)
        largest = np.zeros(owner_count * count)
        np.maximum.at(largest, pairs, strengths)
        # 굵기가 같으면 자리가 앞선 테마다. 자료형이 다르면 열 배 느리다.
        is_largest = strengths == largest[pairs]
        last = np.iinfo(members.themes.dtype).max
        themes = np.full(len(largest), last, members.themes.dtype)
        np.minimum.at(themes, pairs[is_largest], members.themes[is_largest])
        found = np.flatnonzero(largest > 0)
        return self._create_lines(
            owners=found // count,
            targets=found % count,
            strengths=largest[found],
            kinds=np.full(len(found), self._theme_kind),
            themes=themes[found],
        )

    def _create_lines(
        self,
        owners: np.ndarray,
        targets: np.ndarray,
        strengths: np.ndarray,
        kinds: np.ndarray,
        themes: np.ndarray,
    ) -> Lines:
        """점수를 모르거나(NaN) 0 이하인 선은 화면에만 보인다."""
        values = self._kind_values[kinds] * strengths
        lines = Lines(owners, targets, values, strengths, kinds, themes)
        return _take_lines(lines, values > 0)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_LINE_NAMES = tuple(field.name for field in fields(Lines))
# 선이 없는 칸에 적는 값
_LINE_COLUMNS = {
    "targets": NOTHING,
    "values": 0,
    "strengths": 0,
    "kinds": NOTHING,
    "themes": NOTHING,
}
_NO_PARTNERS = np.empty(0, np.int32)
# 한꺼번에 만들 회사 수. 크면 빠르지만 잠깐 쓰는 메모리가 늘어난다.
_BATCH_SIZE = 256


@dataclass(frozen=True)
class _ThemeMembers:
    """한 줄이 "이 회사와 이 테마로 이어진 다른 회사"다.

    두 회사가 테마를 여럿 함께 가지면 같은 짝이 여러 번 나온다.
    """

    owners: np.ndarray
    companies: np.ndarray
    strengths: np.ndarray
    themes: np.ndarray


def _find_kind(names: Sequence[str], name: str) -> int:
    return names.index(name) if name in names else NOTHING


def _join_lines(first: Lines, second: Lines) -> Lines:
    return Lines(
        *(
            np.concatenate((getattr(first, name), getattr(second, name)))
            for name in _LINE_NAMES
        )
    )


def _take_lines(lines: Lines, chosen: np.ndarray) -> Lines:
    return Lines(*(getattr(lines, name)[chosen] for name in _LINE_NAMES))


def _count_within(owners: np.ndarray, count: int) -> np.ndarray:
    """묶음마다 0부터 다시 센 순서. `owners`는 작은 것부터여야 한다."""
    counts = np.bincount(owners, minlength=count)
    firsts = np.cumsum(counts) - counts
    return np.arange(len(owners)) - firsts[owners]
