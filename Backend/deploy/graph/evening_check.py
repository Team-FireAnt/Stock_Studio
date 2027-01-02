"""접수일이 내일 뒤인 기간으로 물어도 DART가 받아 주는지 본다. 저장하지 않고 두 번만 묻는다. on_a.sh evening이 먼저 돌린다."""

import asyncio
from datetime import timedelta

from dart_collector.api import DartClient, DartError
from dart_collector.config import load_settings, today

COMPANY = "00126380"  # 늘 있는 회사면 된다


async def main() -> None:
    client = DartClient(load_settings())
    first, last = (f"{today() + timedelta(days=days):%Y%m%d}" for days in (1, 10))
    try:
        listed = await client.json("list.json", bgn_de=first, end_de=last, page_no=1, page_count=100)
        await client.json("piicDecsn.json", corp_code=COMPANY, bgn_de="19990101", end_de=last)
    except DartError as e:
        raise SystemExit(f"멈춤: DART가 내일 뒤의 날짜를 받지 않음: {e}") from None
    finally:
        await client.close()
    print(f"DART가 내일 뒤의 날짜도 받아요. 접수일이 {first}~{last}인 공시는 지금 {listed.get('total_count') or 0}건이에요.")


if __name__ == "__main__":
    asyncio.run(main())
