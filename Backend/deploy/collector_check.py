"""수집기를 바꾸기 전에 본다. collector.sh가 새 이미지 안에서 돌린다. LS에는 붙지 않는다.

1) LS 키와 종목 배정이 새 수집기에 맞는지  2) 예전 수집기가 저장한 LS의 원본을 새 코드로 읽으면 저장된 값과 같은지
"""

import asyncio
import json

from market_data import config as configuration
from market_data import db, ls
from market_data.collector import Collector
from market_data.tick import Tick


def main() -> None:
    config = configuration.load()
    plan = asyncio.run(Collector(config)._plan())
    counts = {name: sum(each.tr_code == ls.TRADE for session in sessions for each in session) for name, sessions in plan.items()}
    print(f"배정: 종목 {sum(counts.values())}개, 키 {len(plan)}개, 연결 {sum(map(len, plan.values()))}개")
    if not sum(counts.values()):
        raise SystemExit("맡을 종목이 없어요")

    client = db.connect(config)  # 이름이 _LS로 끝나는 키는 예전 수집기가 적은 것이다
    newest = client.query("SELECT toString(toDate(max(ts))) FROM ticks_trade WHERE ts > now() - INTERVAL 10 DAY AND endsWith(key_id, '_LS')").result_rows[0][0]
    if newest.startswith("1970"):
        print("원본 읽기: 최근 10일에 예전 수집기가 저장한 것이 없어 건너뜀")
        return
    # 원본은 커서 하루를 다 읽지 않는다. 종목 50개에서 체결 400건씩만 본다
    sql = """
        SELECT toUnixTimestamp64Micro(recv_ts), raw, symbol, toUInt32(ts), toString(venue), price, volume, toString(side), cum_volume
        FROM ticks_trade WHERE ts >= toDateTime64(toDate({day:String}), 3, 'Asia/Seoul')
          AND endsWith(key_id, '_LS') AND symbol IN (SELECT DISTINCT symbol FROM ticks_trade WHERE ts >= toDateTime64(toDate({day:String}), 3, 'Asia/Seoul') ORDER BY cityHash64(symbol) LIMIT 50)
        LIMIT 400 BY symbol SETTINGS max_threads = 1"""
    rows = client.query(sql, parameters={"day": newest}).result_rows
    wrong, uncounted, read, filled, example = 0, 0, 0, 0, None
    for received, raw, *stored in rows:
        kind = json.loads(raw).get("header", {}).get("tr_cd") if raw else None
        if kind != ls.TRADE:  # 저녁에 조회로 채운 체결은 원본에 조회 이름(t8454)이 적혀 있다. 실시간 메시지가 아니다
            filled += 1
            continue
        tick = ls.read_message(raw, received / 1e6, "check")
        if not isinstance(tick, Tick):
            raise SystemExit(f"원본을 체결로 읽지 못했어요: {raw[:300]}")
        read += 1
        found = [tick.symbol, tick.ts, tick.venue, tick.price, tick.volume, tick.side, tick.cum_volume]
        uncounted += not (tick.sell_n or tick.buy_n)
        if found != stored:
            wrong += 1
            example = example or (found, stored)
    print(f"원본 읽기: {newest}의 체결 {read:,}건 가운데 다른 것 {wrong}건 (체결 수가 빈 것 {uncounted}건, 조회로 채운 것이라 건너뜀 {filled}건)")
    if example:
        print("  새 코드:", example[0], "\n  저장된 값:", example[1])
    if wrong or not read:
        raise SystemExit(1)


main()
