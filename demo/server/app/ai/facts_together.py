"""함께 움직인 기록. 센 값만 말하고, 누가 누구를 움직였다고 말하지 않는다."""
from __future__ import annotations

from typing import Any

from ..alchemy.korean import josa
from ..graph.service import Rule
from .facts_base import Block, Line
from .facts_relations import Relations
from .facts_words import SHOWN, lasted

FEW = 5  # 크게 오른 날이 이보다 적으면 기록이 적다고 말한다
_NO_DAYS = Line("저장된 첫 거래일의 정규장이 아직 열리지 않아서 함께 움직인 기록이 없어요.")


class Together(Relations):

    def together(self, leader: str, follower: str, rose_pct: float | None = None) -> Block:
        """두 종목이 이어서 오른 기록을 양쪽으로 센다. rose_pct 는 앞 종목이 몇 % 오른 날을 셀지다. 비우면 그래프의 기본값이다."""
        if self.unopened(leader) and self.unopened(follower):
            return Block("과거 동반 등락 기록", (_NO_DAYS,))
        lines = [Line(text, symbol=second) for first, second in ((leader, follower), (follower, leader))
                 for text in self._counted(first, second, rose_pct)]
        return Block("과거 동반 등락 기록", tuple(lines))

    def _counted(self, leader: str, follower: str, rose_pct: float | None) -> list[str]:
        first, second = self._name(leader), self._name(follower)
        if missing := next((s for s in (leader, follower) if not self._market.has_data(s)), None):
            return [f"{self._name(missing)}의 시세는 모으지 않아서 셀 수 없어요."] if missing == leader else []
        record = self._graph.history(leader, follower, *([rose_pct] if rose_pct else []))
        rule, events, followed = record["rule"], record["events"], record["followed"]
        left_out = _left_out(record)
        rose = _rose(first, rule, left_out)
        if not events:
            return [f"저장된 {record['days']}일 동안 {rose} 날이 없어서 셀 수 없어요.{left_out}"]
        then = f"{rule['within_min']}분 안에 {josa(second, '이/가')} {rule['follow_pct']:g}% 더 오른 날은"
        text = f"저장된 {record['days']}일 가운데 {rose} 날은 {events}번이에요.{left_out} "
        text += f"그 뒤 {then} {f'{followed}번이에요' if followed else '없어요'}."
        if followed:
            text += f" 걸린 시간의 가운데 값은 {josa(lasted(record['median_delay_s']), '이에요/예요')}."
        market = [r["market_pct"] for r in record["rows"] if r["market_pct"] is not None]  # 오늘처럼 아직 끝나지 않은 날은 모른다
        if up := sum(change > 0 for change in market):
            days = f"그 {events}번" if len(market) == events else f"종가까지 저장된 {len(market)}번"
            days += f" 가운데 {up}번은" if up < len(market) else " 모두" if up > 1 else "은"
            text += f" {'그날은' if events == 1 else days} 시장도 오른 날이에요."
        return [text]

    def companions(self, symbol: str, rose_pct: float | None = None, limit: int = SHOWN) -> Block:
        """이 종목이 크게 오른 뒤 이어서 오른 날이 많은 종목부터. 관계가 있는 종목만 세고, 몇 번 가운데 몇 번인지 적는다."""
        title, name = "같이 움직인 기록", self._name(symbol)
        if not self._market.has_data(symbol):
            return Block(title, (Line(f"{name}의 시세는 모으지 않아서 셀 수 없어요."),))
        if self.unopened(symbol):
            return Block(title, (_NO_DAYS,))
        counted = [s for s in self._group(symbol, "all")[1] if self._market.has_data(s)]
        if not counted:
            return Block(title, (Line(f"{josa(name, '과/와')} 관계가 저장된 종목이 없어서 셀 수 없어요."),))
        found = self._graph.histories(symbol, counted, *([Rule(rose_pct, 1.0, 30)] if rose_pct else []))
        rule, events = found[0]["rule"], max(r["events"] for r in found)
        # 세지 않은 날의 수는 뒤 종목마다 다를 수 있어서 여기서는 있다는 것만 알린다
        left_out = " 끝까지 지켜볼 수 없던 날은 세지 않았어요." if any(_left_out(r) for r in found) else ""
        rose = _rose(name, rule, left_out)
        if not events:
            return Block(title, (Line(f"저장된 {found[0]['days']}일 동안 {rose} 날이 없어서 셀 수 없어요.{left_out}"),))
        ranked = sorted((r for r in zip(counted, found, strict=True) if r[1]["followed"]),
                        key=lambda r: -r[1]["followed"] / r[1]["events"])
        only = f" 이어서 오른 {len(ranked)}종목 가운데 횟수가 많은 {limit}종목만 적었어요." if len(ranked) > limit else ""
        head = (f"{rose} 뒤 {rule['within_min']}분 안에 아래 종목도 {rule['follow_pct']:g}% 더 오른 날을 셌어요. "
                f"납품 관계나 같은 테마가 있는 {len(found)}종목을 봤어요.{only}{left_out}")
        if events < FEW:
            head += f" 그런 날이 {events}번뿐이라서, 같이 움직인다고 말하기에는 기록이 적어요."
        lines = [Line(f"{self._name(s)}: {r['events']}번 가운데 {r['followed']}번", symbol=s) for s, r in ranked[:limit]]
        return Block(title, (Line(head), *(lines or [Line("이어서 오른 종목은 없어요.")])))


def _rose(name: str, rule: dict[str, Any], left_out: str) -> str:
    """앞 종목이 크게 오른 날을 꾸미는 말. 종가가 아니라 하루 가운데 한 번이라도 닿은 날을 센다.

    세지 않은 날이 있으면 끝까지 지켜본 날만 셌다고 밝힌다.
    """
    rose = f"{josa(name, '이/가')} 장중에 한 번이라도 전날보다 {rule['leader_pct']:g}% 이상"
    return f"{rose} 오르고 끝까지 지켜볼 수 있던" if left_out else f"{rose} 오른"


def _left_out(record: dict[str, Any]) -> str:
    """앞 문장에 이어 적을, 세지 않은 날과 그 까닭. 없으면 빈 글."""
    return f" {record['left_out']}" if record["left_out"] else ""
