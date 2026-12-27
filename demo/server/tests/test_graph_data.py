"""직접 찾아 적은 관계와 테마(data/relations.json, themes.json)가 약속을 지키는지. 줄을 더하거나 고치면 꼭 돌린다."""
import json
import re
from collections import Counter
from datetime import date

import pytest

from app.graph.relations import DATA, RelationBook
from app.market import universe

STOCKS = universe.load_bundled()
BOOK = RelationBook.load(STOCKS)
MEMBERS = [(t.name, m) for t in BOOK.themes for m in t.members]
ROWS = [*BOOK.supplies, *(m for _, m in MEMBERS)]
FIRST_DAY = date(2026, 11, 25)  # 이보다 앞선 날의 시세는 다루지 않는다


def written(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def test_every_written_stock_is_a_real_listed_stock():
    """종목 마스터에 없는 코드는 읽을 때 조용히 빠지므로, 적은 수와 읽은 수를 견준다."""
    assert len(written("relations.json")["supplies"]) == len(BOOK.supplies)
    assert sum(len(t["members"]) for t in written("themes.json")["themes"]) == len(MEMBERS)


def test_every_row_can_be_traced_to_a_source():
    for r in ROWS:
        assert r.link.startswith("https://"), r
        assert 0 < len(r.source.split()) < 15, r  # 제목만 짧게. 기사 글을 옮겨 적지 않는다
        assert r.since <= r.checked, r


def test_the_first_relations_were_public_before_the_first_day():
    """since 보다 앞선 날의 백테스트에서는 관계가 빠진다. 처음에 넣은 관계는 시세가 있는 날 모두에서 쓸 수 있어야 한다."""
    assert [r for r in ROWS if r.since >= FIRST_DAY and r.checked <= date(2026, 12, 24)] == []


def test_no_contract_amounts():
    texts = [r.source for r in ROWS] + [s.item for s in BOOK.supplies] + [m.why for _, m in MEMBERS] + [t.note for t in BOOK.themes]
    assert [t for t in texts if re.search(r"\d\s*(억|조|만\s*원|원|달러)", t)] == []


def test_nothing_is_written_twice():
    pairs = Counter((s.supplier, s.customer) for s in BOOK.supplies)
    members = Counter((name, m.symbol) for name, m in MEMBERS)
    names = Counter("".join(n.split()).casefold() for t in BOOK.themes for n in (t.name, *t.aliases))  # 겹치면 다른 테마가 불려 나온다
    for counts in (pairs, members, names):
        assert [k for k, n in counts.items() if n > 1] == []
    assert all(s.supplier != s.customer for s in BOOK.supplies)


def test_sk_hynix_has_enough_suppliers():
    known = {m.symbol for m in BOOK.suppliers("000660")}
    assert "042700" in known
    assert len({s.supplier for s in BOOK.supplies_to("000660") if s.verified}) >= 8


@pytest.mark.parametrize("name", [
    "HBM", "반도체 장비", "반도체 소재", "PCB", "2차전지", "조선", "방산", "자동차", "바이오", "금융"])
def test_theme_is_found(name):
    assert len(BOOK.theme_def(name).members) >= 5


def test_strategies_only_use_relations_someone_checked():
    unchecked = {(s.supplier, s.customer) for s in BOOK.supplies if not s.verified}
    assert not unchecked & {(m.symbol, s.customer) for s in BOOK.supplies for m in BOOK.suppliers(s.customer)}
