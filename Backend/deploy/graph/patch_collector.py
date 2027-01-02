"""예전 공시·뉴스 수집기가 받은 것을 그래프 DB에도 따로 내놓게 고친다. 여러 번 돌려도 한 번만 고친다.

    python3 patch_collector.py 수집기폴더          고치기
    python3 patch_collector.py 수집기폴더 undo     되돌리기

아는 모양이 아니면 아무것도 바꾸지 않는다. 먼저 것은 옆에 .before-graph로 남긴다.
"""

import ast
import shutil
import sys
from pathlib import Path

IMPORT = "from tick_collector.writer import make_client\n"
INSERT = "        if not rows:\n            return True\n        for attempt in range(1, MAX_RETRY + 1):\n"
DROP = '        graph_outbox.drop(COLLECTOR_DIR / "graph_outbox", table, COLUMNS[table], rows)\n'
COMMON = [
    (IMPORT, "from tick_collector import graph_outbox\nfrom tick_collector.config import COLLECTOR_DIR\n" + IMPORT),
    (INSERT, INSERT.replace("        for attempt", DROP + "        for attempt")),
]
CHANGES = {
    "dart_collector/writer.py": [
        *COMMON,
        ('        rows = await self.query(f"SELECT rcept_no FROM {DISCLOSURES} WHERE rcept_dt = toDate(%(d)s)", {"d": day.isoformat()})\n',
         '        try:\n'
         '            rows = await self.query(f"SELECT rcept_no FROM {DISCLOSURES} WHERE rcept_dt = toDate(%(d)s)", {"d": day.isoformat()})\n'
         '        except Exception as e:  # noqa: BLE001 - ClickHouse 가 멈춰도 새날의 공시는 그래프 DB 에 계속 넣는다\n'
         '            if day != today():\n'
         '                raise\n'
         '            log.warning("저장한 공시를 확인하지 못함. 오늘 것이 아직 없다고 보고 받는다: %s", type(e).__name__)\n'
         '            return set()\n'),
        ("from .config import Settings\n", "from .config import Settings, today\n"),
    ],
    "news_collector/writer.py": [
        *COMMON,
        ("        self.spooled = 0\n\n    def _call", "        self.spooled = 0\n        self._handed: set[str] = set()  # 켠 뒤에 넣은 기사의 주소\n\n    def _call"),
        (DROP, DROP + "        if table == ARTICLES:\n            self._handed.update(row[1] for row in rows)\n"),
        ("    async def existing_links(self, articles: list) -> set[str]:\n",
         "    async def existing_links(self, articles: list) -> set[str]:\n"
         '        """ClickHouse 가 멈춰도 새 기사는 그래프 DB 에 계속 넣는다. 그동안은 켠 뒤에 넣은 것만 안다."""\n'
         "        try:\n"
         "            return await self._stored_links(articles)\n"
         "        except Exception as e:  # noqa: BLE001\n"
         '            log.warning("저장한 기사를 확인하지 못함: %s", type(e).__name__)\n'
         "            return set(self._handed)\n\n"
         "    async def _stored_links(self, articles: list) -> set[str]:\n"),
    ],
}  # fmt: skip


def main() -> None:
    folder, is_undo = Path(sys.argv[1]), sys.argv[2:] == ["undo"]
    ready = {}
    for name, changes in CHANGES.items():
        path = folder / name
        before = path.with_name(path.name + ".before-graph")
        if is_undo:
            if before.exists():
                shutil.copyfile(before, path)
                before.unlink()
            continue
        text = path.read_text(encoding="utf-8")
        if "graph_outbox" in text:
            continue
        for old, new in changes:
            if text.count(old) != 1:
                raise SystemExit(f"멈춤: {name}이 알던 것과 달라요. 바꾼 것은 없어요.")
            text = text.replace(old, new)
        ast.parse(text)
        ready[path] = text
    for path, text in ready.items():
        shutil.copyfile(path, path.with_name(path.name + ".before-graph"))
        path.write_text(text, encoding="utf-8")
    print("되돌렸어요." if is_undo else f"고친 파일 {len(ready)}개 (0개면 이미 고쳐져 있어요)")


if __name__ == "__main__":
    main()
