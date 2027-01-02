"""파라미터의 시작값과, 시각마다 쓰던 값 (검증 17).

숫자는 코드 곳곳에 적지 않고 여기에만 시작값으로 적는다. 실제로 쓰는 값은
`지식.parameters`에 있고, 바꾸면 그날부터만 달라진다. 이름과 시작값은 명세
13절이다. "더함"이라고 적은 것은 만들면서 필요해서 더한 값이다.
"""

import math
from bisect import bisect_right
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, fields, replace
from datetime import date
from typing import Any

from knowledge_graph.errors import GraphError
from knowledge_graph.kinds import RELATION_KINDS, SAME_CUSTOMER
from knowledge_graph.moments import FOREVER, find_day_start
from knowledge_graph.overseas import read_overseas_keywords

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# 과거 공시를 2015년부터 쓴다(명세 4절). 시작값도 그때부터 쓴 것으로 본다.
START_VALUES_BEGIN = find_day_start(date(2015, 1, 1))
# 재는 기준(명세 13.3)이다. 하나라도 바꾸면 모두 처음부터 다시 잰다.
MEASURING_NAMES = (
    "big_move_days",
    "big_move_tail",
    "impact_days",
    "match_groups",
    "relation_pass_gap",
    "relation_pass_count",
    "benchmark_pick_count",
    "benchmark_event_count",
    "reading_pass_rate",
    "confidence_width",
)


@dataclass(frozen=True)
class ParameterValue:
    """`지식.parameters`의 한 줄."""

    seq: int
    name: str
    value: Any
    starts_at: int


@dataclass(frozen=True)
class Parameters:
    """한 시각에 쓰던 값 전부. 기본값이 시작값이다.

    metadata의 `meaning`이 뜻이다. `most`를 넘는 값과, `can_be_zero`가 없는
    0은 사람이 잘못 적은 것으로 보고 받지 않는다.
    """

    # --- 13.1 주가로 학습 ---
    relation_kind_value: Mapping[str, float] = field(
        default_factory=lambda: {
            kind.name: 1.0
            for kind in RELATION_KINDS
            if kind.name != SAME_CUSTOMER
        },
        metadata={
            "meaning": "관계 종류마다 얼마나 높게 칠까. 모두 1로 시작",
            "most": 1.0,
            "can_be_zero": True,
        },
    )
    hop_decay: float = field(
        default=0.5,
        metadata={
            "meaning": "한 칸 멀어질 때 점수를 얼마로 줄일까",
            "most": 1.0,
            "can_be_zero": True,
        },
    )
    supply_strength_scale: float = field(
        default=0.30,
        metadata={"meaning": "계약이 받는 쪽 매출의 얼마면 가장 굵은 선일까"},
    )
    supply_scale_choices: Sequence[float] = field(
        default=(0.1, 0.2, 0.3, 0.5, 1.0),
        metadata={
            "meaning": "더함. supply_strength_scale을 고를 때 해 볼 값들"
        },
    )
    max_hops: int = field(
        default=2, metadata={"meaning": "몇 칸까지 따라갈까"}
    )
    supply_unknown_strength: float = field(
        default=0.1,
        metadata={
            "meaning": "공시에 금액이나 매출이 없을 때 공급의 굵기",
            "most": 1.0,
            "can_be_zero": True,
        },
    )
    mentioned_score: float = field(
        default=0.5,
        metadata={
            "meaning": "기사에 이름만 나온 회사에게 몇 점을 줄까",
            "most": 1.0,
            "can_be_zero": True,
        },
    )
    ownership_min_percent: float = field(
        default=5.0, metadata={"meaning": "지분이 몇 % 이상일 때 이을까"}
    )
    co_movement_days: int = field(
        default=120,
        metadata={"meaning": "같이 움직였는지 몇 거래일을 볼까"},
    )
    co_movement_min: float = field(
        default=0.3,
        metadata={
            "meaning": "공급 관계가 있는 두 회사를 이을 최소 점수",
            "most": 1.0,
        },
    )
    co_movement_min_unlinked: float = field(
        default=0.6,
        metadata={
            "meaning": "공급 관계가 없는 두 회사를 이을 최소 점수",
            "most": 1.0,
        },
    )
    co_mention_days: int = field(
        default=60, metadata={"meaning": "함께 나온 사건을 며칠 동안 셀까"}
    )
    co_mention_max_companies: int = field(
        default=5,
        metadata={"meaning": "회사가 몇 곳 넘게 나온 기사를 뺄까"},
    )
    attention_window: int = field(
        default=24, metadata={"meaning": "최근 기사 수를 셀 시간"}
    )
    attention_usual_days: int = field(
        default=60, metadata={"meaning": "평소로 볼 날수"}
    )

    # --- 13.2 사람이 만든 정답으로 ---
    event_window_days: int = field(
        default=3,
        metadata={"meaning": "며칠 안의 기사까지 같은 사건으로 볼까"},
    )
    issue_window_days: int = field(
        default=365,
        metadata={"meaning": "며칠 안의 사건까지 같은 이슈로 이을까"},
    )
    duplicate_similarity: float = field(
        default=0.70,
        metadata={"meaning": "글이 얼마나 같으면 베낀 기사일까", "most": 1.0},
    )

    # --- 13.3 우리가 정함. 결과가 좋아지는 쪽으로 바꾸지 않는다 ---
    big_move_days: int = field(
        default=240,
        metadata={"meaning": "평소를 몇 거래일로 보고 큰 움직임을 정할까"},
    )
    big_move_tail: float = field(
        default=0.05,
        metadata={
            "meaning": "위아래 얼마에 들면 크게 움직인 걸까",
            "most": 0.5,
        },
    )
    impact_days: int = field(
        default=1, metadata={"meaning": "사건 뒤 몇 거래일의 주가를 볼까"}
    )
    match_groups: int = field(
        default=5,
        metadata={"meaning": "견줄 회사를 고를 때 몇 묶음으로 나눌까"},
    )
    relation_pass_gap: float = field(
        default=3.0, metadata={"meaning": "관계의 합격 점수(점)"}
    )
    relation_pass_count: int = field(
        default=300, metadata={"meaning": "합격에 필요한 사건 수"}
    )
    benchmark_pick_count: int = field(
        default=5, metadata={"meaning": "겨룰 때 몇 종목을 고를까"}
    )
    benchmark_event_count: int = field(
        default=300, metadata={"meaning": "몇 번 겨룰까"}
    )
    reading_pass_rate: float = field(
        default=0.95,
        metadata={
            "meaning": "기사 읽기를 얼마나 맞히면 자동으로 돌릴까",
            "most": 1.0,
        },
    )
    confidence_width: float = field(
        default=1.96,
        metadata={
            "meaning": "더함. 우연을 감안할 때 표준오차의 몇 배를 볼까. "
            "100번 중 95번은 맞는 폭이다"
        },
    )

    # --- 13.4 쓰면서 고침 ---
    min_path_score: float = field(
        default=0.05,
        metadata={
            "meaning": "길의 값이 이보다 낮으면 따라가지 않는다",
            "most": 1.0,
            "can_be_zero": True,
        },
    )
    expand_width: int = field(
        default=50, metadata={"meaning": "한 칸마다 몇 곳까지 볼까"}
    )
    near_table_size: int = field(
        default=50,
        metadata={"meaning": "회사마다 가까운 종목을 몇 곳 저장할까"},
    )
    disclosure_poll_seconds: int = field(
        default=10,
        metadata={"meaning": "장중에 새 공시를 몇 초마다 확인할까"},
    )
    title_target_seconds: int = field(
        default=5, metadata={"meaning": "제목을 읽는 목표 시간(초)"}
    )
    body_target_seconds: int = field(
        default=10, metadata={"meaning": "본문까지 확인하는 목표 시간(초)"}
    )
    news_lag_unknown_seconds: int = field(
        default=30,
        metadata={"meaning": "몇 초 밀리면 뉴스 조건을 모름으로 답할까"},
    )
    screen_per_kind: int = field(
        default=5, metadata={"meaning": "화면에 종류마다 몇 개 줄까"}
    )
    screen_source_count: int = field(
        default=20,
        metadata={"meaning": "사건 하나에 기사와 공시를 몇 개 줄까"},
    )
    recent_event_days: int = field(
        default=30, metadata={"meaning": "며칠 치 사건을 먼저 보여 줄까"}
    )
    news_relatedness_weight: float = field(
        default=0.5,
        metadata={
            "meaning": "더함. 회사 화면에서 소식을 늘어놓을 때 연관 점수를 "
            "얼마나 볼까. 나머지는 기사 수다. 재지 않은 임시 값이다. 자기 "
            "소식은 연관 점수가 늘 1이라, 이 값이 news_min_score보다 크면 "
            "기사 하나짜리까지 모두 나온다",
            "most": 1.0,
            "can_be_zero": True,
        },
    )
    news_full_article_count: int = field(
        default=50,
        metadata={
            "meaning": "더함. 기사가 몇 개면 가장 큰 소식으로 볼까. 진짜 "
            "기사를 제목으로만 어림잡아 묶어 보고 정했다. AI가 읽은 뒤에 "
            "다시 본다"
        },
    )
    news_disclosure_size: float = field(
        default=0.5,
        metadata={
            "meaning": "더함. 공시가 있는 사건은 기사가 적어도 소식 크기를 "
            "얼마로 볼까",
            "most": 1.0,
            "can_be_zero": True,
        },
    )
    news_min_score: float = field(
        default=0.7,
        metadata={
            "meaning": "더함. 회사 화면에 처음 보여 줄 소식의 가장 낮은 "
            "점수. 개수로는 자르지 않아 값을 낮추면 큰 회사의 화면이 가득 "
            "찬다",
            "most": 1.0,
            "can_be_zero": True,
        },
    )
    debugger_days_before: int = field(
        default=30,
        metadata={"meaning": "디버거에서 거래 며칠 전부터 볼까"},
    )
    overseas_keywords: Sequence[str] = field(
        default_factory=read_overseas_keywords,
        metadata={"meaning": "해외 소식을 찾을 검색어"},
    )
    attention_usual_floor: float = field(
        default=1.0,
        metadata={"meaning": "평소 기사 수가 이보다 적으면 이 값으로 나눈다"},
    )
    new_kind_review_count: int = field(
        default=5, metadata={"meaning": "새 종류가 몇 번 나오면 사람이 볼까"}
    )
    body_timeout_seconds: int = field(
        default=20,
        metadata={
            "meaning": "몇 초 안에 본문을 확인 못 하면 주문을 안 할까. "
            "늘리려면 사람이 승인한다"
        },
    )
    rise_day_min_percent: float = field(
        default=3.0,
        metadata={
            "meaning": "더함. 함께 움직인 기록에서 가운데 회사가 몇 % 이상 "
            "오른 날을 셀까. 화면 명세 FE-GRAPH-08"
        },
    )
    past_disclosure_delay_seconds: int = field(
        default=60,
        metadata={
            "meaning": "더함. 과거 공시는 나온 시각에서 몇 초 뒤에 안 것으로 "
            "볼까. 명세 4절의 1분",
            "can_be_zero": True,
        },
    )
    past_news_delay_seconds: int = field(
        default=10,
        metadata={
            "meaning": "더함. 과거 기사는 몇 초 뒤에 안 것으로 볼까. 아직 "
            "재지 못해 본문까지 읽는 목표 시간과 같게 두었다",
            "can_be_zero": True,
        },
    )
    daily_work_hour: int = field(
        default=20,
        metadata={
            "meaning": "더함. 하루 봉을 쓸 수 있고, DB와 맞춰 보는 시각. "
            "넥스트레이드 장이 끝나는 때다"
        },
    )
    change_poll_seconds: float = field(
        default=1.0,
        metadata={
            "meaning": "더함. 새 번호 신호를 놓쳤을 때를 대비해 몇 초마다 "
            "DB를 다시 볼까"
        },
    )
    price_refresh_seconds: int = field(
        default=60,
        metadata={"meaning": "더함. 읽어 둔 하루 봉을 몇 초 뒤에 다시 볼까"},
    )
    same_event_question_count: int = field(
        default=5,
        metadata={
            "meaning": "더함. 기사 하나를 앞의 사건 몇 개와 견줘 물어볼까. "
            "비슷한 것부터다"
        },
    )
    same_event_source_count: int = field(
        default=3,
        metadata={
            "meaning": "더함. 같은 일인지 물을 때 앞 사건의 글을 몇 개까지 "
            "보여 줄까"
        },
    )
    attention_min_coverage: float = field(
        default=0.95,
        metadata={
            "meaning": "더함. 기사를 받지 못한 때가 있어도 이만큼은 받고 "
            "있었으면 평소의 몇 배를 셈한다",
            "most": 1.0,
        },
    )
    reader_timeout_seconds: int = field(
        default=60,
        metadata={"meaning": "더함. AI의 답을 한 번에 몇 초까지 기다릴까"},
    )
    reader_retry_count: int = field(
        default=2,
        metadata={
            "meaning": "더함. AI와 연결이 끊기거나 바쁘다고 할 때 곧바로 "
            "몇 번 더 물을까",
            "can_be_zero": True,
        },
    )
    reader_wait_seconds: int = field(
        default=60,
        metadata={
            "meaning": "더함. AI가 답하지 않은 기사를 몇 초 뒤에 다시 물을까"
        },
    )
    reader_give_up_count: int = field(
        default=3,
        metadata={
            "meaning": "더함. 다른 질문에는 답하면서 한 질문에만 몇 번 "
            "답하지 않으면 그 기사를 못 읽은 것으로 두고 넘어갈까"
        },
    )
    reader_worker_count: int = field(
        default=8,
        metadata={"meaning": "더함. AI에게 한꺼번에 몇 개까지 물을까"},
    )
    source_silence_seconds: int = field(
        default=60,
        metadata={
            "meaning": "더함. 받는 곳이 몇 초 답하지 않으면 끊긴 것으로 "
            "볼까"
        },
    )
    reader_max_tokens: int = field(
        default=16000,
        metadata={
            "meaning": "더함. AI의 답 하나의 최대 길이(토큰). 생각하는 것도 "
            "들어간다"
        },
    )
    save_margin_seconds: float = field(
        default=0.2,
        metadata={
            "meaning": "더함. 저장이 끝나는 때를 미리 알 수 없어 알게 된 "
            "시각에 더하는 여유",
            "can_be_zero": True,
        },
    )


class ParameterHistory:
    """값마다 언제부터 썼는지의 기록. 시각을 주면 그때의 값을 준다."""

    def __init__(self, values: Sequence[ParameterValue] = ()) -> None:
        self._values = tuple(sorted(values, key=_find_order))
        self._starts = [value.starts_at for value in self._values]
        self._cache: dict[int, Parameters] = {}

    @property
    def values(self) -> tuple[ParameterValue, ...]:
        """쓰기 시작한 순서."""
        return self._values

    @property
    def names(self) -> frozenset[str]:
        return frozenset(value.name for value in self._values)

    def add(self, values: Sequence[ParameterValue]) -> "ParameterHistory":
        """옛 기록은 그대로 두고 새 기록을 더한 것을 돌려준다."""
        return ParameterHistory((*self._values, *values))

    def find(self, at: int) -> Parameters:
        """기록이 시작하기 전이면 시작값을 준다."""
        count = bisect_right(self._starts, at)
        if count not in self._cache:
            self._cache[count] = _apply_values(self._values[:count])
        return self._cache[count]

    def find_next_start(self, at: int) -> int:
        """다음에 값이 바뀌는 시각. 없으면 아주 먼 때."""
        later = [start for start in self._starts if start > at]
        return min(later, default=FOREVER)


def fix_parameters(parameters: Parameters) -> ParameterHistory:
    """언제로 물어도 이 값을 주는 기록. 다른 값을 해 볼 때 쓴다."""
    return ParameterHistory(
        [
            ParameterValue(i, item.name, getattr(parameters, item.name), 0)
            for i, item in enumerate(fields(Parameters))
        ]
    )


def check_value(name: str, value: Any) -> None:
    """이름이 없거나, 모양이나 범위가 시작값과 맞지 않으면 에러다."""
    known = {item.name: item for item in fields(Parameters)}
    if name not in known:
        raise GraphError(f"parameter {name!r}: expected a known name")
    start, limits = getattr(Parameters(), name), known[name].metadata
    if isinstance(start, Mapping):
        _check_keys(name, value, start)
        for key, number in value.items():
            _check_number(f"{name}.{key}", number, 1.0, limits)
    elif isinstance(start, Sequence):
        _check_list(name, value, start, limits)
    else:
        _check_number(name, value, start, limits)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_order(value: ParameterValue) -> tuple[int, int]:
    return value.starts_at, value.seq


def _apply_values(values: Sequence[ParameterValue]) -> Parameters:
    known = {item.name for item in fields(Parameters)}
    latest = {item.name: item.value for item in values}
    unknown = sorted(set(latest) - known)
    if unknown:
        raise GraphError(
            f"지식.parameters: expected names in Parameters but got {unknown}"
        )
    return replace(Parameters(), **latest)


def _check_keys(name: str, value: Any, start: Mapping[str, float]) -> None:
    if not isinstance(value, Mapping) or set(value) != set(start):
        raise GraphError(
            f"parameter {name}: expected exactly the names {sorted(start)} "
            f"but got {value!r}"
        )


def _check_list(
    name: str, value: Any, start: Sequence[Any], limits: Mapping[str, Any]
) -> None:
    """시작값처럼 글자의 목록이거나 숫자의 목록이어야 한다."""
    if not isinstance(value, Sequence) or isinstance(value, str) or not value:
        raise GraphError(
            f"parameter {name}: expected a list but got {value!r}"
        )
    for item in value:
        if not isinstance(start[0], str):
            _check_number(name, item, start[0], limits)
        elif not isinstance(item, str):
            raise GraphError(
                f"parameter {name}: expected a text but got {item!r}"
            )


def _check_number(
    name: str, value: Any, start: float, limits: Mapping[str, Any]
) -> None:
    """시작값이 정수면 정수여야 한다."""
    kinds = (int,) if isinstance(start, int) else (int, float)
    if isinstance(value, bool) or not isinstance(value, kinds):
        raise GraphError(
            f"parameter {name}: expected a number like {start} "
            f"but got {value!r}"
        )
    most, can_be_zero = limits.get("most", math.inf), "can_be_zero" in limits
    is_in_range = math.isfinite(value) and 0 <= value <= most
    if not is_in_range or (value == 0 and not can_be_zero):
        least = "0 or more" if can_be_zero else "more than 0"
        raise GraphError(
            f"parameter {name}: expected {least} and at most {most} "
            f"but got {value}"
        )
