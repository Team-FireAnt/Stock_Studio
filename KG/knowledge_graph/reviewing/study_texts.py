"""잰 결과를 터미널에 보여 줄 글로 바꾼다(명세 7.7, 8.3).

있었던 일을 센 숫자다. 앞으로 오를 것이라는 뜻의 말을 쓰지 않는다.
"""

from collections.abc import Mapping, Sequence

from knowledge_graph.kinds import KIND_PASSED
from knowledge_graph.measuring.contest import (
    EQUAL,
    OURS,
    OUTSIDE,
    RANDOM,
    ContestResult,
)
from knowledge_graph.measuring.contest_runner import OutsideContest
from knowledge_graph.measuring.kind_result import (
    KindResult,
    PeriodResult,
    is_passing,
)
from knowledge_graph.measuring.periods import Period
from knowledge_graph.measuring.real_exam import EXAM_LIMITS, RealExam
from knowledge_graph.measuring.relation_gap import GapSummary
from knowledge_graph.measuring.study import HopResult, Study
from knowledge_graph.measuring.study_plan import Split
from knowledge_graph.measuring.study_records import LIMITS, NOT_DONE
from knowledge_graph.measuring.value_trials import ValueTrial
from knowledge_graph.parameters import Parameters
from knowledge_graph.reviewing.text_table import format_table

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def describe_study(study: Study, parameters: Parameters) -> list[str]:
    parts = {
        result.kind: (result.practice, result.mock) for result in study.results
    }
    return [
        *_describe_kinds(parts),
        "",
        *_describe_statuses(study),
        *_warn_about_single_pairs(study.results, parameters),
        "",
        *_describe_hops(study.hops),
        *map(_describe_trial, study.trials),
        "",
        *_describe_contest(study.plan.mock, study.contest, study.outside),
        *_describe_choice(study, parameters),
        "",
        *_describe_limits(LIMITS),
    ]


def describe_exam(exam: RealExam) -> list[str]:
    (first, *_) = exam.results.values()
    parts = {kind: (part,) for kind, part in exam.results.items()}
    return [
        *_describe_kinds(parts),
        "",
        *_describe_contest(first.period, exam.contest, exam.outside),
        "",
        *_describe_limits((*LIMITS, *EXAM_LIMITS)),
    ]


def describe_split(split: Split) -> list[str]:
    lines = [
        f"{split.kind}: {split.first_day}부터 모았다. {split.split_day}부터가 "
        "뒤쪽이다. 재기 전에 적어 두었다."
    ]
    if split.is_late:
        lines.append(
            "주의: 이미 잰 뒤에 다시 나눴다. 결과를 보고 고른 날이면 그 "
            "결과는 믿을 수 없다. 기록에도 남겼다."
        )
    return lines


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_HEAD = (
    "종류",
    "구간",
    "사건",
    "이어진%",
    "비슷한%",
    "차이",
    "낮게",
    "높게",
    "다음 날",
    "하나뿐",
)


def _describe_kinds(parts: Mapping[str, Sequence[PeriodResult]]) -> list[str]:
    """크게 움직인 비율. 차이가 관계 점수다."""
    rows = [
        row
        for kind, listed in parts.items()
        for part in listed
        for row in _create_rows(kind, part)
    ]
    return [
        "공시한 회사가 크게 움직인 날, 이어진 회사가 크게 움직인 비율",
        *format_table([_HEAD, *rows]),
        "판정은 이름만 적힌 줄로 한다. 같은 사건은 그날 소식이 공시한 회사의 그 "
        "사건인 상대방이고, 판정에 넣지 않는다.",
    ]


def _create_rows(kind: str, part: PeriodResult) -> list[tuple[str, ...]]:
    """판정하는 줄 아래에, 따로 센 것과 예전 기준으로 센 것을 둔다."""
    lines = (
        (kind, part.same_day, part.next_day, part.same_day_only.gap),
        (
            f"{kind}(같은 사건)",
            part.same_day_same_event,
            part.next_day_same_event,
            None,
        ),
        (f"{kind}(예전 기준)", part.old_same_day, part.old_next_day, None),
    )
    return [_create_row(part.period.name, *line) for line in lines]


def _create_row(
    period: str,
    name: str,
    same: GapSummary,
    later: GapSummary,
    only_gap: float | None,
) -> tuple[str, ...]:
    return (
        name,
        period,
        str(same.count),
        *map(
            _format_number,
            (
                same.linked_rate,
                same.other_rate,
                same.gap,
                same.low,
                same.high,
                later.gap,
                only_gap,
            ),
        ),
    )


def _format_number(value: float | None) -> str:
    return "-" if value is None else f"{value:.1f}"


def _describe_statuses(study: Study) -> list[str]:
    judged = {result.kind: result.status for result in study.results}
    skipped = study.plan.skipped
    return [
        *(f"  {kind}: {status}" for kind, status in judged.items()),
        *(f"  {kind}: 재지 않음. {why}" for kind, why in skipped.items()),
    ]


def _warn_about_single_pairs(
    results: Sequence[KindResult], parameters: Parameters
) -> list[str]:
    """다른 관계 덕분에 넘은 것일 수 있어 알려 준다."""
    return [
        f"  주의: {result.kind}는 합격이지만, 관계가 그것 하나뿐인 짝만 세면 "
        "합격선을 넘지 못한다."
        for result in results
        if result.status == KIND_PASSED
        and not all(
            is_passing(part.same_day_only, parameters)
            for part in (result.practice, result.mock)
        )
    ]


def _describe_hops(hops: HopResult) -> list[str]:
    unknown = "정하지 못함(사건이 모자라거나, 한 칸의 차이도 우연일 수 있음)"
    decay = unknown if hops.decay is None else hops.decay
    return [
        f"hop_decay: 한 칸 {_describe_gap(hops.one_hop)}, 두 칸 "
        f"{_describe_gap(hops.two_hops)} → {decay}"
    ]


def _describe_gap(summary: GapSummary) -> str:
    gap = "모름" if summary.gap is None else f"{summary.gap:.1f}점"
    return f"{gap}({summary.count}건)"


def _describe_trial(trial: ValueTrial) -> str:
    practice, mock = trial.practice, trial.mock
    tried = ", ".join(
        f"{value}: {hits:.1f}/{mock.hits[value]:.1f}"
        for value, hits in practice.hits.items()
    )
    unknown = "정하지 못함(사건이 모자람)"
    chosen = unknown if trial.chosen is None else trial.chosen
    return (
        f"{trial.name}: 맞힌 수(연습 {practice.event_count}건"
        f"/모의고사 {mock.event_count}건) {tried} → {chosen}"
    )


def _describe_contest(
    period: Period, contest: ContestResult, outside: OutsideContest | None
) -> list[str]:
    lines = [
        f"겨루기({period.name} {contest.event_count}건, 사건마다 "
        f"{contest.pick_count}곳씩): {_list_hits(contest.hits)}"
    ]
    if outside is None:
        return [*lines, f"  {OUTSIDE}: {NOT_DONE}"]
    result = outside.result
    lines.append(
        f"  {OUTSIDE}({outside.model}, {outside.trained_until}까지 배움)와 "
        f"같은 {result.event_count}건: {_list_hits(result.hits)}"
    )
    if outside.gap is not None:
        lines.append(
            "  졌다. 그쪽이 고른 회사를 관계처럼 재면 "
            f"{_describe_gap(outside.gap)}"
        )
    return lines


def _list_hits(hits: Mapping[str, float]) -> str:
    names = (RANDOM, EQUAL, OUTSIDE, OURS)
    return ", ".join(
        f"{name} {hits[name]:.1f}개" for name in names if name in hits
    )


def _describe_choice(study: Study, parameters: Parameters) -> list[str]:
    needed = parameters.benchmark_event_count
    if study.contest.event_count < needed:
        return [f"  {needed}번을 채우지 못해 새 값을 내지 않는다."]
    if study.contest.is_ours_ahead():
        return ["  똑같은 값을 이겼다. 고른 값을 낸다."]
    return ["  똑같은 값을 이기지 못했다. 고른 값을 버리고 똑같은 값을 낸다."]


def _describe_limits(limits: Sequence[str]) -> list[str]:
    return ["명세와 다른 점과 한계", *(f"  - {limit}" for limit in limits)]
