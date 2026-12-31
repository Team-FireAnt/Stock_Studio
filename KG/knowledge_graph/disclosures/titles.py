"""공시 제목으로 사건의 종류와 단계를 정한다(명세 4절의 표).

거래소에 내는 공시의 제목은 아직 실제 목록과 맞춰 보지 않았다. 표에 없는
제목은 사건으로 만들지 않고 몇 건인지만 센다.
"""

import re
from dataclasses import dataclass

from knowledge_graph.kinds import STAGE_CANCELLED, STAGE_CONFIRMED

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DisclosureTitle:
    """표에 있는 공시의 제목을 읽은 것."""

    name: str
    kind: str
    stage: str
    is_correction: bool
    is_from_subsidiary: bool

    @property
    def is_supply_contract(self) -> bool:
        return self.name.startswith(_SUPPLY_CONTRACT)

    @property
    def is_trading_halt(self) -> bool:
        """거래정지와 그 해제."""
        return self.name.startswith(_TRADING_HALT)

    @property
    def is_trading_resumed(self) -> bool:
        return self.is_trading_halt and "해제" in self.name


def parse_title(title: str) -> DisclosureTitle | None:
    """표에 없는 제목이면 None."""
    is_correction = _CORRECTION_MARK.match(title.strip()) is not None
    name = normalize_title(title)
    kind = _find_kind(name)
    if kind is None:
        return None
    is_cancelled = any(word in name for word in _CANCEL_WORDS)
    return DisclosureTitle(
        name=name,
        kind=kind,
        stage=STAGE_CANCELLED if is_cancelled else STAGE_CONFIRMED,
        is_correction=is_correction,
        is_from_subsidiary=_SUBSIDIARY_MARK in name,
    )


def normalize_title(title: str) -> str:
    """앞의 [기재정정], 띄어쓰기, 가운뎃점을 뺀 제목."""
    without_marks = _LEADING_MARKS.sub("", title.strip())
    return _IGNORED_CHARACTERS.sub("", without_marks)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_SUPPLY_CONTRACT = "단일판매공급계약"
_TRADING_HALT = "주권매매거래정지"
_SUBSIDIARY_MARK = "자회사의주요경영사항"
_CANCEL_WORDS = ("해지", "철회")
_CLINICAL_TITLE = "투자판단관련주요경영사항"
_CLINICAL_WORDS = ("임상", "품목허가")
_CORRECTION_MARK = re.compile(r"\[(기재정정|첨부정정|첨부추가)\]")
_LEADING_MARKS = re.compile(r"^(\[[^\]]*\]\s*)+")
_IGNORED_CHARACTERS = re.compile(r"[\s·ㆍ・‧･,]")
# 앞부터 견준다. 제목이 이 말로 시작하면 그 종류다.
_TITLE_STARTS = (
    ("계약", ("단일판매공급계약체결", "단일판매공급계약해지")),
    ("실적", ("영업(잠정)실적", "연결재무제표기준영업(잠정)실적")),
    ("실적", ("매출액또는손익구조",)),
    ("투자·증설", ("신규시설투자", "유형자산양수결정")),
    ("인수·지분", ("회사합병결정", "회사분할결정", "회사분할합병결정")),
    ("인수·지분", ("주식교환이전결정", "영업양수결정", "영업양도결정")),
    ("인수·지분", ("타법인주식및출자증권양수결정",)),
    ("인수·지분", ("타법인주식및출자증권양도결정", "최대주주변경")),
    ("자금 조달", ("유상증자결정", "유무상증자결정")),
    ("자금 조달", ("전환사채권발행결정", "신주인수권부사채권발행결정")),
    ("자금 조달", ("교환사채권발행결정",)),
    ("주주환원", ("자기주식취득결정", "자기주식취득신탁계약체결결정")),
    ("주주환원", ("주식소각결정", "현금현물배당결정")),
    ("사고", ("생산중단", "재해발생", "영업정지")),
    ("소송·제재", ("소송등의제기", "횡령배임혐의발생", "벌금등의부과")),
    ("경영진", ("대표이사변경", "대표이사(대표집행임원)변경")),
    ("상장·거래", (_TRADING_HALT, "상장폐지", "주식분할결정")),
    ("상장·거래", ("주식병합결정", "감자결정", "부도발생")),
    ("상장·거래", ("회생절차개시신청",)),
)


def _find_kind(name: str) -> str | None:
    if name.startswith(_CLINICAL_TITLE):
        is_clinical = any(word in name for word in _CLINICAL_WORDS)
        return "임상·허가" if is_clinical else None
    # "주요사항보고서(유상증자결정)"처럼 괄호 안에 진짜 제목이 있는 것도 있다
    inner = name.removeprefix("주요사항보고서(")
    for kind, starts in _TITLE_STARTS:
        if inner.startswith(starts):
            return kind
    return None
