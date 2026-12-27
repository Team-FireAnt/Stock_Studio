"""한 종목을 둘러싼 그림: 그때까지 알려진 것만 나오는지, 무엇을 골라 그리는지."""
import json
from datetime import date, datetime, timezone

import pytest

from app.graph.relations import RelationBook, Supply, ThemeDef, ThemeMember
from app.graph.service import GraphService
from app.market import rules, universe
from app.market.store import Store

STOCKS = universe.load_bundled()
CENTER, SUPPLIER, CUSTOMER, PEER, STRANGER = "000660", "042700", "005930", "007660", "005380"
FRIDAY, TODAY = date(2026, 12, 18), date(2026, 12, 22)
LONG_AGO, SECRET = date(2024, 1, 2), "기사 본문은 어디에도 나오면 안 된다"


def clock(day: date, hour: int, minute: int = 0) -> int:
    return rules.day_start(day) + (hour * 60 + minute) * 60


NOW = clock(TODAY, 14)


class Market:
    """시세 서비스 대신 쓴다. 지금은 now, 지난 때는 past 에 적은 등락률이다."""

    day = TODAY

    def __init__(self, now=None, past=None):
        self.now, self.past = now or {}, past or {}

    def day_at(self, at):
        return next((d for d in (TODAY, date(2026, 12, 21), FRIDAY) if clock(d, 9) <= at), None)

    def changes(self, symbols, at=None):
        return {s: c for s, c in (self.now if at is None else self.past).items() if s in symbols}

    def index_pct(self, at=None):
        return {"KOSPI": 1.5, "KOSDAQ": -0.5} if at is None else {"KOSPI": 0.2, "KOSDAQ": None}

    def status(self):
        return {"mode": "collector"}


def supply(supplier, customer, since=LONG_AGO, verified=True):
    return Supply(supplier, customer, "장비", "어느 공시", "https://example.com/s", since, date(2026, 12, 24), verified)


def theme(name, *members, since=LONG_AGO):
    return ThemeDef(name, "", (), tuple(ThemeMember(m, "까닭", "어느 보고서", "https://example.com/t", since, date(2026, 12, 24), True)
                                        for m in members))


def filing(no, symbol, title, *, day=TODAY, received, live=1):
    return [day, no, 1, "00000000", "회사", symbol, "Y", title, "제출인", "", live, datetime.fromtimestamp(received, timezone.utc)]


def article(no, title, *, published, received):
    at, seen = (datetime.fromtimestamp(t, timezone.utc) for t in (published, received))
    return [at, f"https://n.example.com/{no}", f"https://press.example.com/{no}", title, SECRET, "검색어", "naver", seen]


FILINGS = [
    filing("1", CENTER, "아침 공시", received=clock(TODAY, 9, 25)),
    filing("2", SUPPLIER, "납품 회사 공시", received=clock(TODAY, 9, 40)),
    filing("3", STRANGER, "관계없는 회사 공시", received=clock(TODAY, 9, 30)),
    filing("4", CENTER, "나중에 채워 넣은 공시", received=clock(TODAY, 13), live=0),
    filing("5", CENTER, "금요일 공시", day=FRIDAY, received=clock(FRIDAY, 11)),
]
ARTICLES = [
    article("a", "SK하이닉스 첫 기사", published=clock(TODAY, 9, 30), received=clock(TODAY, 9, 31)),
    article("b", "SK하이닉스 첫 기사", published=clock(TODAY, 9, 35), received=clock(TODAY, 9, 36)),  # 다른 곳에서 낸 같은 제목
    article("c", "SK하이닉스 늦게 받은 기사", published=clock(TODAY, 9, 50), received=clock(TODAY, 11)),
    article("d", "제목에는 이름이 없는 기사", published=clock(TODAY, 9, 32), received=clock(TODAY, 9, 33)),
]


@pytest.fixture(scope="module")
def store(scratch_db):
    writer, db = scratch_db
    writer.insert("dart_disclosures", FILINGS, database=writer.database, column_names=[
        "rcept_dt", "rcept_no", "seq", "corp_code", "corp_name", "stock_code", "corp_cls", "report_nm", "flr_nm", "rm", "live", "recv_ts"])
    writer.insert("news_articles", ARTICLES, database=writer.database, column_names=[
        "pub_ts", "link", "originallink", "title", "description", "query", "source", "recv_ts"])
    writer.insert("news_mentions", [[CENTER, a[0], a[1], "SK하이닉스", int("SK하이닉스" in a[3]), a[7]] for a in ARTICLES],
                  database=writer.database, column_names=["symbol", "pub_ts", "link", "name", "in_title", "recv_ts"])
    return Store(db, STOCKS)


@pytest.fixture(autouse=True)
def fixed_now(monkeypatch):
    monkeypatch.setattr(rules, "now_kst", lambda: rules.kst(NOW))


def names(graph, kind):
    return [n["name"] for n in graph["nodes"] if n["kind"] == kind]


def symbols(graph):
    """그림에 그리는 종목. 자리가 없어서 뺀 것은 folded 에 있다."""
    return [n["symbol"] for n in graph["nodes"] if n["kind"] == "stock" and n["id"] not in graph["folded"]]


def lines(graph, kind):
    return {(e["from"], e["to"]) for e in graph["edges"] if e["kind"] == kind}


def test_relations_appear_from_the_day_they_were_public(store):
    book = RelationBook(
        [supply(SUPPLIER, CENTER, since=TODAY), supply(CENTER, CUSTOMER, since=date(2026, 12, 23))],
        [theme("오늘 알려진 테마", CENTER, PEER, since=TODAY), theme("내일 알려질 테마", CENTER, STRANGER, since=date(2026, 12, 23))])
    graph = GraphService(store, Market(), book)
    today = graph.graph(CENTER)
    assert lines(today, "supplies") == {(SUPPLIER, CENTER)}
    assert lines(today, "theme") == {(CENTER, "theme:오늘 알려진 테마"), (PEER, "theme:오늘 알려진 테마")}
    assert symbols(today) == [CENTER, SUPPLIER, PEER] and names(today, "theme") == ["오늘 알려진 테마"]
    yesterday = graph.graph(CENTER, clock(date(2026, 12, 21), 15))
    assert symbols(yesterday) == [CENTER] and not lines(yesterday, "supplies") and not lines(yesterday, "theme")
    assert "납품 관계가 없는" in yesterday["note"]


def test_relation_line_carries_its_source(store):
    [line] = [e for e in GraphService(store, Market(), RelationBook([supply(CENTER, CUSTOMER, verified=False)], [])).graph(CENTER)["edges"]
              if e["kind"] == "supplies"]
    assert line == {"id": "000660>005930:장비", "from": CENTER, "to": CUSTOMER, "kind": "supplies", "label": "장비", "source": "어느 공시",
                    "link": "https://example.com/s", "checked": "2026-12-24", "since": "2024-01-02", "verified": False}


def test_checked_relations_come_first_then_the_biggest_moves(store):
    suppliers = [s.symbol for s in STOCKS.by_symbol.values() if s.is_common and s.symbol != CENTER][:12]
    moves = {s: change for s, change in zip(suppliers, [0.1, -9.0, 3.0, 2.0, -4.0, 5.0, 0.0, 1.0, 8.0, 7.0])}  # 끝의 둘은 시세가 없다
    unchecked = suppliers[1]  # 가장 많이 움직였지만 확인하지 않은 관계
    book = RelationBook([supply(s, CENTER, verified=s != unchecked) for s in suppliers], [])
    graph = GraphService(store, Market(now=moves), book).graph(CENTER)
    assert symbols(graph) == [CENTER, *(suppliers[i] for i in (8, 9, 5, 4, 2, 3, 7, 0, 6))]
    # 뺀 납품사도 관계는 모두 온다. 목록에서 보고 고를 수 있다
    assert graph["folded"] == [suppliers[10], suppliers[11], unchecked]
    assert lines(graph, "supplies") == {(s, CENTER) for s in suppliers}


def test_partners_of_the_same_theme_are_drawn_before_they_move(store):
    """이 종목이 오른 뒤에 움직이는 납품사도, 움직이기 전부터 그림에 있어야 고를 수 있다."""
    suppliers = [s.symbol for s in STOCKS.by_symbol.values() if s.is_common and s.symbol != CENTER][:12]
    quiet, quieter, moving = suppliers[-1], suppliers[-2], suppliers[:-2]
    moves = {s: float(20 - i) for i, s in enumerate(moving)} | {quiet: 0.1}
    themes = [theme("테마", CENTER, quiet, quieter), theme("다른 테마", CENTER, quieter)]
    graph = GraphService(store, Market(now=moves), RelationBook([supply(s, CENTER) for s in suppliers], themes)).graph(CENTER)
    assert symbols(graph) == [CENTER, quieter, quiet, *moving[:7]]  # 테마가 많이 겹치는 곳부터
    assert graph["folded"] == moving[7:]


def test_partner_that_came_in_through_a_theme_is_not_folded(store):
    suppliers = [s.symbol for s in STOCKS.by_symbol.values() if s.is_common and s.symbol != CENTER][:12]
    relations = [supply(s, CENTER) for s in suppliers]
    graph = GraphService(store, Market(), RelationBook(relations, [theme("테마", CENTER, *suppliers)])).graph(CENTER)
    assert symbols(graph) == [CENTER, *suppliers] and graph["folded"] == []


def test_theme_change_counts_members_that_are_not_drawn(store):
    others = [s.symbol for s in STOCKS.by_symbol.values() if s.is_common and s.symbol != CENTER][:7]
    moves = {s: float(i) for i, s in enumerate([CENTER, *others[:6]])}  # 0+1+…+6 을 일곱으로 나눈 3. 마지막 종목은 시세가 없다
    graph = GraphService(store, Market(now=moves), RelationBook([], [theme("테마", CENTER, *others)])).graph(CENTER)
    assert len(symbols(graph)) == 5
    assert [n["change_pct"] for n in graph["nodes"] if n["kind"] == "theme"] == [3.0]


def test_prices_are_those_of_the_asked_moment(store):
    graph = GraphService(store, Market(now={CENTER: 4.0}, past={CENTER: 1.0}), RelationBook([], []))

    def shown(at):
        found = graph.graph(CENTER, at)
        return found["at"], [n["change_pct"] for n in found["nodes"] if n["kind"] in ("stock", "market")]

    assert shown(None) == (NOW, [4.0, 1.5])
    assert shown(clock(TODAY, 10)) == (clock(TODAY, 10), [1.0, 0.2])
    assert shown(NOW + 9_999) == (NOW, [4.0, 1.5])  # 아직 오지 않은 시각은 지금으로 본다


def test_events_are_only_what_had_arrived(store):
    graph = GraphService(store, Market(), RelationBook([supply(SUPPLIER, CENTER)], []))

    def told(at=None):
        return names(graph.graph(CENTER, at), "event")

    assert told(clock(TODAY, 9, 20)) == []
    assert told(clock(TODAY, 10)) == ["아침 공시", "SK하이닉스 첫 기사", "납품 회사 공시"]
    assert set(told()) == {"아침 공시", "나중에 채워 넣은 공시", "SK하이닉스 첫 기사", "SK하이닉스 늦게 받은 기사", "납품 회사 공시"}


def test_event_points_to_the_original_and_never_carries_the_article(store):
    graph = GraphService(store, Market(), RelationBook([], [])).graph(CENTER)
    found = {n["name"]: n for n in graph["nodes"] if n["kind"] == "event"}
    assert found["SK하이닉스 늦게 받은 기사"]["link"] == "https://press.example.com/c"
    assert found["아침 공시"]["link"].endswith("rcpNo=1") and found["아침 공시"]["t"] == clock(TODAY, 9, 25)
    assert found["나중에 채워 넣은 공시"]["t"] is None  # 받은 시각은 공시가 나온 시각이 아니다
    proven = {e["label"]: e["verified"] for e in graph["edges"] if e["kind"] == "event"}
    assert proven == {"공시": True, "뉴스": False}  # 기사는 제목에 이름이 나온 것뿐이다
    assert SECRET not in json.dumps(graph, ensure_ascii=False)


def test_weekend_shows_the_last_trading_day(store):
    graph = GraphService(store, Market(), RelationBook([], []))
    sunday = date(2026, 12, 20)
    assert names(graph.graph(CENTER, clock(sunday, 12)), "event") == ["금요일 공시"]
    assert names(graph.graph(CENTER, clock(date(2026, 12, 1), 12)), "event") == []  # 저장된 첫날보다 앞


def test_stock_without_relations_still_has_a_picture(store):
    graph = GraphService(store, Market(), RelationBook([], [])).graph("247540")
    assert names(graph, "stock") == ["에코프로비엠"] and names(graph, "market") == ["코스닥"]
    assert lines(graph, "market") == {("247540", "market:KOSDAQ")}
    assert "납품 관계가 없는" in graph["note"]


def test_every_real_picture_stays_readable(store):
    """실제 관계 표에 나오는 모든 종목. 점이 24개를 넘지 않고, 이름표가 겹치지 않고, 선의 두 끝이 그림 안에 있다."""
    book = RelationBook.load(STOCKS)
    graph = GraphService(store, Market(), book)
    known = {s for r in book.supplies for s in (r.supplier, r.customer)} | {m.symbol for t in book.themes for m in t.members}
    assert len(known) > 80
    for symbol in sorted(known):
        found = graph.graph(symbol)
        ids = [n["id"] for n in found["nodes"]]
        assert len(ids) - len(found["folded"]) <= 24 and len(set(ids)) == len(ids), symbol
        assert set(found["folded"]) <= set(ids), symbol
        assert len({e["id"] for e in found["edges"]}) == len(found["edges"]), symbol
        assert {end for e in found["edges"] for end in (e["from"], e["to"])} == set(ids), symbol  # 홀로 떨어진 점도 없다
