"""저장한 전략과 차트 공유 게시물."""
from __future__ import annotations

import re
from collections.abc import Collection
from itertools import chain, count
from typing import Any

from .config import ROOT
from .market import rules
from .saved import Saved

# 표 → 열. 지운 전략의 번호를 다시 쓰면 그 전략의 백테스트와 실행이 새 전략의 것으로 보이므로 AUTOINCREMENT 로 막는다
TABLES = {
    "strategies": "id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, source TEXT NOT NULL,"
                  " created INTEGER NOT NULL, updated INTEGER NOT NULL",
    "gallery": "id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, author TEXT NOT NULL,"
               " description TEXT NOT NULL, source TEXT NOT NULL, removed INTEGER NOT NULL, created INTEGER NOT NULL",
}
# 종목을 선언하지 않은 코드는 차트에 띄운 종목에 묶인다. 차트 없이 검사만 할 때는 아무 종목이나 하나 정한다
CHECK_SYMBOL = "005930"
EXAMPLES = ROOT / "server" / "data" / "examples"
_NAME = re.compile(r'^([ \t]*strategy[ \t]+)"((?:[^"\\\n]|\\.)*)"', re.MULTILINE)


def declared_name(source: str) -> str:
    """코드에 적힌 `strategy "이름"`. 없으면 빈 글자."""
    found = _NAME.search(source)
    return re.sub(r"\\(.)", r"\1", found[2]).strip() if found else ""


def renamed(source: str, name: str) -> str:
    """코드에 적힌 이름만 바꾼다. 이름을 적지 않은 코드는 그대로 둔다."""
    text = name.replace("\\", "\\\\").replace('"', '\\"')
    return _NAME.sub(lambda m: f'{m[1]}"{text}"', source, count=1)


def free_name(name: str, taken: Collection[str]) -> str:
    """이미 있는 이름이면 뒤에 번호를 붙인다. "따라 사기" 다음은 "따라 사기 2"."""
    return next(n for n in chain([name], (f"{name} {i}" for i in count(2))) if n not in taken)


def examples() -> list[dict[str, str]]:
    """types.ts 의 StrategyExample 목록. 처음 온 사람에게 권하는 것이 맨 앞이다. 파일의 첫 줄은 무엇을 보여 주는 예제인지 적은 주석이다."""
    out = []
    for file in sorted(EXAMPLES.glob("*.alchemy")):
        about, source = file.read_text(encoding="utf-8").split("\n", 1)
        out.append({"name": declared_name(source), "about": about.removeprefix("// "), "source": source})
    return out


class Changed(Exception):
    """고치는 사이에 다른 곳에서 코드가 바뀌었다."""


class StrategyBook:
    def __init__(self, saved: Saved):
        self._saved = saved
        for table, columns in TABLES.items():
            saved.init(f"CREATE TABLE IF NOT EXISTS {table} ({columns});")
        if not saved.get("examples_added"):  # 처음 켰을 때 한 번만. 지운 예제가 되살아나지 않게 한다
            for example in reversed(examples()):
                self.create(example["name"], example["source"])
            saved.put("examples_added", True)

    def all(self) -> list[dict[str, Any]]:
        return self._saved.rows("SELECT * FROM strategies ORDER BY updated DESC, id DESC")

    def get(self, strategy_id: int) -> dict[str, Any] | None:
        return self._saved.one("SELECT * FROM strategies WHERE id = ?", (strategy_id,))

    def create(self, name: str, source: str) -> dict[str, Any]:
        now = int(rules.now())
        new = self._saved.run("INSERT INTO strategies (name, source, created, updated) VALUES (?, ?, ?, ?)",
                              (name, source, now, now))
        return self.get(new)  # type: ignore[return-value]

    def update(self, strategy_id: int, *, name: str = "", source: str | None = None,
               base: str | None = None) -> dict[str, Any] | None:
        """코드에 `strategy "이름"`이 있으면 그 이름이 곧 전략 이름이다. 이름을 주면 코드의 이름도 함께 고친다. 없는 전략이면 None.

        base 는 고치기 시작한 코드다. 그사이 저장된 코드가 달라졌으면 덮어쓰지 않고 Changed 를 낸다.
        """
        with self._saved.together():  # 읽고 견주고 쓰는 사이에 다른 요청이 끼어들지 못하게 한다
            row = self.get(strategy_id)
            if row is None:
                return None
            if base is not None and row["source"] not in (base, source):  # 답을 못 받아 다시 보낸 코드는 이미 저장되어 있다
                raise Changed
            source = row["source"] if source is None else source
            if name:
                source = renamed(source, name)
            self._saved.run("UPDATE strategies SET name = ?, source = ?, updated = ? WHERE id = ?",
                            (name or declared_name(source) or row["name"], source, int(rules.now()), strategy_id))
            return self.get(strategy_id)

    def delete(self, strategy_id: int) -> None:
        self._saved.run("DELETE FROM strategies WHERE id = ?", (strategy_id,))

    def gallery(self) -> list[dict[str, Any]]:
        return self._saved.rows("SELECT * FROM gallery ORDER BY created DESC, id DESC")

    def publish(self, title: str, author: str, description: str, source: str, removed: int) -> dict[str, Any]:
        """removed 는 뺀 문장의 수다. 무엇이었는지는 적어 두지 않는다."""
        self._saved.run("INSERT INTO gallery (title, author, description, source, removed, created)"
                        " VALUES (?, ?, ?, ?, ?, ?)",
                        (title, author, description, source, removed, int(rules.now())))
        return self.gallery()[0]

    def take_down(self, item_id: int) -> bool:
        """공유한 차트를 내린다. 없는 번호면 False."""
        with self._saved.together():
            there = self._saved.one("SELECT id FROM gallery WHERE id = ?", (item_id,))
            self._saved.run("DELETE FROM gallery WHERE id = ?", (item_id,))
        return there is not None

    def not_after(self, t: int) -> None:
        """t(초) 뒤로 적힌 시각을 t 로 고친다. 시계를 되돌려 켜면 그 시각은 아직 오지 않은 때가 된다."""
        self._saved.run("UPDATE strategies SET created = min(created, ?1), updated = min(updated, ?1)", (t,))
        self._saved.run("UPDATE gallery SET created = min(created, ?1)", (t,))
