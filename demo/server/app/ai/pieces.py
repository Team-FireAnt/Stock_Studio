"""문장을 표현표(phrasebook)의 말로 자른다.

왼쪽부터 읽으면서 그 자리에 맞는 말 가운데 가장 긴 것을 고른다. 표에 없는 낱말은 버리지 않고 "unknown" 조각으로 남긴다.
나중에 그 조각이 조건이나 주문에 쓰이지 않았으면 "옮기지 못한 말"로 사용자에게 알려 준다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Any, Literal as OneOf

from .amounts import amount_at, clock_at, interval_at
from .names import Found, Names
from .phrasebook import AVERAGE, COPULA, LINKS, NEVER, NOT, NOT_DOING, PEAKS, REASON, ROWS, SIDES, SPANS, UNLESS, compiled


@dataclass(frozen=True, slots=True)
class Subject:
    """사고팔거나 살펴보는 것. key 는 종목코드, 테마 이름, 납품받는 회사의 종목코드, "kospi" 같은 이름이다."""

    kind: OneOf["stock", "stocks", "suppliers", "theme", "index", "chart"]
    key: str | tuple[str, ...] = ""

    @property
    def is_group(self) -> bool:
        return self.kind in ("stocks", "suppliers", "theme")


@dataclass(frozen=True, slots=True)
class Piece:
    kind: str
    start: int
    end: int
    data: Any = None
    josa: str = ""  # 바로 뒤에 붙은 조사
    link: str = ""  # 동사가 뒤와 이어지는 방식: and, or, then(~면, ~때), noun(~ㄴ 종목). 읽지 못했으면 빈 글자
    negated: bool = False  # "오르지 않으면"
    even: bool = False  # "떨어져도": 뒤에 하는 일과 상관없다는 말


_JOSA = ("이에요", "예요", "이요", "요", "으로만", "까지만", "에서엔", "에서만", "이라도",
         "까지로", "이랑", "하고", "까지", "부터", "보다", "에서", "에게", "으로", "로만", "이나", "에만", "에는", "로는",
         "랑", "로", "나", "이", "가", "은", "는", "을", "를", "의", "도", "만", "엔", "에", "와", "과")
_COUNTED = re.compile(r"(?:\s?(?:정도|가량|어치)|씩|쯤|만큼)+")  # "10주씩", "100만 원어치"
_EDGE = re.compile(r"[\s,.!?~…·:：\"'“”‘’()]|\d|$")
_SPACE = re.compile(r"(?:[^\S\n]|[~…·:：()]|\.{2,})+")
_STOP = re.compile(r"[.!?\n;]+")
_COMMA = re.compile(r",|→|⇒|[-=]+>|[/|](?=\s)")
_QUOTED = re.compile(r"“([^“”\n]{1,300})”|[\"'“‘「『]([^\"'”’」』\n]{1,60})[\"'”’」』]")  # 앞의 것은 보기가 보낸 카드의 문장이다
_CALLED = re.compile(r"\s?(?:이?라고|이?라는)(?![가-힣])")
_WORDING = re.compile(r"(?:문구|글자?|내용|문장|텍스트|이름|제목)(?:을|를|은|는|도)?\s*$")  # 뒤의 따옴표는 그렇게 적으라는 말이다
_WORD = re.compile(r"[^\s,.!?;:：]+")
_REST = re.compile("[가-힣]*")
_DEEDS = re.compile(r"(?:청산|처분|싶거든|(?:알림|알람|메시지|푸시)(?:으로)?만|(?:주|주시|주신다|줬으|주셨으)면)$")  # ㄴ 받침으로 끝나지만 뒤의 말을 꾸미지 않는다
_THINGS = re.compile(r"[가-힣]*?(?=(?:것|거|걸|건|놈|애|종목|주식)(?:들)?(?:[은는이가을를만도중]|에서)?(?:[\s,.]|$))")  # "오른거 두 개만"의 "거"
_PEAK = re.compile("(신고가|신저가)")  # 기간 없이 말하면 얼마 동안인지 모르지만, "20분 신고가"는 안다
_BOUND = re.compile("이상|이하|이내|이요|이고|이에요|이야")  # "25이하면", "10주씩이요"의 "이"는 조사가 아니다
_NO_THEME = re.compile(
    r"[가-힣A-Za-z0-9]+\s?(?:테마주?|섹터|업종|관련\s?주)"
    r"|(?:급등|급락|상승|하락|대장|주도|선도|우량|대형|중형|소형|중소형|저평가|성장|가치|배당|신고가|신저가|상한가|하한가|작전|동전|잡"
    r"|반도체|화장품|게임|은행|증권|보험|엔터|건설|철강|화학|통신|전력|로봇|인공지능|원전|제약|여행|항공|음식료|유통|의료|정유|해운)주(?:들|식)?")
_SPANS = [(compiled(pattern), data) for pattern, data in SPANS.items()]
_SIDES = [(compiled(r"\s?" + pattern), data) for pattern, data in SIDES.items()]
# 뒤에 조사가 붙는 말. 낱말의 앞부분만 맞은 것은 버린다
_NOUNS = {"measure", "average", "extreme", "pair", "band", "rank", "compare", "place", "market", "suppliers", "this_stock",
          "ready", "color", "other_color", "not_yet", "aside", "constitution", "filler", "vague", "joint", "any",
          "also", "fresh", "sold", "unmet", "edge"}
_STATED = ("compare", "amount", "ready", "measure", "average", "extreme")  # "-이면", "-이고"가 붙어 조건이 되는 말


class Cutter:
    def __init__(self, text: str, names: Names):
        self.text = text
        self._names = names
        self._seen: dict[int, Piece | None] = {}

    def run(self) -> list[Piece]:
        out: list[Piece] = []
        at = 0
        while at < len(self.text):
            if gap := _SPACE.match(self.text, at):
                at = gap.end()
                continue
            piece = (self._after(out[-1], at) if out else None) or self._known(at) or self._unknown(at)
            out.append(piece)
            at = piece.end
        return out

    # ---- 앞의 조각에 이어지는 말 --------------------------------------------------

    def _after(self, last: Piece, at: int) -> Piece | None:
        """기간 뒤의 "안에", "동안"과, 견주는 말이나 숫자 뒤의 "-면", "-일 때". 이런 말은 홀로 나오면 뜻이 없다."""
        if last.kind == "amount" and last.data.unit in ("분", "봉") and not last.josa:
            for pattern, data in _SPANS:
                if (found := pattern.match(self.text, at)) and _EDGE.match(self.text, found.end()):
                    return Piece("span", at, found.end(), data)
            if peak := _PEAK.match(self.text, at):
                return self._noun(Piece("extreme", at, peak.end(), PEAKS[peak[0]]))
            if self.text.startswith("선", at):  # "20봉선"
                return self._noun(Piece("average", at, at + 1, AVERAGE))
        if last.kind == "pace" and self.text.startswith("선", at):  # "단기선"
            return self._noun(Piece("average", at, at + 1, AVERAGE))
        found = COPULA.match(self.text, at) if last.kind in _STATED else None
        if found and (found[0] or at == last.end):  # "4%로 고쳐"의 "고"는 아니다
            piece = self._linked(Piece("copula", at, found.end()))
            return piece if piece.link and piece.end > at else None
        unless = UNLESS.match(self.text, at) if last.kind in _STATED else None
        if unless and (not unless["so"] or last.josa in ("이", "가")):  # "3% 오르거나 아니면"의 "아니면"은 "또는"이다
            piece = self._linked(Piece("copula", at, unless.end()))
            return replace(piece, negated=not piece.negated) if piece.link and piece.link != "noun" else None
        return None

    # ---- 표에 있는 말 ------------------------------------------------------------

    def _known(self, at: int) -> Piece | None:
        if at not in self._seen:
            self._seen[at] = None  # 조사를 확인하느라 같은 자리를 다시 물어도 끝없이 돌지 않는다
            self._seen[at] = self._find(at)
        return self._seen[at]

    def _find(self, at: int) -> Piece | None:
        text = self.text
        if comma := _COMMA.match(text, at):
            return Piece("comma", at, comma.end())
        if stop := _STOP.match(text, at):
            return Piece("stop", at, stop.end())
        if quoted := _QUOTED.match(text, at):
            called = _CALLED.match(text, quoted.end())  # "'10주 사 줘'라고 알려 줘"
            inside = quoted.start(quoted.lastindex or 0)
            found = None if called or _WORDING.search(text, 0, at) else self._names.at(text, inside)
            if found and found.end == quoted.end() - 1:  # "'SK하이닉스'가 3% 오르면"
                return self._noun(replace(_named(found, at), end=quoted.end()))
            return self._noun(Piece("text", at, called.end() if called else quoted.end(), (quoted[1] or quoted[2]).strip()))
        if (found := self._names.at(text, at)) and (piece := self._noun(_named(found, at))):
            return piece
        if found := interval_at(text, at):
            return self._noun(Piece("interval", at, found[1], found[0]))
        if found := clock_at(text, at):
            return self._clock(at, *found)
        best = self._row(at)
        if found := amount_at(text, at):
            counted = _COUNTED.match(text, found[1])
            amount = self._noun(Piece("amount", at, counted.end() if counted else found[1], found[0]))
            return best if best and best.kind == "not_yet" else amount  # "5일선"의 5
        if (best is None or best.kind != "not_yet") and (theme := _NO_THEME.match(text, at)):
            return self._noun(Piece("no_theme", at, theme.end()))
        return best

    def _row(self, at: int) -> Piece | None:
        """표현표에서 가장 길게 맞는 말."""
        best: Piece | None = None
        for row in ROWS:
            match = row.pattern.match(self.text, at)
            if not match or match.end() == at or best and match.end() <= best.end:
                continue
            piece = Piece(row.kind, at, match.end(), row.data)
            if row.kind == "measure":
                piece = replace(piece, data=_filled(row.data, match))
            modifies = _final(self.text[match.end() - 1]) == 4 and not _DEEDS.search(match[0])
            if row.kind == "action" and modifies:  # "칠한 거 지워 줘"의 "칠한"은 하라는 말이 아니다
                piece = replace(piece, kind="filler", data=None)
            piece = self._linked(piece) if row.kind == "verb" else self._noun(piece) if row.kind in _NOUNS else piece
            if row.kind == "action" and row.data in _SHOWING and self.text[:at].rstrip().endswith("그만"):  # "이제 그만 칠해 줘"
                piece = replace(piece, data=f"안 {row.data}")
            if row.kind == "action" and (never := NEVER.match(self.text, match.end())):
                piece = replace(piece, end=never.end(), data=f"안 {row.data}")  # "가격 고치지 말고"
            if piece and (best is None or piece.end > best.end):
                best = piece
        if best is None and (no := NOT.match(self.text, at)) and (done := self._row(no.end())):
            if done.kind == "verb":
                return replace(done, start=at, negated=not done.negated)
            if done.kind == "action" and done.data in NOT_DOING:  # "가격은 안 고치고"
                return replace(done, start=at, data=f"안 {done.data}")
        return best

    def _clock(self, at: int, clock: Any, end: int) -> Piece:
        """시각과, 뒤에 붙은 "전에", "까지", "이후로". 아무 말도 없으면 그 시각을 말한 것이다."""
        for pattern, side in _SIDES:
            found = pattern.match(self.text, end)
            if found and (_EDGE.match(self.text, found.end()) or self._starts_known(found.end())):
                return Piece("clock", at, found.end(), (clock, side))
        return replace(self._noun(Piece("clock", at, end)) or Piece("clock", at, end), data=(clock, "at"))

    def _noun(self, piece: Piece) -> Piece | None:
        """뒤에 붙은 조사까지 읽는다. 낱말의 가운데에서 끝났으면 None: "양극재"의 "양"은 수량이 아니다."""
        text, end = self.text, piece.end
        for josa in () if piece.kind == "amount" and _BOUND.match(text, end) else _JOSA:
            after = end + len(josa)
            if text.startswith(josa, end) and (_EDGE.match(text, after) or self._starts_known(after)):
                return replace(piece, end=after, josa=josa)
        whole = piece.kind == "amount" or _EDGE.match(text, end) or self._starts_known(end)
        return piece if whole or piece.kind in _STATED and COPULA.match(text, end) else None

    def _starts_known(self, at: int) -> bool:
        """붙여 쓴 문장에서 이 자리부터 아는 말이 시작하는지."""
        return at < len(self.text) and not self.text[at].isspace() and self._known(at) is not None

    def _linked(self, piece: Piece) -> Piece:
        """동사 뒤의 "-고, -면, -ㄹ 때"를 읽는다. 셋 다 아니면 "오른 종목"처럼 뒤의 말을 꾸미는 것이다."""
        if found := LINKS.match(self.text, piece.end):
            link = "or" if found["or"] else "and" if found["and"] else "then"
            return replace(piece, end=found.end(), link=link, negated=bool(found["no"]), even=bool(found["even"]))
        if (thing := _THINGS.match(self.text, piece.end)) and _final(self.text[thing.end() - 1]) in (4, 8):
            return replace(piece, end=thing.end(), link="noun")
        rest = _REST.match(self.text, piece.end).end()
        modifies = rest == piece.end or _final(self.text[rest - 1]) in (4, 8)  # "3% 상승"이거나, ㄴ 이나 ㄹ 받침으로 끝난다
        return replace(piece, end=rest, link="noun" if modifies else "")

    def _unknown(self, at: int) -> Piece:
        word = _WORD.match(self.text, at)
        end = word.end() if word else at + 1
        if word and REASON.fullmatch(word[0]):
            return Piece("filler", at, end)
        for josa in _JOSA:
            if self.text[at:end].endswith(josa) and end - at > len(josa):
                return Piece("unknown", at, end, josa=josa)
        return Piece("unknown", at, end)


_SHOWING = ("칠하기", "표시하기", "그리기", "알리기")


def _final(letter: str) -> int:
    """받침의 번호. ㄴ은 4, ㄹ은 8, 없으면 0이다."""
    return (ord(letter) - ord("가")) % 28 if "가" <= letter <= "힣" else 0


def _named(found: Found, at: int) -> Piece:
    return Piece("name", at, found.end, Subject(found.kind, found.key))


def _filled(line: Any, match: re.Match[str]) -> Any:
    """식의 {n:14} 자리에 문장에서 읽은 수를 넣는다. 말하지 않았으면 14다."""
    given = match.groupdict().get("n")
    return replace(line, code=re.sub(r"\{n:(\d+)\}", lambda m: given or m[1], line.code))
