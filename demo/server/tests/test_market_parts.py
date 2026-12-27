"""시장 서비스의 부품: 종목 찾기, 봉 묶기, 테마, 기업 정보, 거래 현황, 기억 상자. DB 없이 돈다."""
import errno
import random
import threading
import time
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from app.graph.relations import RelationBook, ThemeDef, ThemeMember
from app.market import candles, profile, rules, universe
from app.market.files import DayFiles
from app.market.flow import daily_rows, day_flow
from app.market.memo import Memo
from app.market.reasons import theme_reasons, theme_summary
from app.market.search import StockNames
from app.market.store import MIN_BAR, TRADE

DAY = date(2026, 12, 22)
OPEN = rules.at(DAY, rules.REGULAR_OPEN)
NAMES = StockNames(universe.load_bundled())


def found(text: str) -> list[str]:
    return [s.name for s in NAMES.find(text)]


# ---- 종목 찾기 ----------------------------------------------------------------


@pytest.mark.parametrize("text", ["SK하이닉스", "sk 하이닉스", "하이닉스", "ㅅㅋㅎㅇㄴㅅ", "skㅎㅇㄴㅅ", "000660", "0006", "에스케이하이닉스", "하이닋"])
def test_one_stock_is_found_in_many_ways(text):
    """이름, 띄어쓰기, 별칭, 초성, 종목코드, 그리고 '하이닉스'를 치다 만 글자."""
    assert found(text)[0] == "SK하이닉스"


def test_better_matches_come_first_and_then_bigger_companies():
    names = found("현대")
    assert all(n.startswith("현대") for n in names[:5])
    stocks = universe.load_bundled().by_name
    caps = [stocks[n].market_cap for n in names if n.startswith("현대")]
    assert caps == sorted(caps, reverse=True)
    assert found("SK")[0] == "SK"  # 이름이 똑같으면 더 큰 회사보다 먼저다
    assert found("삼전") == ["삼성전자", "삼성전자우"]  # 별칭이 똑같으면 먼저, 그 말로 시작하면 다음이다


def test_nothing_is_found_for_blank_or_unknown_text():
    assert found("") == found("   ") == found("없는회사이름") == []


@pytest.mark.parametrize("title, names", [
    ("LG전자, 새 공장 짓는다", {"LG전자"}),  # LG 는 LG전자 안에 들어 있을 뿐이다
    ("SK·LG전자 공동 개발", {"SK", "LG전자"}),
    ("KTX 요금 그대로", set()),  # KT 가 아니다
    ("올해의 대상 수상작", set()),  # 두 글자 종목명은 흔한 낱말과 겹친다
    ("[예시] 한미반도체, 장중 거래량 늘어", {"한미반도체"}),
])
def test_stock_names_in_a_title(title, names):
    by_symbol = universe.load_bundled().by_symbol
    assert {by_symbol[s].name for s in NAMES.in_title(title)} == names


# ---- 봉 ----------------------------------------------------------------------


def bar(minute: int, open_: int, high: int, low: int, close: int, volume: int, day: date = DAY) -> tuple:
    start = rules.at(day, rules.REGULAR_OPEN) + minute * 60
    return b"000660", start, open_, high, low, close, volume, close * volume, volume // 2, volume // 2


def test_bars_are_grouped_from_the_session_open():
    rows = np.array([bar(0, 10, 12, 9, 11, 5), bar(2, 11, 15, 11, 14, 3), bar(3, 14, 14, 8, 9, 2),
                     bar(390, 7, 7, 7, 7, 40)], MIN_BAR)
    assert candles.tuples(candles.resample(rows, DAY, 3)) == [
        (OPEN, 10, 15, 9, 14, 8, 55 + 42), (OPEN + 180, 14, 14, 8, 9, 2, 18), (OPEN + 390 * 60, 7, 7, 7, 7, 40, 280)]
    assert candles.tuples(candles.day_bar(rows, DAY)) == [(OPEN, 10, 15, 7, 7, 50, 55 + 42 + 18 + 280)]
    assert not len(candles.resample(rows[:0], DAY, 5)) and not len(candles.day_bar(rows[:0], DAY))


@pytest.mark.parametrize("tf, starts", [
    ("120m", "08:00 09:00 11:00 13:00 15:00 15:40 17:00 19:00"), ("240m", "08:00 09:00 13:00 15:40 17:00"),
    ("60m", "08:00 09:00 10:00 11:00 12:00 13:00 14:00 15:00 15:40 16:00 17:00 18:00 19:00")])
def test_bars_never_cross_into_or_out_of_the_regular_session(tf, starts):
    """하루 전체를 보는 차트의 정규장 봉이 정규장만 보는 차트의 것과 같아야, 두 화면의 숫자가 어긋나지 않는다."""
    everything = np.array([bar(m, 5, 6, 4, 5, 1) for m in (*range(-60, -10), *range(391), *range(400, 660))], MIN_BAR)
    whole = candles.tuples(candles.resample(everything, DAY, candles.MINUTES_OF[tf]))
    assert " ".join(f"{rules.kst(b[0]):%H:%M}" for b in whole) == starts
    assert sum(b[5] for b in whole) == len(everything)
    regular = candles.tuples(candles.resample(candles.regular(everything, DAY), DAY, candles.MINUTES_OF[tf]))
    assert regular == [b for b in whole if OPEN <= b[0] < OPEN + 391 * 60]
    assert candles.tuples(candles.day_bar(everything, DAY)) == [(OPEN, 5, 6, 4, 5, 391, 391 * 5)]


def test_pages_have_no_gaps_or_duplicates():
    """체결이 뜸해 하루에 봉이 몇 개뿐인 종목도 count 개씩 끝까지 이어진다."""
    rnd = random.Random(3)
    days = [d for i in range(1, 22) if rules.is_trading_day(d := date(2026, 12, i))]
    stored = {}
    for day in days:
        minutes = sorted(rnd.sample(range(391), rnd.choice((0, 2, 9, 200))))
        stored[day] = np.array([bar(m, 5, 6, 4, 5, 1, day) for m in minutes], MIN_BAR)

    for minutes, count in ((1, 7), (1, 390), (5, 33), (60, 4), (240, 3)):
        def read(some):
            return [candles.resample(stored[d], d, minutes) for d in some]

        everything = [b for bars in read(days) for b in candles.tuples(bars)]
        got, before, more = [], None, True
        while more:
            bars, more = candles.page(days, read, rules.REGULAR_OPEN, 390 // minutes, count, before)
            assert len(bars) == count or not more
            got, before = bars + got, bars[0][0]
        assert got == everything


def test_a_page_reads_only_the_days_it_needs():
    days, read = [date(2026, 12, d) for d in (14, 15, 16, 17, 18)], []

    def bars(some):
        read.extend(some)
        return [np.array([bar(m, 5, 6, 4, 5, 1, d) for m in range(390)], MIN_BAR) for d in some]

    got, more = candles.page(days, bars, rules.REGULAR_OPEN, 390, 300, None)
    assert (len(got), more, read) == (300, True, days[-1:])


def test_the_last_page_says_there_is_nothing_older():
    """남은 봉이 딱 count 개여도 그렇다. 더 있다고 하면 차트가 빈 쪽을 달라고 한다."""
    rows = np.array([bar(m, 5, 6, 4, 5, 1) for m in range(10)], MIN_BAR)
    for before, want in ((None, (5, True)), (OPEN + 300, (5, False)), (OPEN, (0, False))):
        for bars, more in (candles.page([DAY], lambda some: [rows for _ in some], rules.REGULAR_OPEN, 390, 5, before),
                           candles.last(candles.tuples(rows), 5, before)):
            assert (len(bars), more) == want


def test_months_of_a_busy_stock_are_read_in_parts():
    """거래가 가장 많은 종목은 하루에 30만 건쯤 체결된다. 몇 달을 한 번에 물으면 DB 가 시간 안에 답하지 못한다."""
    days = [d for m in (9, 10, 11) for i in range(1, 31) if rules.is_trading_day(d := date(2026, m, i))]
    everything = np.array([bar(m, 5, 6, 4, 5, i + 1, d) for i, d in enumerate(days) for m in (-30, 0, 390, 600)], MIN_BAR)
    asked = []

    def minute_bars(symbols, start, end, *, all_hours):
        asked.append(sum(start <= rules.at(d, rules.REGULAR_OPEN) < end for d in days))
        return everything[(everything["t"] >= start) & (everything["t"] < end)]

    past = candles.PastBars(SimpleNamespace(changes=lambda _day: 0, minute_bars=minute_bars))
    for _ in range(2):  # 두 번째에는 기억해 둔 것을 준다
        got = past.read("000660", days, live_from=date(2026, 12, 1))
        assert [day["volume"].tolist() for day in got] == [[i + 1] * 4 for i in range(len(days))]
    assert sum(asked) == len(days) > 40 and max(asked) <= 20


def test_long_bars_start_on_the_first_day_of_their_period():
    """봉의 시각이 그 주의 첫 거래일이면, 지나간 날의 기록이 늦게 들어올 때 이미 그린 봉의 시각이 바뀐다."""
    days = [date(2026, 12, d) for d in (24, 28, 29, 30)] + [date(2027, 1, 4)]
    rows = np.array([bar(0, 10 * (i + 1), 10 * (i + 1) + 3, 10 * (i + 1) - 3, 10 * (i + 1) + 1, 1, d) for i, d in enumerate(days)], MIN_BAR)

    def of(tf):
        return [(str(rules.day_of(b[0])), *b[1:6]) for b in candles.tuples(candles.periods(rows, tf))]

    assert of("1w") == [("2026-12-21", 10, 13, 7, 11, 1), ("2026-12-28", 20, 43, 17, 41, 3), ("2027-01-04", 50, 53, 47, 51, 1)]
    assert of("1mo") == [("2026-12-01", 10, 43, 7, 41, 4), ("2027-01-01", 50, 53, 47, 51, 1)]
    assert of("1y") == [("2026-01-01", 10, 43, 7, 41, 4), ("2027-01-01", 50, 53, 47, 51, 1)]
    assert not len(candles.periods(rows[:0], "1w"))


def test_every_trade_is_one_bar_of_the_tick_chart():
    """같은 초에 체결된 것도 하나씩 차례로 그린다. 어디서 끊어 읽어도 봉의 시각이 같아야 앞뒤를 이어 붙일 수 있다."""
    rnd = random.Random(4)
    days = [DAY - timedelta(days=4), DAY - timedelta(days=1), DAY]
    trades, asked = [], []
    for day in days:
        for n, ts in enumerate(sorted(rnd.choices(range(rules.at(day, rules.NXT_OPEN), rules.at(day, rules.NXT_OPEN) + 900), k=400))):
            trades.append((b"000660", ts, ts * 1_000_000, 0, 1_000 + rnd.randrange(9), rnd.randrange(1, 5), 1, n + 1))
    rows = np.array(trades, TRADE)

    def read(start, end):
        asked.append((start, end))
        return rows[(rows["ts"] >= start) & (rows["ts"] < end)]

    until = int(rows["ts"][-1]) + 1
    got, before, more = [], None, True
    while more:
        bars, more = candles.tick_page(days, read, until, 130, before)
        assert len(bars) == 130 or not more
        got, before = bars + got, bars[0][0]
    assert [(int(b[0]), *b[1:]) for b in got] == [(int(r["ts"]), *[int(r["price"])] * 4, int(r["volume"]), int(r["price"]) * int(r["volume"])) for r in rows]
    times = [b[0] for b in got]
    assert times == sorted(set(times))  # 겹치는 시각이 없고 순서대로다
    asked.clear()
    candles.tick_page(days, read, until, 5, None)
    assert asked == [(until - 60, until)]  # 최근 것만 보면 되는 차트가 하루를 통째로 읽지 않는다


# ---- 테마 ---------------------------------------------------------------------


def book(*members: str) -> RelationBook:
    day = date(2026, 1, 2)
    found = tuple(ThemeMember(s, "", "", "", day, day, True) for s in members)
    return RelationBook([], [ThemeDef("반도체 장비", "", (), found)])


def test_a_theme_is_mentioned_only_when_most_of_it_moved_together():
    def texts(symbol, moves, members="ABCDE"):
        return [r["text"] for r in theme_reasons(symbol, book(*members), moves)]

    up = {"A": 3.0, "B": 1.0, "C": 1.2, "D": 0.9, "E": -4.0}  # 5종목 중 3종목, 딱 60%
    assert texts("A", up) == ["반도체 장비 테마 5종목 중 3종목이 함께 1% 이상 올랐어요"]
    assert texts("A", {s: -c for s, c in up.items()}) == ["반도체 장비 테마 5종목 중 3종목이 함께 1% 이상 내렸어요"]
    assert texts("E", up) == []  # 반대로 움직인 종목
    assert texts("A", up | {"C": 0.5}) == []  # 40%
    assert texts("A", up | {"A": 0.0}) == []  # 이 종목은 그대로다
    assert texts("A", up, "ABC") == []  # 3종목으로는 함께 움직였다고 하지 않는다
    assert texts("A", {"A": 2.0, "B": 2.0, "C": 2.0, "D": 0.0}) == ["반도체 장비 테마 4종목 중 3종목이 함께 1% 이상 올랐어요"]  # E 는 체결이 없다


def test_theme_summary_counts_only_stocks_with_trades():
    theme = book("A", "B", "C").themes[0]
    assert theme_summary(theme, {"A": 3.0, "B": -1.0}) == {"name": "반도체 장비", "change_pct": 1.0, "up": 1, "total": 2}
    assert theme_summary(theme, {}) == {"name": "반도체 장비", "change_pct": None, "up": 0, "total": 0}


# ---- 기업 정보 -----------------------------------------------------------------


def dart(data: dict, year: int = 0, code: str = "", rcept_no: str = "") -> dict:
    return {"rcept_no": rcept_no, "bsns_year": year, "reprt_code": code, "part": "", "data": data}


def account(name: str, amount: str, before: str, kind: str = "연결재무제표", order: str = "1") -> dict:
    return {"fs_nm": kind, "sj_nm": "손익계산서", "account_nm": name, "thstrm_amount": amount, "frmtrm_amount": before,
            "ord": order}


def test_company_profile_reads_opendart_fields():
    company = {"corp_name": "시험전자(주)", "ceo_nm": "홍길동", "est_dt": "19690113", "acc_mt": "12", "induty_code": "264",
               "adres": "", "hm_url": "www.example.com"}
    got = profile.build("000660", [dart(company)], [], [], collects=True)
    assert {row["label"]: row["value"] for row in got["company"]} == {
        "회사 이름": "시험전자(주)", "대표": "홍길동", "설립일": "1969-01-13", "결산월": "12월", "업종 코드": "264",
        "홈페이지": "www.example.com"}
    assert got["company"][-1]["link"] == "http://www.example.com"
    assert got["note"] == "재무제표, 배당 자료는 아직 수집하지 않았어요."


def test_financials_use_the_latest_report_and_consolidated_numbers():
    rows = [
        dart(account("매출액", "100", "90"), 2025, "11011", "20260310000001"),
        dart(account("매출액", "1,234", "-1,000", order="2"), 2025, "11011", "20260401000009"),  # 정정 보고서
        dart(account("자산총계", "5,000", "-", order="1"), 2025, "11011", "20260401000009"),
        dart(account("매출액", "777", "1", kind="재무제표"), 2025, "11011", "20260401000009"),  # 연결이 있으면 별도는 쓰지 않는다
        dart(account("매출액", "50", "40", kind="재무제표"), 2026, "11013", "20260515000001"),  # 연결이 없는 보고서
        dart(account("매출액", "70", "60"), 2026, "11014", "20261114000001"),
        dart(account("매출액", "60", "55"), 2026, "11012", "20260814000001"),
    ]
    got = profile.build("000660", [], rows, [], collects=True)["financials"]
    assert [(r["period"], r["account"], r["amount"], r["before"]) for r in got] == [
        ("2026년 3분기보고서", "매출액", 70, 60), ("2026년 반기보고서", "매출액", 60, 55), ("2026년 1분기보고서", "매출액", 50, 40),
        ("2025년 사업보고서", "자산총계", 5_000, None), ("2025년 사업보고서", "매출액", 1_234, -1_000)]
    assert got[-1]["rcept_no"] == "20260401000009"


def test_dividends_skip_empty_rows_and_the_note_says_what_is_missing():
    rows = [dart({"se": "주당 현금배당금(원)", "stock_knd": "보통주", "thstrm": "1,500"}, 2025, "11011", "1"),
            dart({"se": "주당 현금배당금(원)", "stock_knd": "우선주", "thstrm": "-"}, 2025, "11011", "1")]
    got = profile.build("000660", [], [], rows, collects=True)
    assert got["dividends"] == [{"period": "2025년 사업보고서", "item": "주당 현금배당금(원) · 보통주", "value": "1,500"}]
    assert profile.build("000660", [], [], [], collects=False)["note"] == "지금 읽는 파일에는 1분봉만 있고 기업 정보, 재무제표, 배당 자료는 없어요."


# ---- 거래 현황 -----------------------------------------------------------------


def test_flow_adds_up():
    """무작위 체결을 파이썬으로 하나씩 더한 값과 견준다."""
    rnd = random.Random(5)
    rows, cum = [], 0
    for ts in sorted(rnd.randrange(OPEN - 3_600, OPEN + 23_460 + 3_600) for _ in range(2_000)):
        volume = rnd.randrange(1, 50)
        cum += volume
        nxt, price, side = rnd.random() < 0.3, rnd.choice((100, 105, 110)), rnd.randrange(3)
        rows.append((b"000660", ts, ts * 1_000_000 + 1, nxt, price, volume, side, cum))
    trades = np.array(rows, TRADE)
    got = day_flow(DAY, trades[np.random.default_rng(1).permutation(len(trades))], 100, [])

    regular = [r for r in rows if OPEN <= r[1] < OPEN + (380 if r[3] else 391) * 60]  # NXT 의 정규장은 15:20 에 끝난다
    assert len(regular) < sum(OPEN <= r[1] < OPEN + 391 * 60 for r in rows)

    def sides(some):
        return {name: sum(r[5] for r in some if r[6] == side) for name, side in (("buy", 1), ("sell", 2))}

    side = sides(regular)
    assert got["sides"] == side
    assert got["by_price"] == [{"price": p} | sides([r for r in regular if r[4] == p]) for p in (110, 105, 100)]
    t, last = got["strength"][-1]
    assert (t, last) == (regular[-1][1] // 60 * 60, round(side["buy"] / side["sell"] * 100, 2))
    assert [b["price"] * b["volume"] for b in got["big"]] == sorted((r[4] * r[5] for r in rows), reverse=True)[:20]
    assert {b["change_pct"] for b in got["big"]} <= {0.0, 5.0, 10.0}


def test_daily_rows_compare_with_the_previous_trading_day():
    """화요일에는 거래가 없었다. 그래서 수요일은 월요일 종가가 아니라 따로 알아낸 전일 종가와 견준다."""
    friday, monday, wednesday = date(2026, 12, 18), date(2026, 12, 21), date(2026, 12, 23)

    def one(day, close):
        return np.array([bar(0, close, close + 5, close - 5, close, 10, day)], MIN_BAR)

    bars = [one(friday, 100), one(monday, 110), np.zeros(0, MIN_BAR), one(wednesday, 99)]
    got = daily_rows([friday, monday, DAY, wednesday], bars, {friday: 80, wednesday: 90}.get)
    assert [(r["day"], r["change_pct"]) for r in got] == [
        ("2026-12-23", 10.0), ("2026-12-21", 10.0), ("2026-12-18", 25.0)]


# ---- 기억 상자 -----------------------------------------------------------------


def test_memo_computes_once_even_when_asked_at_the_same_time():
    memo, calls = Memo(2), []

    def slow():
        calls.append(1)
        time.sleep(0.05)
        return len(calls)

    answers = []
    threads = [threading.Thread(target=lambda: answers.append(memo.get("a", slow))) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert answers == [1] * 5


def test_memo_forgets_the_least_used_and_the_old():
    memo = Memo(2)
    for key in ("a", "b", "a", "c"):  # b 가 가장 오래 안 쓰였다
        memo.get(key, lambda k=key: k)
    assert [memo.get(k, lambda: "다시") for k in ("a", "c", "b")] == ["a", "c", "다시"]
    short = Memo(1, seconds=0.01)
    short.get("a", lambda: 1)
    time.sleep(0.02)
    assert short.get("a", lambda: 2) == 2


@pytest.mark.parametrize("folder", ["cache", "file/cache"])
def test_a_result_that_cannot_be_kept_is_only_computed_again(tmp_path, monkeypatch, folder):
    """계산한 값을 남기는 것은 다음에 빨리 답하기 위해서일 뿐이다. 남기지 못한다고 화면이 열리지 않으면 안 된다."""
    def full(path: Path, text: str, **options):
        path.write_bytes(text.encode()[:3])
        raise OSError(errno.ENOSPC, "No space left on device")

    (tmp_path / "file").touch()
    files = DayFiles(tmp_path / folder)
    with monkeypatch.context() as disk:
        disk.setattr(Path, "write_text", full)
        files.write("base", DAY, 1, {"a": 1})
    assert files.read("base", DAY, 1) is None and list((tmp_path / folder).glob("*")) == []
    if folder == "cache":
        files.write("base", DAY, 1, {"a": 1})
        assert files.read("base", DAY, 1) == {"a": 1} and files.read("base", DAY, 2) is None


def test_memo_tries_again_after_a_failure():
    memo = Memo(1)
    with pytest.raises(ZeroDivisionError):
        memo.get("a", lambda: 1 // 0)
    assert memo.get("a", lambda: 7) == 7
