"""무작위 관계와 질문을 만들고, 파이썬이 계산한 답을 파일로 쓴다.

같은 규칙을 파이썬과 Rust로 따로 짰다. 두 답이 다르면 한쪽이 틀린 것이다.
파이썬의 규칙을 바꾸면 이 파일을 다시 돌린다. 저장소 맨 위 폴더에서:
python -m knowledge_graph.graph_server.tests.create_python_answers 파일
"""

import random
import sys
from datetime import datetime, time, timedelta
from pathlib import Path

from knowledge_graph.supply.contract_period import (
    KOREA_TIME,
    ContractPeriod,
    calculate_hidden_at,
)
from knowledge_graph.supply.relation import (
    Relation,
    RelationStatus,
    RelationType,
)
from knowledge_graph.supply.relation_view import find_visible_relations

DATA_START = datetime(2015, 1, 2, tzinfo=KOREA_TIME)
STOCKS = [f"{number:06d}" for number in range(1, 13)]
DAYS = 200


def create_relations(
    source: random.Random, count: int
) -> list[Relation]:
    relations: list[Relation] = []
    for number in range(count):
        old = source.choice(relations) if relations else None
        known_at = DATA_START + timedelta(days=source.randrange(DAYS))
        if source.random() < 0.3:
            known_at += timedelta(seconds=source.randrange(86400))
        if old is not None and source.random() < 0.5:
            seller, contract_id = old.from_id, old.contract_id
            buyer = source.choice([old.to_id, old.to_id, *STOCKS])
        else:
            seller, contract_id = source.choice(STOCKS), f"C{number}"
            buyer = source.choice(STOCKS)
        is_active = source.random() < 0.75
        relations.append(Relation(
            relation_id=f"R{number}",
            relation_type=RelationType.SUPPLY,
            from_id=seller,
            to_id=buyer,
            contract_id=contract_id,
            status=(
                RelationStatus.ACTIVE if is_active
                else RelationStatus.CANCELLED
            ),
            known_at=known_at,
            valid_until=(
                known_at + timedelta(days=source.randrange(-5, 120))
            ).date(),
            evidence=f"E{number}",
            source_url=f"U{number}",
        ))
    return relations


def create_lines(seed: int, line_count: int, question_count: int):
    source = random.Random(seed)
    relations = create_relations(source, line_count)
    yield "start", _to_seconds(DATA_START)
    yield from (("stock", stock) for stock in STOCKS)
    for line in relations:
        period = ContractPeriod(line.known_at, line.valid_until)
        yield (
            "relation", line.from_id, line.to_id, line.contract_id,
            line.status.value, _to_seconds(line.known_at),
            _to_seconds(calculate_hidden_at(period)),
            line.evidence, line.source_url,
        )
    # 하루가 바뀌는 순간과 줄이 보이기 시작하는 순간에 틀리기 쉽다.
    moments = [line.known_at for line in relations] + [
        datetime.combine(
            DATA_START.date() + timedelta(days=day), time(), KOREA_TIME
        )
        for day in range(-20, DAYS + 130)
    ]
    for _ in range(question_count):
        at = source.choice(moments) + timedelta(
            seconds=source.choice([-1, 0, 0, 1])
        )
        yield from _create_answers(source, relations, at)


def _create_answers(source, relations, at):
    seller, buyer = source.choice(STOCKS), source.choice(STOCKS)
    visible = find_visible_relations(relations, at)
    if source.random() < 0.5 and visible:
        chosen = source.choice(visible)
        seller, buyer = chosen.from_id, chosen.to_id
    is_known = at >= DATA_START
    suppliers = {line.from_id for line in visible if line.to_id == buyer}
    customers = {line.to_id for line in visible if line.from_id == seller}
    evidence = [
        line.evidence
        for line in sorted(visible, key=lambda line: line.contract_id)
        if (line.from_id, line.to_id) == (seller, buyer)
    ]
    moment = _to_seconds(at)
    yield "suppliers", buyer, moment, _join(suppliers, is_known)
    yield "customers", seller, moment, _join(customers, is_known)
    yield "evidence", seller, buyer, moment, ",".join(evidence)


def _join(stocks: set[str], is_known: bool) -> str:
    return ",".join(sorted(stocks)) if is_known else "null"


def _to_seconds(moment: datetime) -> int:
    return int(moment.timestamp())


if __name__ == "__main__":
    counts = [int(value) for value in sys.argv[2:]] or [1, 120, 400]
    text = "".join(
        "\t".join(map(str, line)) + "\n" for line in create_lines(*counts)
    )
    Path(sys.argv[1]).write_text(text, encoding="utf-8", newline="\n")
