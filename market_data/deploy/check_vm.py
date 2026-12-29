"""시세 서버 안의 VM을 진짜 봉으로 확인한다. 데이터베이스는 읽기만 한다.

같은 봉으로 사고팔 때를 여기서 따로 계산해, VM이 낸 체결과 하나씩 견준다.
"""
import asyncio, os, time
from datetime import date, datetime, timedelta, timezone
from live import Live
from replay import load_finished_from_server, load_forming_from_server, load_from_server, load_orderbooks_from_server
from strategy import StrategyError, follow_live, open_strategy

LEADER, SUPPLIER, STRANGER = "000660", "095610", "042700"
bad = 0


def say(ok, text):
    global bad
    bad += not ok
    print(("  맞음  " if ok else "  다름  ") + text, flush=True)


def write_strategy(percent):
    return f"""guard {{ stop_loss = 1.5% }}

on candle(1m) {{
    rise = leader.change_from_prev_close_pct
    if contains_stock(leader.suppliers, stock) and rise[1] < {percent}% and rise >= {percent}% {{
        buy(10주)
    }}
}}
"""


async def ask_suppliers(times):
    """시각마다 그래프 서버가 아는 공급사. 모르면 None."""
    host, _, port = os.environ["GRAPH_SERVER"].rpartition(":")
    reader, writer = await asyncio.wait_for(asyncio.open_connection(host, int(port)), 3)

    async def line():
        return (await asyncio.wait_for(reader.readline(), 3)).decode().strip()

    answers = {}
    try:
        for at in times:
            words = ("SUPPLIERS", LEADER, str(int(datetime.fromisoformat(at).timestamp())))
            writer.write((f"*{len(words)}\r\n" + "".join(f"${len(w)}\r\n{w}\r\n" for w in words)).encode())
            head = await line()
            if head in ("*-1", "$-1", "_"):
                answers[at] = None
            elif head.startswith("*"):
                answers[at] = [(await line(), await line())[1] for _ in range(int(head[1:]))]
            else:
                raise ValueError(f"그래프 서버의 답이 이상해요: {head}")
    finally:
        writer.close()
    return answers


def join_leader(candles, code):
    """(봉, 하이닉스가 전날보다 오른 %). 그때까지 끝난 마지막 하이닉스 봉을 쓴다."""
    ordered = sorted(candles, key=lambda c: (c["bar_close_time"], c["code"] != LEADER))
    joined, leader = [], None
    for candle in ordered:
        if candle["code"] == LEADER:
            leader = candle
        if candle["code"] == code:
            known = leader and leader["prev_close"]
            joined.append((candle, round((leader["close"] / leader["prev_close"] - 1) * 100, 9) if known else None))
    return joined


def expect_fills(joined, suppliers, code, percent):
    fills, order, bought = [], None, None
    before = None
    for candle, rise in joined:
        if order:
            fills.append((candle["bar_close_time"], order, candle["open"]))
            bought = candle["open"] if order == "buy" else None
            order = None
        if bought:
            order = "sell" if candle["close"] * 1000 <= bought * 985 else None
        elif None not in (before, rise) and before < percent <= rise and code in (suppliers[candle["bar_close_time"]] or []):
            order = "buy"
        before = rise
    return fills


def pick_percent(joined):
    """반드시 사게 되는 기준을 찾는다. 하이닉스가 가장 자주 넘은 %다."""
    rises = [rise for _, rise in joined if rise is not None]
    levels = [n / 100 + 0.005 for n in range(int(min(rises) * 100), int(max(rises) * 100) + 1, 5)]
    return round(max(levels, key=lambda level: sum(a < level <= b for a, b in zip(rises, rises[1:]))), 3)


async def run(candles, code, percent):
    fills, count = [], 0
    begin = time.monotonic()
    async with open_strategy(write_strategy(percent), [code], LEADER) as strategy:
        async for result in strategy.feed(candles):
            count += 1
            fills += result["fills"]
        await strategy.finish()
    return fills, count, time.monotonic() - begin


def same(fills, expected):
    seconds = lambda text: datetime.fromisoformat(text)
    return ([(seconds(f["bar_close_time"]), f["side"], float(f["price"])) for f in fills]
            == [(seconds(at), side, float(price)) for at, side, price in expected])


async def compare(day, code, percent, label, candles, joined, suppliers):
    fills, count, took = await run(candles, code, percent)
    expected = expect_fills(joined, suppliers, code, percent)
    say(count == len(joined) > 0 and same(fills, expected),
        f"{day} {code} {label}: 봉 {count}개, VM 체결 {len(fills)}번, 따로 계산한 체결 {len(expected)}번 ({took:.1f}초)")
    for fill in fills[:6]:
        print(f"        {fill['bar_close_time'][11:16]} {'삼' if fill['side'] == 'buy' else '팜'} {fill['shares']}주 {fill['price']}원")
    if not same(fills, expected):
        print("        따로 계산한 것:", expected[:6])
    return len(fills)


async def check_day(day):
    candles = await asyncio.to_thread(load_from_server, date.fromisoformat(day), [LEADER, SUPPLIER, STRANGER])
    trades = 0
    for code in (SUPPLIER, STRANGER):
        joined = join_leader(candles, code)
        if not joined or all(rise is None for _, rise in joined):
            say(False, f"{day} {code}: 봉이나 전날 종가가 없음")
            continue
        suppliers = await ask_suppliers([candle["bar_close_time"] for candle, _ in joined])
        known = {None if v is None else code in v for v in suppliers.values()}
        print(f"  {day} {code}은 그래프 서버에서 하이닉스 공급사가 {'맞아요' if known == {True} else '아니에요' if known == {False} else f'섞여 있어요 {known}'}")
        if code == SUPPLIER:
            say(True in known, f"{day}: 그래프 서버가 {SUPPLIER}을 하이닉스 공급사로 답함")
            await compare(day, code, 3, "3% 전략", candles, joined, suppliers)
        percent = pick_percent(joined)
        trades += await compare(day, code, percent, f"시험용 {percent}% 전략", candles, joined, suppliers)
    say(trades > 0, f"{day}: 시험용 전략이 실제로 사고팖 ({trades}번)")


async def check_today():
    """장중에 쓰는 길로 오늘 봉을 넣어 보고, 하루를 한 번에 넣은 결과와 견준다."""
    today = datetime.now(timezone(timedelta(hours=9))).date()
    candles = await asyncio.to_thread(load_from_server, today, [LEADER, SUPPLIER])
    joined = join_leader(candles, SUPPLIER)
    if not joined:
        print("  오늘은 봉이 없어서 장중 확인은 건너뛰어요.")
        return
    percent = pick_percent(joined)
    whole, count, _ = await run(candles, SUPPLIER, percent)
    live = Live(load_from_server, load_finished_from_server, load_forming_from_server, load_orderbooks_from_server)
    fills, received = [], 0
    async with open_strategy(write_strategy(percent), [SUPPLIER], LEADER) as strategy:
        results = follow_live(strategy, live)
        try:
            async with asyncio.timeout(60):
                while received < count:
                    fills += (await anext(results))["fills"]
                    received += 1
        except TimeoutError:
            pass
        await results.aclose()
    say(received == count and fills == whole, f"오늘 {today} 장중에 쓰는 길: 봉 {received}개, 체결 {len(fills)}번, 하루를 한 번에 넣은 것과 {'같음' if fills == whole else '다름'}")


async def main():
    try:
        await run([], SUPPLIER, "틀린")
        say(False, "틀린 전략인데 VM이 받아들임")
    except StrategyError as error:
        say(True, f"틀린 전략은 이유를 알려 줌: {str(error)[:60]}")
    for day in ("2026-12-24", "2026-12-17"):
        try:
            await check_day(day)
        except Exception as error:
            say(False, f"{day}: {type(error).__name__} {error}")
    try:
        await check_today()
    except Exception as error:
        say(False, f"오늘 봉: {type(error).__name__} {error}")
    memory = "/sys/fs/cgroup/memory.current"
    if os.path.exists(memory):
        used = int(open(memory).read()) / 1024 / 1024
        say(used < 450, f"시세 서버가 쓰는 메모리 {used:.0f}MB (한도 1,536MB)")


asyncio.run(main())
print("=== VM 결과 ===")
print("VM은 모두 맞아요." if not bad else f"안 맞는 줄이 {bad}개 있어요. 전체를 보내 주세요.")
raise SystemExit(bad > 0)
