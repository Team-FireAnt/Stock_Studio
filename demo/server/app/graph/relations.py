"""기업 관계 표. 시작할 때 JSON 두 개를 메모리에 올리고, 언어의 `leader.suppliers` 와 `theme("HBM").members` 가 이것을 읽는다.

data/relations.json
    {"supplies": [{"from": "042700", "to": "000660", "item": "TC 본더", "source": "출처 제목", "link": "https://…",
                   "since": "2023-09-01", "checked": "2026-12-24", "verified": true}]}
    from 이 납품하는 회사, to 가 납품받는 회사다. since 는 출처가 공개된 날, checked 는 우리가 확인한 날이다.
data/themes.json
    {"themes": [{"name": "HBM", "note": "한 줄 설명", "aliases": ["고대역폭메모리"],
                 "members": [{"symbol": "000660", "why": "…", "source": "…", "link": "https://…", "since": "…", "checked": "…",
                              "verified": true}]}]}
"""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from ..contracts import Member
from ..market.universe import Universe

DATA = Path(__file__).resolve().parents[2] / "data"


@dataclass(frozen=True, slots=True)
class Supply:
    """supplier 가 customer 에 납품한다."""

    supplier: str
    customer: str
    item: str
    source: str
    link: str
    since: date
    checked: date
    verified: bool


@dataclass(frozen=True, slots=True)
class ThemeMember:
    symbol: str
    why: str
    source: str
    link: str
    since: date
    checked: date
    verified: bool


@dataclass(frozen=True, slots=True)
class ThemeDef:
    name: str
    note: str
    aliases: tuple[str, ...]
    members: tuple[ThemeMember, ...]


def _key(name: str) -> str:
    return "".join(name.split()).casefold()


class RelationBook:
    """app.contracts.Relations 를 구현한다. 종목 마스터에 없는 종목은 읽을 때 뺀다."""

    def __init__(self, supplies: list[Supply], themes: list[ThemeDef]):
        self.supplies = supplies
        self.themes = themes
        self._by_customer: dict[str, list[Supply]] = defaultdict(list)
        self._by_supplier: dict[str, list[Supply]] = defaultdict(list)
        for s in supplies:
            self._by_customer[s.customer].append(s)
            self._by_supplier[s.supplier].append(s)
        self._themes = {_key(n): t for t in themes for n in (t.name, *t.aliases)}
        self._themes_of: dict[str, list[ThemeDef]] = defaultdict(list)
        for t in themes:
            for m in t.members:
                self._themes_of[m.symbol].append(t)

    @classmethod
    def load(cls, universe: Universe, folder: Path = DATA) -> RelationBook:
        def common(r: dict) -> dict:
            return {"source": r["source"], "link": r["link"], "since": date.fromisoformat(r["since"]),
                    "checked": date.fromisoformat(r["checked"]), "verified": bool(r["verified"])}

        supplies = [Supply(r["from"], r["to"], r["item"], **common(r))
                    for r in json.loads((folder / "relations.json").read_text(encoding="utf-8"))["supplies"]
                    if r["from"] in universe and r["to"] in universe]
        themes = [ThemeDef(t["name"], t["note"], tuple(t.get("aliases", ())),
                           tuple(ThemeMember(m["symbol"], m["why"], **common(m)) for m in t["members"] if m["symbol"] in universe))
                  for t in json.loads((folder / "themes.json").read_text(encoding="utf-8"))["themes"]]
        return cls(supplies, themes)

    # ---- 언어가 쓰는 것 (contracts.Relations) ----

    # 확인하지 않은 관계는 화면에 점선으로만 보여 주고, 사고파는 데는 쓰지 않는다.

    def suppliers(self, symbol: str) -> list[Member]:
        first: dict[str, date] = {}
        for s in self._by_customer.get(symbol, ()):  # 품목이 여럿이면 가장 먼저 알려진 날
            if s.verified:
                first[s.supplier] = min(s.since, first.get(s.supplier, s.since))
        return [Member(sym, since) for sym, since in sorted(first.items())]

    def theme(self, name: str) -> list[Member] | None:
        t = self._themes.get(_key(name))
        return None if t is None else [Member(m.symbol, m.since) for m in sorted(t.members, key=lambda m: m.symbol) if m.verified]

    def theme_names(self) -> list[str]:
        return [t.name for t in self.themes]

    # ---- 화면이 쓰는 것 ----

    def theme_def(self, name: str) -> ThemeDef | None:
        return self._themes.get(_key(name))

    def themes_of(self, symbol: str) -> list[ThemeDef]:
        return self._themes_of.get(symbol, [])

    def supplies_to(self, customer: str) -> list[Supply]:
        """이 회사에 납품하는 관계들."""
        return self._by_customer.get(customer, [])

    def supplied_by(self, supplier: str) -> list[Supply]:
        """이 회사가 납품하는 관계들."""
        return self._by_supplier.get(supplier, [])
