"""저장된 관계: 누가 누구에게 납품하는지, 어느 테마에 들어 있는지."""
from __future__ import annotations

from collections.abc import Collection

from ..alchemy.korean import josa
from ..graph.relations import Supply
from .facts_base import Block, Line, Stored, Threshold
from .facts_words import MEASURES, SHOWN, average, day_name, in_order

FOUND = "지식 그래프에서 찾은 관계"


class Relations(Stored):

    # ---- 두 회사의 사이 -----------------------------------------------------------

    def between(self, a: str, b: str, supply: bool = False) -> Block:
        """두 회사를 잇는 관계. supply 면 납품을 물은 것이라서, 납품 관계가 없으면 없다고 먼저 말한다."""
        both = f"{josa(self._name(a), '과/와')} {josa(self._name(b), '을/를')}"
        lines = [self._supply(s, b) for s in self._supplies(a) if b in (s.supplier, s.customer)]
        if supply and not lines:
            lines.append(Line(f"{both} 바로 잇는 납품 관계는 저장된 자료에 없어요."))
        lines += [Line(f"두 회사 모두 {t.name} 테마에 들어 있어요. {self._name(b)}: {m.why}.", m.link, b)
                  for t in self._book.themes_of(a) for m in t.members if m.symbol == b]
        both_know = self._shared(a, b)
        lines += [Line(f"두 회사 모두 {josa(self._name(c), '과/와')} 납품 관계가 있어요.", symbol=c) for c in both_know[:SHOWN]]
        if len(both_know) > SHOWN:
            lines.append(Line(f"두 회사 모두와 납품 관계가 있는 {len(both_know)}곳 가운데 {SHOWN}곳만 적었어요."))
        return Block(FOUND, tuple(lines) or (Line(f"{both} 바로 잇는 납품 관계나 같은 테마는 저장된 자료에 없어요."),))

    def shared(self, a: str, b: str, limit: int = SHOWN * 2) -> Block:
        """두 회사 모두와 납품 관계가 있는 회사와, 누구에게 무엇을 대는지."""
        found = self._shared(a, b)
        many = f"{len(found)}곳이에요" if found else "없어요"
        head = f"{josa(self._name(a), '과/와')} {self._name(b)} 모두와 납품 관계가 있는 회사는 저장된 자료에 {many}."
        lines = [Line(head + (f" 여기에는 {limit}곳만 적었어요." if len(found) > limit else ""))]
        for company in found[:limit]:
            gives = [s for s in self._supplies(company) if {s.supplier, s.customer} & {a, b}]
            told = [f"{self._name(s.customer)}에 {s.item}" if s.supplier == company else
                    f"{self._name(s.supplier)}에게서 {s.item}" for s in gives]
            lines.append(Line(f"{self._name(company)}: {', '.join(told)}", symbol=company))
        return Block("두 회사 모두와 납품 관계가 있는 회사", tuple(lines))

    def _shared(self, a: str, b: str) -> list[str]:
        """두 회사 모두와 납품 관계가 있는 회사의 종목코드."""
        return sorted({_other(s, a) for s in self._supplies(a)} & {_other(s, b) for s in self._supplies(b)})

    # ---- 한 회사의 거래처 ----------------------------------------------------------

    def partners(self, symbol: str, side: str = "", limit: int = SHOWN * 2, item: str = "",
                 but: Collection[str] = ()) -> Block:
        """납품 관계. side 가 suppliers 면 이 종목에 납품하는 회사, customers 면 이 종목이 납품하는 회사만 고른다.

        item 은 물은 품목이다. 그 말이 적힌 관계가 있으면 그것만, 없으면 없다고 말하고 모두 적는다. but 의 회사는 적지 않는다.
        """
        ours, theirs = self._book.supplies_to(symbol), self._book.supplied_by(symbol)
        found = {"suppliers": ours, "customers": theirs}.get(side, [*ours, *theirs])
        head = f"{josa(self._group(symbol, side)[0], '은/는')} 저장된 자료에 {_places(found)}."
        if not found and (found := [*ours, *theirs]):  # 물은 쪽은 없고 반대쪽만 있다
            other = self._group(symbol, "suppliers" if ours else "customers")[0]
            head += f" 아래는 {josa(other, '이에요/예요')}."
            item = ""
        if out := [name for s in but if (name := self._name(s)) and any(_other(f, symbol) == s for f in found)]:
            found = [s for s in found if _other(s, symbol) not in but]
            head += f" {', '.join(out)} 말고는 {_places(found)}."
        if item and found:
            made = [s for s in found if item.replace(" ", "").casefold() in s.item.replace(" ", "").casefold()]
            head += f" 그 가운데 품목에 {josa(f'‘{item}’', '이/가')} 적힌 곳은 {_places(made)}."
            found = made or found
        shown = sorted(found, key=lambda s: (not s.verified, s.supplier == symbol))[:limit]
        if len(shown) < len(found):
            head += f" 여기에는 {len(shown)}곳만 적었고, 나머지는 지식 그래프에서 볼 수 있어요."
        return Block(FOUND, (Line(head), *(self._supply(s, _other(s, symbol)) for s in shown)))

    def _group(self, symbol: str, side: str = "") -> tuple[str, list[str]]:
        """이 종목과 관계가 있는 종목들을 부르는 말과 종목코드. side 는 partners 와 같고, all 이면 같은 테마의 종목까지다."""
        name = self._name(symbol)
        ours = [s.supplier for s in self._book.supplies_to(symbol)]
        theirs = [s.customer for s in self._book.supplied_by(symbol)]
        mates = [m.symbol for t in self._book.themes_of(symbol) for m in t.members if m.symbol != symbol]
        who, stocks = {
            "suppliers": (f"{name}에 납품하는 회사", ours),
            "customers": (f"{josa(name, '이/가')} 납품하는 회사", theirs),
            "all": (f"{josa(name, '과/와')} 납품 관계나 같은 테마가 있는 종목", ours + theirs + mates),
        }.get(side, (f"{josa(name, '과/와')} 납품 관계가 있는 회사", ours + theirs))
        return who, list(dict.fromkeys(stocks))

    def _supplies(self, symbol: str) -> list[Supply]:
        return [*self._book.supplies_to(symbol), *self._book.supplied_by(symbol)]

    def _supply(self, s: Supply, about: str) -> Line:
        text = f"{josa(self._name(s.supplier), '이/가')} {self._name(s.customer)}에 {josa(s.item, '을/를')} 납품해요."
        doubt = "" if s.verified else " 아직 확인하지 못한 관계예요."
        return Line(text + doubt, s.link, about, f"{s.source}, {day_name(s.since, with_year=True)}")

    def preferred(self, symbol: str) -> list[str]:
        """이 회사의 우선주. 시세를 모으는 것이 먼저다."""
        company = self._universe.company(symbol)
        same = [s for s in self._universe.by_symbol if s != company and self._universe.company(s) == company]
        return sorted(same, key=lambda s: not self._market.has_data(s))

    # ---- 테마 -------------------------------------------------------------------

    def themes(self, symbol: str) -> Block:
        """테마와, 화면에 보이는 날에 그 테마에서 오른 종목 수."""
        lines = []
        for theme in self._book.themes_of(symbol):
            now = self._market.theme(theme)
            member = next(m for m in theme.members if m.symbol == symbol)
            rose = (f" {day_name(self.day)}에는 시세가 있는 {now['total']}종목 가운데 {now['up']}종목이 올랐어요."
                    if now["total"] else "")
            lines.append(Line(f"{theme.name} 테마: {member.why}.{rose}", member.link))
        none = Line(f"{josa(self._name(symbol), '은/는')} 저장된 테마에 들어 있지 않아요.")
        return Block("들어 있는 테마", tuple(lines) or (none,))

    def belongs(self, symbol: str, names: list[str]) -> Block:
        """이 종목이 그 테마에 들어 있는지. "반도체"처럼 테마 여럿을 부르는 말이면 그 가운데 든 것을 모두 말한다."""
        who, ours = josa(self._name(symbol), "은/는"), self.themes_of(symbol)
        themes = [self._book.theme_def(name) for name in names]
        lines = tuple(Line(f"{who} {theme.name} 테마에 들어 있어요. {member.why}.", member.link)
                      for theme in themes for member in theme.members if member.symbol == symbol)
        if lines:
            return Block("들어 있는 테마", lines)
        others = f" 들어 있는 테마는 {josa(', '.join(ours), '이에요/예요')}." if ours else ""
        return Block("들어 있는 테마", (Line(f"{who} 저장된 {' 테마와 '.join(names)} 테마에 들어 있지 않아요.{others}"),))

    def members(self, name: str, limit: int = SHOWN * 2, falling: bool = False, by: str = "change_pct",
                least: Threshold | None = None) -> Block:
        """그 테마에 든 종목과, 왜 들었는지. 화면에 보이는 날에 많이 오른 것부터 적는다. falling 이면 많이 내린 것부터다.

        by 를 주면 그 값(MEASURES)이 큰 것부터, falling 이면 작은 것부터 적는다. least 를 주면 거기에 드는 종목만 적는다.
        """
        theme, told, day = self._book.theme_def(name), MEASURES[by][1], day_name(self.day)
        why, now = {m.symbol: m for m in theme.members}, self._market.theme(theme)
        values = {m["symbol"]: m[by] if by in m else self._measured(m["symbol"], by) for m in now["members"]}
        known = [m for m in now["members"] if values[m["symbol"]] is not None]
        known.sort(key=lambda m: values[m["symbol"]], reverse=not falling)
        unknown = [m for m in now["members"] if m not in known]  # 값을 모르는 종목은 끝에 적는다
        label = self._dated(by, (m["symbol"] for m in known))
        head = f"저장된 표에 {len(theme.members)}종목이 있어요."
        if least:
            whole, known, unknown = len(known), [m for m in known if least.passes(values[m["symbol"]])], []
            found = josa(f"{len(known)}종목", "이에요/예요") if known else "없어요"
            head += f" {josa(label, '을/를')} 아는 {whole}종목 가운데 {least} 종목은 {found}."
        else:
            only, first = f"{limit}종목만 " if len(theme.members) > limit else "", f"{josa(label, '이/가')} "
            first += "작은" if falling else "큰"
            if now["total"] and by == "change_pct":
                first, many = in_order([values[m["symbol"]] for m in known], falling, "종목")
                head += f" {day}에는 시세가 있는 {many}, {average(now['change_pct'])}"
            head += f" {first} 것부터 {only}적었어요."
        lines = []
        for m in [*known, *unknown][:limit]:
            value, member = values[m["symbol"]], why[m["symbol"]]
            size = "" if value is None else f" {told(value)}."
            lines.append(Line(f"{m['name']}: {member.why}.{size}", member.link, m["symbol"]))
        return Block(f"{theme.name} 테마에 든 종목", (Line(head), *lines, *self._caps_from((line.symbol for line in lines), by)))

    def standings(self, symbol: str, names: list[str], by: str = "change_pct") -> Block:
        """이 종목이 그 테마들에서 몇 번째인지. 들어 있지 않은 테마를 물었으면 그렇다고 하고, 들어 있는 테마에서 본다."""
        ours, lines = self.themes_of(symbol), []
        inside = [name for name in names if name in ours]
        if not inside:
            below = " 아래는 들어 있는 테마에서 본 거예요." if ours else ""
            who = josa(self._name(symbol), "은/는")
            lines.append(Line(f"{who} 저장된 {', '.join(names)} 테마에 들어 있지 않아요.{below}"))
        lines += [self._standing(symbol, name, by) for name in (inside or ours)]
        return Block(f"{day_name(self.day)} 테마 안의 차례", tuple(lines))

    def _standing(self, symbol: str, name: str, by: str) -> Line:
        """화면에 보이는 날에 이 종목의 등락률이나 by 의 값(MEASURES)이 그 테마에서 몇 번째로 큰지."""
        members = self._market.theme(self._book.theme_def(name))["members"]
        moves = {m["symbol"]: m["change_pct"] for m in members if m["change_pct"] is not None}
        if symbol not in moves:
            return Line(f"{josa(self._name(symbol), '은/는')} {name} 테마에서 시세가 있는 종목이 아니라서 견줄 수 없어요.")
        among = f"{name} 테마: 시세가 있는 {len(moves)}종목 가운데"
        if by != "change_pct":
            (label, told), ours = MEASURES[by], self._measured(symbol, by) or 0
            place = 1 + sum((self._measured(s, by) or 0) > ours for s in moves)
            large = "가장 커요" if place == 1 else "가장 작아요" if place == len(moves) else f"{place}번째로 커요"
            return Line(f"{among} {josa(label, '이/가')} {large}. {josa(told(ours), '이에요/예요')}.")
        ours, order = moves[symbol], sorted(moves.values(), reverse=True)
        high = "가장 높아요" if ours == order[0] else "가장 낮아요" if ours == order[-1] else f"{order.index(ours) + 1}번째로 높아요"
        up, down = ([s for s in moves if moves[s] * sign > 0] for sign in (1, -1))
        alone = " 오른" if up == [symbol] else " 내린" if down == [symbol] else ""
        only = f"{alone} 종목은 {self._name(symbol)}뿐이에요." if alone else ""
        whole = "모두 올랐어요." if len(up) == len(moves) else "모두 내렸어요." if len(down) == len(moves) else ""
        rose = f"{len(up)}종목이 오르고" if up else "오른 종목은 없고"
        counts = whole or f"{rose} {f'{len(down)}종목이 내렸어요' if down else '내린 종목은 없어요'}."
        return Line(f"{among} 등락률이 {high}. {counts}{only} {average(sum(order) / len(order))}")

    def themes_of(self, symbol: str) -> list[str]:
        return [theme.name for theme in self._book.themes_of(symbol)]

    def theme_words(self) -> dict[str, list[str]]:
        """테마를 부르는 말 → 테마 이름들. 긴 말부터다. "반도체"처럼 이름의 앞 낱말만 말하면 테마가 여럿일 수 있다."""
        found: dict[str, list[str]] = {}
        for theme in self._book.themes:
            for word in dict.fromkeys((theme.name, *theme.aliases, theme.name.split()[0])):
                found.setdefault(word, []).append(theme.name)
        return dict(sorted(found.items(), key=lambda pair: -len(pair[0])))


def _other(s: Supply, symbol: str) -> str:
    return s.supplier if s.customer == symbol else s.customer


def _places(found: Collection[Supply]) -> str:
    return f"{len(found)}곳이에요" if found else "없어요"
