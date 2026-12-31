"""서버의 수집기가 체결을 Redis 에도 보내게 한다. 바꿀 자리를 모두 찾았을 때만 고친다.

    python patch.py <수집기 폴더> <백업 폴더> apply | restore
"""
import shutil
import sys
from pathlib import Path

here = Path(__file__).parent
root, backup, mode = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
NEW = root / "tick_collector/queue_out.py"
EDITS = {
    "tick_collector/ls.py": [(
        '                frame if self.sink.store_raw_trade else "",\n            ))\n',
        '                frame if self.sink.store_raw_trade else "",\n            ))\n'
        '            self.sink.queue.put(\n'
        '                code, hhmmss_to_dt(body.get("chetime"), recv), recv, (body.get("exchname") or "").strip() or "KRX",\n'
        '                "buy" if cgubun == "+" else "sell" if cgubun == "-" else "unknown", body, self.key.key_id,\n'
        '            )\n',
    )],
    "tick_collector/writer.py": [
        ("from .config import COLLECTOR_DIR, ClickHouseConfig, Settings\n", "from .config import COLLECTOR_DIR, ClickHouseConfig, Settings\nfrom .queue_out import QueueOut\n"),
        ("        self._trade = _TableBuffer(settings, TRADE_TABLE)\n", "        self.queue = QueueOut()\n        self._trade = _TableBuffer(settings, TRADE_TABLE)\n"),
    ],
    "tick_collector/__main__.py": [(
        '    tasks = [asyncio.create_task(sink.run(), name="sink")]\n',
        '    tasks = [asyncio.create_task(sink.run(), name="sink"), asyncio.create_task(sink.queue.run(), name="queue")]\n',
    )],
}
if mode == "restore":
    for path in EDITS:
        shutil.copyfile(backup / path, root / path)
    NEW.unlink(missing_ok=True)
    print("이전 코드로 되돌렸어요.")
    sys.exit()
files = {}
for path, edits in EDITS.items():
    text = (root / path).read_text(encoding="utf-8")
    for old, new in edits:
        if text.count(old) != 1:
            sys.exit(f"서버의 코드가 저장소와 달라서 아무것도 바꾸지 않았어요. {path}: {old.strip().splitlines()[0]}")
        text = text.replace(old, new)
    compile(text, path, "exec")
    files[path] = text
for path in files:
    (backup / path).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(root / path, backup / path)
NEW.write_text((here / "queue_out.py").read_text(encoding="utf-8"), encoding="utf-8")
for path, text in files.items():
    (root / path).write_text(text, encoding="utf-8")
print(f"코드 {len(files) + 1}개를 바꿨어요.")
