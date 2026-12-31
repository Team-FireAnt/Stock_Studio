"""새로 들어온 것 하나를, 서버가 DB에서 받는 모양 그대로 만든다 (검증 20).

뉴스 하나나 공시 하나는 관계, 사건, 근거, 이은 회사, 점수의 줄을 한꺼번에
남긴다. 관계 한 줄만 넣어 재면 진짜보다 빨라 보인다.
"""

from collections.abc import Callable, Mapping
from typing import Any

import numpy as np
from made_companies import FIRST_COMPANY, FIRST_THEME, CompanyPool
from made_events import create_scores
from made_market import (
    FIRST_EVENT_KIND,
    FIRST_RELATION_KIND,
    TABLE_COLUMNS,
)

from knowledge_graph.graph.graph import NOTHING, Graph
from knowledge_graph.kinds import (
    CO_MENTION,
    CO_MOVEMENT,
    OWNERSHIP,
    RELATION_KINDS,
    SUPPLY,
    THEME,
)
from knowledge_graph.moments import DAY, FOREVER
from knowledge_graph.storage.graph_rows import GraphRows, TableRows


class ChangeMaker:
    """`at`에 안 것을 하나씩 만든다. 부를 때마다 다른 회사를 고른다.

    `kinds`는 짓는 프로그램이 한 묶음으로 따로 넣는 일들이다. `center`를 주면
    그 회사의 것을 만든다. 만든 것은 곧바로 넣어야 한다. 번호를 그래프의
    마지막 번호 다음부터 붙이기 때문이다.
    """

    def __init__(
        self, random: np.random.Generator, graph: Graph, pool: CompanyPool
    ) -> None:
        self._random = random
        self._graph = graph
        self._pool = pool
        self.kinds: Mapping[str, Callable[[int, int | None], GraphRows]] = {
            "뉴스": self.create_news,
            "뉴스와 함께 언급": self.create_mention,
            "새 계약": self.create_contract,
            "계약 정정": self.create_correction,
            "계약 해지": self.create_termination,
            "지분": self.create_holding,
            "테마에 들어옴": self.create_member,
            "테마에서 빠짐": self.create_leaving,
        }

    def create_news(self, at: int, center: int | None = None) -> GraphRows:
        """관계는 그대로이고 사건만 하나 생긴다."""
        return self._build(self._create_event(at, self._pick(center)))

    def create_mention(self, at: int, center: int | None = None) -> GraphRows:
        company, other = self._pick_pair(center)
        relation = self._create_relation(at, CO_MENTION, company, other)
        event = self._create_event(at, company)
        return self._build({**event, "relations": [relation]})

    def create_contract(self, at: int, center: int | None = None) -> GraphRows:
        """`center`는 사는 회사다. 큰 회사에는 파는 회사가 많다."""
        buyer, seller = self._pick_pair(center)
        relation = self._create_relation(at, SUPPLY, seller, buyer)
        relation["ends_at"] = at + 365 * DAY
        relation["strength"] = 0.01
        event = self._create_event(at, seller)
        return self._build({**event, "relations": [relation]})

    def create_correction(
        self, at: int, center: int | None = None
    ) -> GraphRows:
        """살아 있는 계약의 금액이 조금 바뀐다."""
        row = self._pick_live_row(SUPPLY, at, center)
        values = {"strength_back": self._random.uniform(0.2, 1.0)}
        return self._change_relation(at, row, values)

    def create_termination(
        self, at: int, center: int | None = None
    ) -> GraphRows:
        row = self._pick_live_row(SUPPLY, at, center)
        return self._change_relation(at, row, {"is_active": False})

    def create_holding(self, at: int, center: int | None = None) -> GraphRows:
        company, other = self._pick_pair(center)
        relation = self._create_relation(at, OWNERSHIP, company, other)
        return self._build({"relations": [relation]})

    def create_member(self, at: int, center: int | None = None) -> GraphRows:
        """점수는 다음 달에 셈하므로 아직 모른다."""
        relation = self._create_relation(at, THEME, self._pick(center), None)
        relation["strength"] = relation["strength_back"] = float("nan")
        return self._build({"relations": [relation]})

    def create_leaving(self, at: int, center: int | None = None) -> GraphRows:
        row = self._pick_live_row(THEME, at, center)
        relation = {**self._copy_relation(at, row), "is_active": False}
        return self._build({"relations": [relation]})

    def create_undoing(self, at: int) -> GraphRows:
        """방금 맺은 관계는 끝내고, 방금 끝낸 관계는 되살린다.

        같은 회사에 여러 번 넣어 재는 동안 선이 늘거나 줄지 않게 한다.
        """
        row = len(self._graph.relations) - 1
        is_active = not self._graph.relations["is_active"][row]
        relation = {**self._copy_relation(at, row), "is_active": is_active}
        return self._build({"relations": [relation]})

    def create_month(self, at: int) -> GraphRows:
        """주가로 셈하는 관계를 달마다 다시 셈한 것. 한 묶음으로 들어온다."""
        relations = self._graph.relations
        kinds = [item.name for item in RELATION_KINDS]
        places = [kinds.index(name) for name in (THEME, CO_MOVEMENT)]
        rows = np.flatnonzero(np.isin(relations["kind"], places))
        records = []
        for row in relations.keep_valid(rows, at).tolist():
            record = self._copy_relation(at, row)
            score = record["strength"] + self._random.normal(0, 0.05)
            # 모르는 점수(NaN)는 모르는 채로 남는다
            score = float(np.minimum(score, 0.95))
            values = {"strength": score, "strength_back": score}
            records.append({**record, **values})
        return self._build({"relations": records})

    def _pick(self, center: int | None) -> int:
        if center is not None:
            return center
        return int(self._random.integers(0, len(self._pool)))

    def _pick_pair(self, center: int | None) -> tuple[int, int]:
        first = self._pick(center)
        step = int(self._random.integers(1, len(self._pool)))
        return first, (first + step) % len(self._pool)

    def _pick_live_row(self, kind: str, at: int, center: int | None) -> int:
        """`center`가 있으면 그 회사의 줄 가운데서 고른다."""
        relations = self._graph.relations
        place = [item.name for item in RELATION_KINDS].index(kind)
        rows = (
            np.flatnonzero(relations["kind"] == place)
            if center is None
            else relations.find_all_rows("company", center)
        )
        rows = relations.keep_valid(rows, at)
        rows = rows[relations["kind"][rows] == place]
        return int(self._random.choice(rows))

    def _change_relation(
        self, at: int, row: int, values: Mapping[str, Any]
    ) -> GraphRows:
        """공시로 바뀐 관계. 앞 사건의 새 줄도 함께 온다."""
        relation = {**self._copy_relation(at, row), **values}
        seller = int(self._graph.relations["from_company"][row])
        event = self._create_event(at, seller)
        # 이은 회사는 그대로라서 점수를 다시 계산하지 않는다
        del event["event_scores"]
        return self._build({**event, "relations": [relation]})

    def _copy_relation(self, at: int, row: int) -> dict[str, Any]:
        """같은 관계의 새 줄."""
        relations = self._graph.relations
        theme = int(relations["to_theme"][row])
        buyer = int(relations["to_company"][row])
        return {
            "relation": int(relations["relation"][row]),
            "known_at": at,
            "kind": FIRST_RELATION_KIND + int(relations["kind"][row]),
            "from_company": FIRST_COMPANY
            + int(relations["from_company"][row]),
            "to_company": -1 if buyer < 0 else FIRST_COMPANY + buyer,
            "to_theme": -1 if theme < 0 else FIRST_THEME + theme,
            "starts_at": at,
            "ends_at": int(relations["ends_at"][row]),
            "is_active": True,
            "strength": float(relations["strength"][row]),
            "strength_back": float(relations["strength_back"][row]),
        }

    def _create_relation(
        self, at: int, kind: str, start: int, end: int | None
    ) -> dict[str, Any]:
        """`end`가 없으면 아무 테마에나 잇는다."""
        strength = float(self._random.uniform(0.2, 0.9))
        names = [item.name for item in RELATION_KINDS]
        theme = int(self._random.integers(len(self._graph.themes)))
        return {
            "relation": None,
            "known_at": at,
            "kind": FIRST_RELATION_KIND + names.index(kind),
            "from_company": FIRST_COMPANY + start,
            "to_company": NOTHING if end is None else FIRST_COMPANY + end,
            "to_theme": FIRST_THEME + theme if end is None else NOTHING,
            "starts_at": at,
            "ends_at": FOREVER,
            "is_active": True,
            "strength": strength,
            "strength_back": strength,
        }

    def _create_event(
        self, at: int, company: int
    ) -> dict[str, list[dict[str, Any]]]:
        """본문까지 확인한 기사 하나로 생긴 사건."""
        number = self._graph.last_change + 1
        source = {
            "event": number,
            "known_at": at,
            "source": number,
            "is_article": True,
            "published_at": at,
            "site": 0,
            "is_active": True,
        }
        return {
            "events": [
                {
                    "event": number,
                    "known_at": at,
                    "kind": FIRST_EVENT_KIND,
                    "stage": 2,
                    "is_checked": True,
                    "checked_by": 0,
                    "is_active": True,
                    "merged_into": -1,
                    "is_live": True,
                    "is_unsure": False,
                }
            ],
            "event_sources": [{**source, "origin": number}],
            "event_links": [
                {
                    **source,
                    "company": FIRST_COMPANY + company,
                    "theme": -1,
                    "role": 0,
                }
            ],
            "event_scores": self._create_scores(at, number, company),
        }

    def _create_scores(
        self, at: int, event: int, company: int
    ) -> list[dict[str, Any]]:
        batch = {"event": np.array([event]), "company": np.array([company])}
        scores = create_scores(self._random, batch, len(self._pool))
        names = ("score", "rank", "rank_without_subject", "hops")
        values = zip(*(scores[name].tolist() for name in names), strict=True)
        companies = (scores["company"] + FIRST_COMPANY).tolist()
        return [
            {
                "event": event,
                "known_at": at,
                "company": number,
                **dict(zip(names, items, strict=True)),
            }
            for number, items in zip(companies, values, strict=True)
        ]

    def _build(
        self, records: Mapping[str, list[dict[str, Any]]]
    ) -> GraphRows:
        """번호를 붙인다. 점수는 한 묶음이 번호 하나를 같이 쓴다.

        사건의 번호는 첫 줄의 번호라서 `records`의 맨 앞에 사건이 온다.
        """
        seq, tables = self._graph.last_change, {}
        for name, items in records.items():
            rows = []
            for i, record in enumerate(items):
                seq += 1 if name != "event_scores" or i == 0 else 0
                values = {**record, "seq": seq}
                if values.get("relation", NOTHING) is None:
                    values["relation"] = seq
                rows.append(tuple(values[c] for c in TABLE_COLUMNS[name]))
            tables[name] = TableRows(TABLE_COLUMNS[name], rows)
        return GraphRows(seq, tables)
