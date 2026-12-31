"""종류의 이름. 사건의 종류와 단계, 빼는 이유, 관계의 종류."""

from dataclasses import dataclass


@dataclass(frozen=True)
class EventKind:
    name: str
    meaning: str


@dataclass(frozen=True)
class RelationKind:
    name: str
    label: str
    is_directed: bool
    source: str


# 명세 5.3의 열다섯 개. 새 종류는 코드가 아니라 지식.event_kinds에 더한다.
EVENT_KINDS = (
    EventKind("계약", "수주, 공급계약, 해지, 업무협약"),
    EventKind("실적", "분기 실적, 회사가 낸 전망"),
    EventKind("투자·증설", "공장, 장비에 쓰는 돈"),
    EventKind(
        "인수·지분",
        "인수, 합병, 분할, 지분 매각과 증여, 다른 회사나 펀드에 넣는 돈",
    ),
    EventKind("자금 조달", "유상증자, 전환사채"),
    EventKind("주주환원", "배당, 자사주 매입과 소각"),
    EventKind("제품·기술", "신제품, 기술이전, 특허"),
    EventKind("임상·허가", "임상 결과, 판매 허가"),
    EventKind("사고", "화재, 리콜, 해킹"),
    EventKind("노사", "파업, 노사 협약"),
    EventKind("소송·제재", "재판, 수사, 횡령, 과징금"),
    EventKind("경영진", "승계, 대표 교체, 사임, 사망"),
    EventKind("상장·거래", "신규 상장, 거래정지, 상장폐지, 액면분할"),
    EventKind("정책", "관세, 보조금, 업종 규제"),
    EventKind("세상일", "전쟁, 금리, 환율, 유가, 재해"),
)

STAGE_RUMOR = "소문"
STAGE_ONGOING = "진행 중"
STAGE_CONFIRMED = "확정"
STAGE_CANCELLED = "취소"
STAGES = (STAGE_RUMOR, STAGE_ONGOING, STAGE_CONFIRMED, STAGE_CANCELLED)

# 명세 5.1의 여덟 가지. AI는 이 가운데 하나로만 답할 수 있다.
SKIP_PRICE_ONLY = "주가 이야기만 있는 기사"
SKIP_OPINION = "의견, 목표주가, 종목 추천"
SKIP_STOCK_LIST = "종목 나열"
SKIP_MARKET_SUMMARY = "시황 요약"
SKIP_PROMOTION = "홍보, 행사, 수상"
SKIP_PERSON = "회사와 상관없는 사람 소식"
SKIP_SAME_NAME = "이름만 같은 기사"
SKIP_COMMENTARY = "해설, 기획, 지난 일 다시 쓰기"
SKIP_REASONS = (
    SKIP_PRICE_ONLY,
    SKIP_OPINION,
    SKIP_STOCK_LIST,
    SKIP_MARKET_SUMMARY,
    SKIP_PROMOTION,
    SKIP_PERSON,
    SKIP_SAME_NAME,
    SKIP_COMMENTARY,
)

SUPPLY = "supply"
OWNERSHIP = "ownership"
THEME = "theme"
CO_MOVEMENT = "co_movement"
CO_MENTION = "co_mention"
SAME_CUSTOMER = "same_customer"

# 명세 7.1의 여섯 가지
RELATION_KINDS = (
    RelationKind(SUPPLY, "공급", True, "공급계약 공시"),
    RelationKind(OWNERSHIP, "지분", True, "지분 공시"),
    RelationKind(THEME, "테마", False, "테마 분류"),
    RelationKind(CO_MOVEMENT, "같이 움직임", False, "주가로 계산"),
    RelationKind(CO_MENTION, "함께 언급", False, "뉴스"),
    RelationKind(SAME_CUSTOMER, "같은 고객사", False, "공급계약 공시"),
)

# 왜 그 테마인지는 받는 곳이 주지 않는다. 어디의 분류인지만 적는다.
THEME_SOURCE_LABELS = {
    "ls": "LS증권 분류",
    "sample": "지어낸 시험 자료의 분류",
}

KIND_PASSED = "합격"
KIND_CHECKING = "확인 중"
KIND_FAILED = "탈락"
