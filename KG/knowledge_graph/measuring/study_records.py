"""잰 것을 `지식.experiments`에 적을 모양으로 바꾼다(명세 7.7, 8.2).

떨어진 것도, 사건이 하나도 없던 것도 적는다. 어떤 자료와 기준과 방법으로
쟀는지, 무엇이 명세와 어긋나는지를 줄마다 함께 적는다.
"""

from collections.abc import Mapping, Sequence
from dataclasses import asdict
from typing import Any

from knowledge_graph.measuring.contest import OUTSIDE, ContestResult
from knowledge_graph.measuring.contest_runner import (
    MAX_HOPS,
    SUPPLY_SCALE,
    SUPPLY_UNKNOWN,
    OutsideContest,
)
from knowledge_graph.measuring.kind_result import PeriodResult
from knowledge_graph.measuring.materials import Materials
from knowledge_graph.measuring.periods import PRACTICE, Period
from knowledge_graph.measuring.relation_gap import GapSummary
from knowledge_graph.measuring.study import Study
from knowledge_graph.measuring.value_trials import PeriodTrial, ValueTrial
from knowledge_graph.parameters import MEASURING_NAMES, Parameters
from knowledge_graph.storage.experiment_rows import Experiment

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

MADE_UP = "지어낸 자료"
REAL = "진짜 자료"

WHAT_SPLIT = "기간 나누기"
WHAT_KIND = "관계의 쓸모"
WHAT_HOPS = "한 칸과 두 칸"
WHAT_SCALE = "공급 굵기의 기준"
WHAT_MAX_HOPS = "몇 칸까지 따라갈까"
WHAT_UNKNOWN = "금액을 모르는 공급의 굵기"
WHAT_CONTEST = "겨루기"
WHAT_OUTSIDE = "GPT와 겨루기"
WHAT_PROPOSAL = "제안"

NOT_DONE = "하지 않음. 답 파일이 없거나, 배운 뒤에 나온 사건의 답이 없음"
# 누구를 세고 하루를 어디서 가르는지(명세 7.7). 코드에서 바꾸면 올린다.
COUNTING_RULE_NO = 2
METHOD = (
    "사건(공시를 내고 크게 움직인 회사와 그날)마다 이어진 회사들의 평균에서 "
    "비슷한 회사들의 비율을 뺀 값 하나를 낸다. 낮게, 높게 잡은 값은 그 값들의 "
    "평균에서 표준오차의 confidence_width배를 빼고 더한 것이다. 표준오차는 "
    "사건마다 따로 잰 것과 같은 날 사건끼리 묶어 잰 것 가운데 큰 쪽이다. "
    "그날 자기 소식이 있던 회사는 이어진 쪽과 비슷한 쪽에서 모두 빼고, 같은 "
    "사건의 상대방은 same_event로 따로 센다. 정정은 새 사건이 아니다. 하루는 "
    "15:30에서 가른다. 하루 봉의 종가에 저녁 거래가 든 종목은 20:00에서 "
    "가른다. 2025-03-04부터는 일부이고 2026-09-14부터는 모두다. 회사마다 그 공시가 종가에 처음 들어가는 날을 "
    "재고, 같은 날에 잰 회사끼리 견준다. old는 예전 기준이다. 늘 15:30에서 가르고, 정정도 사건으로 세고, 자기 소식이 있던 "
    "회사를 이어진 쪽에서만 뺀다"
)
LIMITS = (
    "시가총액은 지금의 상장 주식 수에 전날 종가를 곱했다. 그날의 주식 수가 "
    "아니다",
    "주식 수를 모르는 회사는 짐작하지 않고 뺐다",
    "지금 목록에 있는 회사만 들어 있다. 그 사이에 상장이 없어진 회사는 없다",
    "자기 소식은 받아 둔 공시와 기사에 있는 것만 안다",
    "2016년 7월까지는 정규장이 15:00에 끝났는데 15:30에서 갈랐다",
)


def describe_conditions(materials: Materials) -> dict[str, Any]:
    """모든 줄에 똑같이 적는 것."""
    return {
        "data": MADE_UP if materials.is_made_up else REAL,
        "criteria": find_criteria(materials.parameters),
        "method": METHOD,
        "limits": list(LIMITS),
    }


def find_criteria(parameters: Parameters) -> dict[str, float]:
    """재는 기준(명세 13.3). 바뀌었으면 앞의 결과를 쓰지 않는다."""
    values = {name: getattr(parameters, name) for name in MEASURING_NAMES}
    return {**values, "counting_rule_no": COUNTING_RULE_NO}


def create_study_experiments(
    materials: Materials, study: Study
) -> list[Experiment]:
    """마지막 줄이 제안이다."""
    conditions = describe_conditions(materials)
    return [
        *create_kind_experiments(
            conditions,
            {
                result.kind: (result.practice, result.mock)
                for result in study.results
            },
        ),
        _create_hop_experiment(conditions, study),
        *(
            _create_trial_experiment(conditions, trial, part)
            for trial in study.trials
            for part in (trial.practice, trial.mock)
        ),
        *create_contest_experiments(
            conditions,
            study.plan.mock,
            study.learned,
            study.contest,
            study.outside,
        ),
        _create_proposal(conditions, study),
    ]


def create_kind_experiments(
    conditions: Mapping[str, Any],
    results: Mapping[str, Sequence[PeriodResult]],
) -> list[Experiment]:
    """종류와 구간마다 한 줄."""
    return [
        Experiment(
            what=WHAT_KIND,
            period=part.period.name,
            values={
                **conditions,
                "kind": kind,
                **_describe_period(part.period),
            },
            result={
                "same_day": _describe_summary(part.same_day),
                "next_day": _describe_summary(part.next_day),
                "same_day_only": _describe_summary(part.same_day_only),
                "next_day_only": _describe_summary(part.next_day_only),
                "same_day_same_event": _describe_summary(
                    part.same_day_same_event
                ),
                "next_day_same_event": _describe_summary(
                    part.next_day_same_event
                ),
                "old_same_day": _describe_summary(part.old_same_day),
                "old_next_day": _describe_summary(part.old_next_day),
            },
            count=part.same_day.count,
        )
        for kind, parts in results.items()
        for part in parts
    ]


def create_contest_experiments(
    conditions: Mapping[str, Any],
    period: Period,
    learned: Mapping[str, Any],
    contest: ContestResult,
    outside: OutsideContest | None,
) -> list[Experiment]:
    """셋의 겨루기 한 줄. 바깥 AI와도 겨뤘으면 그 사건만으로 한 줄 더."""
    values = {**conditions, "learned": learned, **_describe_period(period)}
    not_done = {OUTSIDE: NOT_DONE} if outside is None else {}
    ours = Experiment(
        what=WHAT_CONTEST,
        period=period.name,
        values=values,
        result={**_describe_contest(contest), "not_done": not_done},
        count=contest.event_count,
    )
    if outside is None:
        return [ours]
    gap = outside.gap
    asked = Experiment(
        what=WHAT_OUTSIDE,
        period=period.name,
        values={
            **values,
            "model": outside.model,
            "trained_until": outside.trained_until.isoformat(),
        },
        result={
            **_describe_contest(outside.result),
            "outside_gap": None if gap is None else _describe_summary(gap),
        },
        count=outside.result.event_count,
    )
    return [ours, asked]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_DIGITS = 4
_TRIAL_TITLES = {
    SUPPLY_SCALE: WHAT_SCALE,
    MAX_HOPS: WHAT_MAX_HOPS,
    SUPPLY_UNKNOWN: WHAT_UNKNOWN,
}


def _describe_period(period: Period) -> dict[str, str]:
    return {
        "first_day": period.first_day.isoformat(),
        "last_day": period.last_day.isoformat(),
    }


def _describe_contest(contest: ContestResult) -> dict[str, Any]:
    return {"pick_count": contest.pick_count, "hits": contest.hits}


def _describe_summary(summary: GapSummary) -> dict[str, float | None]:
    return {
        name: None if value is None else round(value, _DIGITS)
        for name, value in asdict(summary).items()
    }


def _create_hop_experiment(
    conditions: Mapping[str, Any], study: Study
) -> Experiment:
    hops = study.hops
    return Experiment(
        what=WHAT_HOPS,
        period=PRACTICE,
        values={**conditions, **_describe_period(study.plan.practice)},
        result={
            "one_hop": _describe_summary(hops.one_hop),
            "two_hops": _describe_summary(hops.two_hops),
            "hop_decay": hops.decay,
        },
        count=min(hops.one_hop.count, hops.two_hops.count),
    )


def _create_trial_experiment(
    conditions: Mapping[str, Any], trial: ValueTrial, part: PeriodTrial
) -> Experiment:
    """JSON의 열쇠는 글자라서 해 본 값을 글자로 적는다."""
    return Experiment(
        what=_TRIAL_TITLES[trial.name],
        period=part.period.name,
        values={
            **conditions,
            "tried": list(part.hits),
            "now": trial.now,
            "others": trial.others,
            **_describe_period(part.period),
        },
        result={
            "hits": {str(value): hits for value, hits in part.hits.items()}
        },
        count=part.event_count,
    )


def _create_proposal(
    conditions: Mapping[str, Any], study: Study
) -> Experiment:
    """`statuses`와 `values`가 승인하면 바뀔 것이다. 비어 있을 수 있다."""
    proposal = study.proposal
    return Experiment(
        what=WHAT_PROPOSAL,
        period=study.plan.mock.name,
        values={
            **conditions,
            "statuses": [asdict(status) for status in proposal.statuses],
            "values": proposal.values,
        },
        result={
            "judged": {item.kind: item.status for item in study.results},
            "skipped": study.plan.skipped,
            "is_ours_ahead": study.contest.is_ours_ahead(),
        },
        count=study.contest.event_count,
    )
