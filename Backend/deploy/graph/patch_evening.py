"""예전 공시 수집기가 저녁 공시를 그날 받게 고친다. 여러 번 돌려도 한 번만 고친다.

    python3 patch_evening.py 수집기폴더          고치기
    python3 patch_evening.py 수집기폴더 undo     되돌리기

저녁 6시 넘어 낸 공시는 접수일이 다음 영업일로 적혀서, 접수일이 오늘인 것만 물으면 다음 영업일 0시에야 받는다.
Collector 저장소의 같은 수정을 서버에 있는 코드에 그대로 넣는다. 아는 모양이 아니면 아무것도 바꾸지 않는다.
"""

import ast
import sys
from pathlib import Path

COLLECTOR = [
    (
"   지난 이틀은 한 시간마다 같은 방식으로 다시 확인한다.\n",
'''   지난 이틀은 한 시간마다 같은 방식으로 다시 확인한다.
   저녁 6시 넘어 낸 공시는 접수일이 다음 영업일로 적혀서, 저녁에는 접수일이 내일 뒤인 것도 같은 주기로 받는다.
''',
    ),
    (
"from datetime import date, datetime, timedelta, timezone\n",
"from datetime import date, datetime, time as clock, timedelta, timezone\n",
    ),
    (
"from .config import Settings, today\n",
"from .config import KST, Settings, today\n",
    ),
    (
'''HISTORY_FROM = "19990101"''',
'''AHEAD_DAYS = 10  # 접수일이 며칠 뒤까지인 공시를 미리 받을지. 연휴 때 8일 뒤로 적힌 적이 있다
EVENING = (clock(17, 55), clock(20, 30))  # 접수일이 내일 뒤인 공시가 나오는 시간. 이때는 새 공시와 같은 주기로, 나머지는 한 시간마다 본다
HISTORY_FROM = "19990101"''',
    ),
    (
"        self._last_recheck: float | None = None\n",
'''        self._last_recheck: float | None = None
        self._last_ahead: float | None = None  # 마지막으로 접수일이 내일 뒤인 공시를 확인한 때
''',
    ),
    (
"    async def sync_day(self, day: date, live",
'''    async def _known_numbers(self, day: date) -> set[str]:
        """그 접수일의 공시 가운데 저장한 것의 접수번호."""
        if day not in self._known:
            self._known[day] = await self.writer.day_numbers(day)
        return self._known[day]

    async def sync_day(self, day: date, live''',
    ),
    (
'''        known = self._known.get(day)
        if known is None:
            known = self._known[day] = await self.writer.day_numbers(day)
''',
"        known = await self._known_numbers(day)\n",
    ),
    (
'''    async def poll(self) -> int:
        """오늘 올라온 새 공시를 받는다. 한 시간에 한 번은 지난 이틀도 다시 확인한다."""
''',
'''    async def _sync_ahead(self) -> int:
        """접수일이 내일 뒤인 공시를 받는다. 새 것이 있는 접수일을 찾아서 날마다 따로 받는다."""
        now = time.monotonic()
        since = None if self._last_ahead is None else now - self._last_ahead
        if since is not None and since < RECHECK_EVERY and not EVENING[0] <= datetime.now(KST).time() <= EVENING[1]:
            return 0
        day = today()
        period = {"bgn_de": f"{day + timedelta(days=1):%Y%m%d}", "end_de": f"{day + timedelta(days=AHEAD_DAYS):%Y%m%d}"}
        days: set[date] = set()
        page = 1
        while True:
            data = await self.client.json("list.json", **period, page_no=page, page_count=LIST_PAGE)
            new = set()
            for it in data.get("list") or []:
                received = datetime.strptime(it["rcept_dt"], "%Y%m%d").date()
                if it.get("rcept_no") not in await self._known_numbers(received):
                    new.add(received)
            days |= new
            known = sum(len(numbers) for d, numbers in self._known.items() if d > day)
            if (not new and known >= int(data.get("total_count") or 0)) or page >= int(data.get("total_page") or 1):
                break
            page += 1
        live = since is not None and since < max(3 * self.settings.interval, 300)
        n = 0
        for received in sorted(days):
            found = await self.sync_day(received, live=live)
            log.info("접수일이 %s인 공시 %d건을 미리 받음", received, found)
            n += found
        self._last_ahead = now
        return n

    async def poll(self) -> int:
        """오늘 올라온 새 공시를 받는다. 한 시간에 한 번은 지난 이틀도 다시 확인한다. 저녁에는 접수일이 내일 뒤인 것도 받는다."""
''',
    ),
    (
'''        self.state["last_day"] = day.isoformat()
        self.new += n
        return n
''',
'''        self.state["last_day"] = day.isoformat()
        try:
            n += await self._sync_ahead()
        except DartError as e:
            log.warning("접수일이 내일 뒤인 공시를 확인하지 못함: %s", e)
        self.new += n
        return n
''',
    ),
    (
'''  # 기간이 필수인 API: 처음부터 오늘까지
            params.update(bgn_de=HISTORY_FROM, end_de=f"{today():%Y%m%d}")''',
'''  # 기간이 필수인 API: 처음부터, 미리 받은 공시의 접수일까지
            params.update(bgn_de=HISTORY_FROM, end_de=f"{today() + timedelta(days=AHEAD_DAYS):%Y%m%d}")''',
    ),
]  # fmt: skip
# patch_collector.py가 먼저 고친 줄. ClickHouse가 멈춰도 미리 받은 공시를 그래프 DB에 넣는다
WRITER = [("            if day != today():\n", "            if day < today():\n")]


def change(path: Path, changes: list[tuple[str, str]], is_undo: bool) -> str | None:
    """바꾼 글. 이미 그렇게 되어 있으면 None."""
    text = path.read_text(encoding="utf-8")
    if (changes[-1][1] in text) != is_undo:  # 고친 줄이 있는지로 이미 했는지 안다
        return None
    for old, new in reversed([(new, old) for old, new in changes]) if is_undo else changes:
        if text.count(old) != 1:
            raise SystemExit(f"멈춤: {path.name}이 알던 것과 달라요. 바꾼 것은 없어요.")
        text = text.replace(old, new)
    ast.parse(text)
    return text


def main() -> None:
    folder, is_undo = Path(sys.argv[1]) / "dart_collector", sys.argv[2:] == ["undo"]
    files = {folder / "collector.py": COLLECTOR}
    if "graph_outbox" in (folder / "writer.py").read_text(encoding="utf-8"):
        files[folder / "writer.py"] = WRITER
    ready = {path: text for path, changes in files.items() if (text := change(path, changes, is_undo)) is not None}
    for path, text in ready.items():
        path.write_text(text, encoding="utf-8")
    print(f"{'되돌린' if is_undo else '고친'} 파일 {len(ready)}개 (0개면 이미 되어 있어요)")


if __name__ == "__main__":
    main()
