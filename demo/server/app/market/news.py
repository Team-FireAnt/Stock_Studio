"""종목마다 제목에 이름이 나온 기사를 찾는다."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from .search import StockNames
from .store import Store

BATCH, BATCHES_MAX = 1_000, 5


class NewsFinder:
    """수집기가 기사와 종목을 이어 두었으면(news_mentions) 그것을 쓰고, 이어 두지 않았으면 제목에서 이름을 찾는다."""

    def __init__(self, store: Store, names: StockNames):
        self._store = store
        self._names = names

    def of(self, symbols: Iterable[str], until: int, *, since: int = 0, seen_by: int | None = None,
           each: int = 30) -> dict[str, list[dict[str, Any]]]:
        """종목 → 기사, 최신부터 each 건까지. 기사가 없는 종목은 빠져 있다. seen_by 를 주면 그때까지 받은 기사만 본다.

        최신 기사부터 BATCH 건씩 읽는다. 이름이 든 제목이 많아도(LG 를 찾으면 LG전자 기사도 온다) 정해 둔 횟수만 읽는다.
        """
        found: dict[str, list[dict[str, Any]]] = defaultdict(list)
        left = set(symbols)
        linked = bool(left) and self._store.has_mentions(until, since)
        if not linked:
            left &= self._names.in_titles.keys()
        links: set[str] = set()
        for _ in range(BATCHES_MAX if left else 0):
            pick = {"symbols": sorted(left)} if linked else {"words": sorted(self._names.in_titles[s] for s in left)}
            rows = self._store.news(until, since=since, seen_by=seen_by, limit=BATCH, **pick)
            for r in rows:
                named = r["symbols"] if linked else self._names.in_title(r["title"])
                for s in left.intersection(named) if r["link"] not in links else ():
                    if len(found[s]) < each:
                        found[s].append(r)
            left = {s for s in left if len(found[s]) < each}
            if len(rows) < BATCH or not left:
                break
            links |= {r["link"] for r in rows}
            until = rows[-1]["t"]  # 같은 초에 나온 기사가 잘렸을 수 있어서 그 초부터 다시 읽고, 이미 본 것은 뺀다
        return {s: rows for s, rows in found.items() if rows}
