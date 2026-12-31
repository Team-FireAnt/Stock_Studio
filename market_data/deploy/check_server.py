"""켜 둔 시세 서버를 확인한다. 데이터베이스는 읽기만 한다. 열쇠는 화면에 찍지 않는다."""
import asyncio, json, os, time, urllib.error, urllib.parse, urllib.request
from datetime import date, datetime, timedelta, timezone
import websockets
import candles
import history
import orderbook
import relations

KEY, DAY = os.environ["REPLAY_KEY"], "2026-12-24"
bad = 0


def ask(sql):
    request = urllib.request.Request(
        os.environ["CLICKHOUSE_URL"] + "/?" + urllib.parse.urlencode({"database": "stock"}), data=sql.encode(),
        headers={"X-ClickHouse-User": os.environ["CLICKHOUSE_USER"], "X-ClickHouse-Key": os.environ["CLICKHOUSE_PASSWORD"]})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read().decode().split("\n")[:-1]


def say(ok, text):
    global bad
    bad += not ok
    print(("  맞음  " if ok else "  다름  ") + text, flush=True)


async def talk(path, key, message):
    url = f"ws://127.0.0.1:8100{path}" + (f"?key={urllib.parse.quote(key)}" if key else "")
    received = []
    async with websockets.connect(url, max_size=None) as socket:
        try:
            await socket.send(json.dumps(message))
        except websockets.ConnectionClosed:
            pass  # 막힌 연결은 보내기 전에 닫힐 수 있다. 받은 말은 아래에서 읽는다
        try:
            while True:
                received.append(json.loads(await asyncio.wait_for(socket.recv(), 30)))
                if received[-1]["type"] in ("end", "error") or path == "/live":
                    break
        except websockets.ConnectionClosed:
            pass
    return received


async def watch_forming(busy):
    """20초 동안 20종목의 움직이는 봉과 호가를 받아, 1초마다 오는지와 호가가 저장된 것과 같은지 본다."""
    seoul = timezone(timedelta(hours=9))
    now = lambda: datetime.now(seoul)
    in_market = now().weekday() < 5 and "08:00" <= f"{now():%H:%M}" < "20:00"
    began, books, arrived, size = now(), [], {}, 0
    async with websockets.connect(f"ws://127.0.0.1:8100/live?key={urllib.parse.quote(KEY)}", max_size=None) as socket:
        await socket.send(json.dumps({"type": "watch", "codes": busy}))
        begin = None
        while begin is None or time.monotonic() - begin < 20:
            try:
                text = await asyncio.wait_for(socket.recv(), 20)
            except TimeoutError:
                break
            message = json.loads(text)
            if message["type"] == "history":
                begin = time.monotonic()
            elif message["type"] == "forming":
                code = message["candle"]["code"]
                size += len(text)
                if not arrived.get(code) or time.monotonic() - arrived[code][-1] > 0.05:  # 1분이 바뀔 때는 앞 봉과 새 봉이 같이 온다
                    arrived.setdefault(code, []).append(time.monotonic())
                if message["book"]:
                    books.append((code, message["book"], (now() - datetime.fromisoformat(message["book"]["time"])).total_seconds()))
            elif message["type"] == "error":
                say(False, f"움직이는 봉과 호가: {message['message']}")
                return
    if not arrived:
        say(not in_market, "움직이는 봉과 호가: 받은 것이 없음 (오늘 장이 없었으면 맞아요)")
        return
    pauses = [b - a for times in arrived.values() for a, b in zip(times, times[1:])]
    counts = [len(times) for times in arrived.values()]
    say(min(counts) >= 15, f"움직이는 봉: {len(arrived)}종목이 20초 동안 {min(counts)}~{max(counts)}번씩 옴, 가장 오래 멈춘 시간 {max(pauses, default=0):.1f}초")
    if not books:
        say(not in_market, "호가: 받은 것이 없음")
        return
    codes = ",".join(f"'{code}'" for code in busy)
    times = ",".join(sorted({str(int(datetime.fromisoformat(book["time"]).timestamp())) for _, book, _ in books}))
    stored = {(code, int(at), asks, bids) for code, at, asks, bids in (line.split("\t") for line in ask(
        f"SELECT symbol, toUnixTimestamp(ts), toJSONString(arrayFilter(x -> x.1 > 0, arrayZip(ask_prices, ask_volumes))), "
        f"toJSONString(arrayFilter(x -> x.1 > 0, arrayZip(bid_prices, bid_volumes))) FROM ticks_orderbook "
        f"WHERE symbol IN ({codes}) AND toUnixTimestamp(ts) IN ({times}) AND ts >= today() - 1"))}
    dump = lambda levels: json.dumps(levels, separators=(",", ":"))
    wrong = [code for code, book, _ in books if (code, int(datetime.fromisoformat(book["time"]).timestamp()), dump(book["asks"]), dump(book["bids"])) not in stored]
    say(not wrong, f"봉에 실린 호가: {len({code for code, _, _ in books})}종목에서 {len(books):,}번 받음, 저장된 호가와 다른 것 {len(wrong)}개")
    code, book, _ = next((b for b in reversed(books) if b[0] == "000660"), books[-1])
    print(f"        {code} {book['time'][11:19]} 매도 1호가 {book['asks'][:1]} 매수 1호가 {book['bids'][:1]} 단계 {len(book['asks'])}/{len(book['bids'])}")
    first = {}
    for code, book, delay in books:
        if book["time"] > began.isoformat():
            first.setdefault((code, dump(book["asks"]), dump(book["bids"])), delay)
    if delays := sorted(first.values()):
        print(f"        새 호가가 늦게 오는 시간: 보통 {delays[len(delays) // 2]:.1f}초, 가장 늦은 것 {delays[-1]:.1f}초")
    print(f"        한 사람이 20종목을 볼 때 보내는 양: 1초에 {size / 20 / 1024:.0f}KB")
    begin = time.monotonic()
    list(orderbook.read_orderbooks(now() - timedelta(seconds=11), busy))
    took = time.monotonic() - begin
    say(took < 0.7, f"20종목 호가를 한 번 읽는 시간: {took:.2f}초 (1초마다 읽어요)")


def get(path, key=KEY, **parameters):
    """(상태 코드, 받은 글자, 걸린 초)"""
    url = f"http://127.0.0.1:8100{path}?" + urllib.parse.urlencode(({"key": key} if key else {}) | parameters)
    begin = time.monotonic()
    try:
        with urllib.request.urlopen(url, timeout=60) as response:
            return response.status, response.read(), time.monotonic() - begin
    except urllib.error.HTTPError as error:
        return error.code, error.read(), time.monotonic() - begin


async def check_relations():
    """공급 관계가 그래프 서버의 답과 같은지 본다."""
    print("  --- 공급 관계 ---", flush=True)
    blocked = [(await asyncio.to_thread(get, "/relations", key, code="000660"))[0] for key in ("", "wrong")]
    say(blocked == [403, 403], "열쇠가 없거나 틀리면 막음")
    for code in ("000660", "005930", "042700"):
        for at in (f"{DAY}T10:15:00+09:00", "2026-07-01T10:00:00+09:00"):
            status, body, took = await asyncio.to_thread(get, "/relations", code=code, at=at)
            if status != 200:
                say(False, f"{code} {at[:10]}: {status} {body.decode(errors='replace')[:200]}")
                continue
            direct = await relations.ask_graph_server("RELATIONS", code, str(int(datetime.fromisoformat(at).timestamp())))
            edges = json.loads(body)["edges"]
            names = [f"{node['name']}({node['code']})" for node in json.loads(body)["nodes"]]
            say(body == direct, f"{code} {at[:10]}: 관계 {'모름' if edges is None else f'{len(edges)}개'}, 그래프 서버의 답과 같음 ({took:.2f}초) {', '.join(names[:6])}")
    status, _, took = await asyncio.to_thread(get, "/relations", code="000660")
    say(status == 200, f"시각을 빼고 물으면 지금의 관계를 줌 ({took:.2f}초)")
    status, body, took = await asyncio.to_thread(get, "/stocks", codes="000660")
    say(status == 200 and bool(json.loads(body)["stocks"]), f"종목 정보도 그대로 나옴 ({took:.1f}초)")


def post(path, body, key=KEY):
    """(상태 코드, 받은 JSON, 걸린 초)"""
    url = f"http://127.0.0.1:8100{path}" + (f"?key={urllib.parse.quote(key)}" if key else "")
    request = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    begin = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=70) as response:
            return response.status, json.load(response), time.monotonic() - begin
    except urllib.error.HTTPError as error:
        return error.code, json.load(error), time.monotonic() - begin


async def check_strategy_requests(bars):
    """화면이 보낸 전략을 검사하고 24일에 돌린 결과가 저장된 봉과 맞는지 본다."""
    print("  --- 전략 요청 ---", flush=True)
    source = "on candle(1m) {\n    average = sma(close, 1)\n    plot(average)\n}\n"
    status, _, _ = await asyncio.to_thread(post, "/strategy/check", {"source": source}, "")
    say(status == 403, "열쇠가 없으면 막음")
    status, good, _ = await asyncio.to_thread(post, "/strategy/check", {"source": source})
    say(status == 200 and good["ok"], f"맞는 코드는 통과: {good}")
    status, wrong, _ = await asyncio.to_thread(post, "/strategy/check", {"source": source.replace("sma(", "smaa(")})
    say(status == 200 and not wrong["ok"] and wrong["errors"][0]["line"] == 2, f"틀린 코드는 줄을 알려 줌: {wrong['errors']}")
    status, result, took = await asyncio.to_thread(
        post, "/strategy/run", {"source": source, "codes": ["042700"], "from": DAY, "to": DAY, "cash": 10_000_000})
    closes = [(bar["bar_close_time"], bar["close"]) for bar in read_chart("042700")]
    points = [(point["bar_close_time"], point["value"]) for point in result["plots"][0]["points"]] if result.get("ok") else result
    say(points == closes, f"24일에 돌리기: 봉 {len(points)}개가 차트의 봉과 같음 ({took:.1f}초)")
    traded = {bar["bar_close_time"]: bar["close"] for bar in bars if bar["code"] == "042700"}
    both = [(close, traded[at]) for at, close in closes if at in traded]
    far = max((abs(close / other - 1) for close, other in both), default=1)
    say(len(both) >= len(traded) - 5 and far < 0.01, f"저장된 봉 {len(closes)}개와 체결로 만든 봉 {len(traded)}개: 시각이 같은 봉 {len(both)}개, 종가 차이는 많아야 {far:.2%}")
    status, result, took = await asyncio.to_thread(
        post, "/strategy/run", {"source": source, "codes": ["042700"], "from": DAY, "to": "2026-12-28", "cash": 10_000_000})
    monday = [(bar["bar_close_time"], bar["close"]) for bar in candles.read_candles(date(2026, 12, 28), 1, ["042700"])]
    points = [(point["bar_close_time"], point["value"]) for point in result["plots"][0]["points"]] if result.get("ok") else result
    say(bool(monday) and points == closes + monday, f"24일과 28일을 이어서 돌리기: 저장된 봉 {len(closes)}개 뒤에 체결로 만든 봉 {len(monday)}개 ({took:.1f}초)")
    await check_account()


def read_chart(code):
    """24일의 저장된 1분봉. 차트(/candles)가 받는 것과 같다."""
    got = history.read_past_candles(code, "1m", datetime.fromisoformat("2026-12-25T00:00:00+09:00"), 1000)["candles"]
    return [bar for bar in got if bar["time"].startswith(DAY)]


async def check_account():
    """두 종목을 계좌 하나로 돌리고, 체결 기록만으로 현금을 다시 세어 평가 금액과 견준다."""
    source = "guard { stop_loss = 1% }\non candle(1m) {\n    if close > sma(close[1], 3) { buy(10주) }\n    if close < sma(close[1], 3) { sell(10주) }\n}\n"
    codes = ["042700", "095610"]
    last = {code: read_chart(code)[-1]["close"] for code in codes}
    for cash in (100_000_000, 3_000_000):
        body = {"source": source, "codes": codes, "from": DAY, "to": DAY, "cash": cash, "fee_pct": 0.015, "tax_pct": 0.2}
        status, result, took = await asyncio.to_thread(post, "/strategy/run", body)
        if status != 200 or not result["ok"]:
            say(False, f"두 종목을 {cash:,}원으로 돌리기: {status} {str(result)[:300]}")
            continue
        money, lowest, held = cash, cash, dict.fromkeys(codes, 0)
        for fill in result["fills"]:
            amount, sign = fill["price"] * fill["shares"], 1 if fill["side"] == "buy" else -1
            money -= sign * amount + fill["fee"] + fill["tax"]
            held[fill["code"]] += sign * fill["shares"]
            lowest = min(lowest, money)
        total = money + sum(held[code] * last[code] for code in codes)
        short = sum(order["reason"] == "no_cash" for order in result["unfilled"])
        say(abs(total - result["equity"][-1]["value"]) < 1 and lowest >= 0 and bool(result["fills"]),
            f"두 종목을 {cash:,}원으로 돌리기: 체결 {len(result['fills'])}번, 돈이 모자라 안 산 것 {short}번, "
            f"마지막 평가 금액 {total:,.0f}원 ({took:.1f}초)")
    busy = ask("SELECT symbol FROM ticks_trade WHERE ts >= '2026-12-24 00:00:00' AND ts < '2026-12-25 00:00:00' "
               "GROUP BY symbol ORDER BY sum(toUInt64(price) * volume) DESC LIMIT 10")
    body = {"source": source, "codes": busy, "from": "2026-12-17", "to": DAY, "cash": 100_000_000}
    status, result, took = await asyncio.to_thread(post, "/strategy/run", body)
    say(status == 200 and result["ok"], f"가장 많이 돌리는 양(10종목 6일): {status}, {took:.1f}초 (60초를 넘으면 멈춰요)")
    year = {"source": source, "from": "2026-01-02", "to": DAY, "cash": 100_000_000}
    for codes, name, code in ((["042700"], "1분봉 1종목", source), (busy, "1분봉 10종목", source), (busy, "5분봉 10종목", source.replace("candle(1m)", "candle(5m)"))):
        status, result, took = await asyncio.to_thread(post, "/strategy/run", year | {"source": code, "codes": codes})
        say(status == 200 and (result["ok"] or "액면분할" in result["errors"][0]["message"]),
            f"1년 돌리기({name}): {status}, 평가 금액 {len(result.get('equity', [])):,}개, 체결 {len(result.get('fills', [])):,}번, "
            f"{took:.1f}초 {result.get('errors') or result.get('detail') or ''}")
    today = datetime.now(history.SEOUL).date().isoformat()
    body = {"source": source.replace("candle(1m)", "candle(5m)"), "codes": ["042700"], "from": "2026-01-02", "to": today, "cash": 100_000_000}
    status, result, took = await asyncio.to_thread(post, "/strategy/run", body)
    ended = result["equity"][-1]["bar_close_time"] if result.get("equity") else None
    say(status == 200 and bool(ended) and ended > "2026-12-28", f"1월 2일부터 오늘까지 이어서 돌리기(5분봉 1종목): {ended}까지, {took:.1f}초 {result.get('errors') or result.get('detail') or ''}")


async def check_live_strategy():
    """차트 전략을 켜서 오늘 끝난 봉을 모두 받는지 보고 끈다. 사고팔지 않는다. 디버거 값과 지수도 함께 본다."""
    print("  --- 전략 켜기, 디버거, 지수 ---", flush=True)
    source = "on candle(1m) {\n    average = sma(close, 1)\n    signal up = close > average[1]\n    plot(average)\n}\n"
    body = {"source": source, "codes": ["042700", "095610"], "cash": 10_000_000}
    status, started, _ = await asyncio.to_thread(post, "/strategy/live", body, "")
    say(status == 403, "열쇠가 없으면 막음")
    status, started, took = await asyncio.to_thread(post, "/strategy/live", body)
    say(status == 200 and started["ok"], f"차트 전략 켜기: {status} {started} ({took:.1f}초)")
    if status == 200 and started["ok"]:
        path = f"/strategy/live/{started['id']}"
        status, again, _ = await asyncio.to_thread(post, "/strategy/live", body)
        say(status == 409, f"같은 종류를 또 켜면 막음: {status}")
        today = datetime.now(timezone(timedelta(hours=9))).date()
        whole = await asyncio.to_thread(lambda: list(candles.read_candles(today, 1, body["codes"])))
        for _ in range(20):
            answer = json.loads((await asyncio.to_thread(get, path))[1])
            count = sum(len(plot["points"]) for plot in answer["result"]["plots"])
            if count >= len(whole) or answer["state"] != "on":
                break
            await asyncio.sleep(1)
        say(answer["state"] == "on" and count >= len(whole) and not answer["result"]["fills"],
            f"오늘 끝난 봉 {len(whole)}개 가운데 {count}개를 받음 {answer['errors']} (장이 쉬는 날은 0개가 맞아요)")
        url = f"http://127.0.0.1:8100{path}?key={urllib.parse.quote(KEY)}"
        with urllib.request.urlopen(urllib.request.Request(url, method="DELETE"), timeout=60) as response:
            say(json.load(response)["state"] == "off", "끄기")
    trace = {"code": "042700", "from": f"{DAY}T10:00:00+09:00", "to": f"{DAY}T10:10:00+09:00"}
    status, result, _ = await asyncio.to_thread(post, "/strategy/run", body | {"from": DAY, "to": DAY, "trace": trace})
    rows = result.get("trace", [])
    say(status == 200 and bool(rows) and all(row["conditions"] for row in rows), f"디버거: 10:00~10:10의 봉 {len(rows)}개에 조건 값이 있음")
    status, answer, _ = await asyncio.to_thread(get, "/indices")
    indices = json.loads(answer).get("indices", []) if status == 200 else []
    say([index["name"] for index in indices] == ["KOSPI", "KOSDAQ"], f"지수: {status} {indices}")


async def check_ranking():
    """순위의 순서와, 순위에 실린 값이 종목 정보와 같은지 본다."""
    print("  --- 순위 ---", flush=True)
    status, _, _ = await asyncio.to_thread(get, "/ranking", "")
    say(status == 403, "열쇠가 없으면 막음")
    answers = {}
    for name in ("traded_value", "volume", "up", "down"):
        status, body, took = await asyncio.to_thread(get, "/ranking", sort=name, count=3000)
        rows = answers[name] = json.loads(body)["rows"] if status == 200 else []
        values = [row["change_pct" if name in ("up", "down") else name] for row in rows]
        first = ", ".join(f"{row['name']} {value:,}" for row, value in zip(rows[:3], values))
        say(bool(rows) and values == sorted(values, reverse=name != "down"), f"{name}: {status}, {len(rows):,}종목 ({took:.2f}초) {first}")
    in_market = datetime.now(history.SEOUL).weekday() < 5 and 8 <= datetime.now(history.SEOUL).hour < 20
    ranked = {row["code"]: {key: value for key, value in row.items() if key != "rank"} for row in answers["traded_value"]}
    codes = list(ranked)[:20]
    _, body, took = await asyncio.to_thread(get, "/stocks", codes=",".join(codes))
    different = [stock["code"] for stock in json.loads(body)["stocks"] if stock != ranked[stock["code"]]]
    say(bool(codes) and (in_market or not different), f"거래대금 상위 {len(codes)}종목이 종목 정보와 다른 것 {len(different)}개 {different[:5]} (장중에는 다를 수 있어요)")
    unknown = [code for code, row in ranked.items() if row["prev_close"] is None]
    print(f"        전일 종가를 모르는 종목 {len(unknown)}개 {unknown[:10]}")


async def main():
    print("=== 시세 서버 확인 ===", flush=True)
    grants = ask("SHOW GRANTS")
    say(grants == ["GRANT SELECT ON stock.* TO replay"], f"데이터베이스 권한이 읽기뿐: {grants}")
    watch = {"type": "watch", "codes": ["000660", "042700"]}
    start = {"type": "start", "day": DAY, "codes": ["000660", "042700"], "at": "19:58", "speed": 60}
    for path, message in (("/live", watch), ("/replay", start)):
        for key in ("", "wrong"):
            got = await talk(path, key, message)
            say(bool(got) and got[0]["type"] == "error" and "열쇠" in got[0]["message"], f"{path}: 열쇠가 {'틀리면' if key else '없으면'} 막음")
    whole = list(candles.read_candles(date.fromisoformat(DAY), 1, ["000660", "042700"]))
    got = await talk("/replay", KEY, start)
    bars = [bar for m in got for bar in (m.get("candles") or ([m["candle"]] if "candle" in m else []))]
    say(bool(whole) and bars == whole, f"재생기: 24일 봉 {len(bars):,}개, 저장된 봉 {len(whole):,}개")
    got = await talk("/live", KEY, watch)
    say(got[0]["type"] == "history", f"장중 1분봉: 연결됨, 오늘 봉 {len(got[0].get('candles', []))}개 (장이 쉬는 날은 0개가 맞아요)")
    busy = ask("SELECT symbol FROM ticks_trade WHERE ts >= '2026-12-24 00:00:00' AND ts < '2026-12-25 00:00:00' "
               "GROUP BY symbol ORDER BY sum(toUInt64(price) * volume) DESC LIMIT 20")
    begin = time.monotonic()
    count = len(list(candles.read_candles(date.fromisoformat(DAY), 1, busy)))
    took = time.monotonic() - begin
    say(took < 8, f"20종목 하루 {count:,}봉 읽기: {took:.1f}초")
    await watch_forming(busy)
    await check_relations()
    await check_strategy_requests(whole)
    await check_live_strategy()
    await check_ranking()


asyncio.run(main())
print("=== 결과 ===")
print("모두 맞아요. 서버가 다시 켜져도 저절로 켜져요." if not bad else f"안 맞는 줄이 {bad}개 있어요. 전체를 보내 주세요.")
