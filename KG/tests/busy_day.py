"""하루 동안 온갖 일이 다 있는 날을 실시간 순서로 만든다.

정정, 해지, 합치기, 떼기, 베낀 기사, 끊긴 뉴스가 모두 들어 있다. 회사와 글은
모두 지어낸 것이다.
"""

from collections.abc import Iterator

from kit import (
    CONTRACT_TITLE,
    CORRECTION_TITLE,
    OPENED_AT,
    SOURCE,
    TERMINATION_TITLE,
    BuildKit,
    create_contract_fields,
)
from known_answers import list_known_moments
from scripted_reader import create_event

from knowledge_graph.clock import now
from knowledge_graph.moments import (
    HOUR,
    SECOND,
    find_day,
    find_day_start,
)
from knowledge_graph.parameters import Parameters
from knowledge_graph.source_rows import ThemeMember
from knowledge_graph.sources.source_store import save_theme_members

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

STEP_SECONDS = 600
FACTORY_TITLE = "가상기계, 가상도시에 새 공장 짓는다"
FACTORY_BODY = "가상기계는 500억 원을 들여 새 공장을 짓는다고 밝혔다."
RUMOR_TITLE = "가상화학, 새 소재 개발 성공"
RUMOR_BODY = "가상화학의 주가가 오늘 5% 올랐다. 까닭은 알려지지 않았다."
SUPPLY_TITLE = "가상건설, 가상항공에 격납고 짓기로"
SUPPLY_BODY = "가상건설은 가상항공과 30억 원 규모의 공급 계약을 맺었다."


def run_busy_day(kit: BuildKit) -> Iterator[int]:
    """한 가지 일을 넣을 때마다, 그것을 안 시각을 준다."""
    steps = (
        _receive_themes,
        _receive_contract,
        _receive_factory_title,
        _receive_factory_body,
        _receive_factory_copy,
        _receive_rumor_title,
        _receive_rumor_body,
        _receive_supply_article,
        _receive_supply_disclosure,
        _receive_correction,
        _pass_evening,
        _receive_smaller_themes,
        _receive_termination,
    )
    for step in steps:
        step(kit)
        kit.run()
        yield list_known_moments(kit.graph)[-1]
        kit.clock.skip(STEP_SECONDS)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


_NIGHT_SECONDS = 12 * HOUR // SECOND


def _receive_themes(kit: BuildKit) -> None:
    _save_themes(kit, ("990010", "990030", "990040"))


def _receive_contract(kit: BuildKit) -> None:
    kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields())


def _receive_factory_title(kit: BuildKit) -> None:
    for read_from, evidence in (
        ("title", FACTORY_TITLE),
        ("body", FACTORY_BODY),
    ):
        event = create_event(
            evidence, companies=["가상기계"], kind="투자·증설"
        )
        kit.reader.set_events(FACTORY_TITLE, [event], read_from)
    kit.receive_article(FACTORY_TITLE)


def _receive_factory_body(kit: BuildKit) -> None:
    kit.receive_body(_find_article(kit, FACTORY_TITLE), FACTORY_BODY)


def _receive_factory_copy(kit: BuildKit) -> None:
    """다른 신문이 그대로 베꼈다."""
    kit.receive_article(f"{FACTORY_TITLE}…", FACTORY_BODY)


def _receive_rumor_title(kit: BuildKit) -> None:
    event = create_event(
        RUMOR_TITLE, companies=["가상화학"], kind="제품·기술"
    )
    kit.reader.set_events(RUMOR_TITLE, [event], "title")
    kit.reader.set_skip(RUMOR_TITLE, "주가 이야기만 있는 기사", "body")
    kit.receive_article(RUMOR_TITLE)


def _receive_rumor_body(kit: BuildKit) -> None:
    """본문을 보니 주가 이야기뿐이라 사건을 뗀다."""
    kit.receive_body(_find_article(kit, RUMOR_TITLE), RUMOR_BODY)


def _receive_supply_article(kit: BuildKit) -> None:
    event = create_event(
        SUPPLY_BODY,
        companies=["가상건설"],
        mentioned=["가상항공"],
        amount=3_000_000_000,
    )
    kit.reader.set_events(SUPPLY_TITLE, [event])
    kit.reader.set_same("30억 원 규모", "계약금액(원): 3,000,000,000")
    kit.receive_article(SUPPLY_TITLE, SUPPLY_BODY)


def _receive_supply_disclosure(kit: BuildKit) -> None:
    """기사가 먼저 만든 사건이 공시의 사건으로 합쳐진다."""
    fields = create_contract_fields("3,000,000,000", "가상항공")
    kit.receive_disclosure(CONTRACT_TITLE, fields, code="990060")


def _receive_correction(kit: BuildKit) -> None:
    today = str(find_day(now()))
    changes = {"정정관련 공시서류제출일": today}
    fields = create_contract_fields("5,000,000,000", "가상전자", **changes)
    kit.receive_disclosure(CORRECTION_TITLE, fields)


def _pass_evening(kit: BuildKit) -> None:
    """하루에 한 번 하는 일을 할 때가 됐다."""
    hour = Parameters().daily_work_hour
    kit.clock.set(find_day_start(find_day(now())) + hour * HOUR + SECOND)


def _receive_smaller_themes(kit: BuildKit) -> None:
    """이튿날 아침의 목록에서 한 회사가 빠졌다."""
    kit.clock.skip(_NIGHT_SECONDS)
    _save_themes(kit, ("990010", "990030"))


def _receive_termination(kit: BuildKit) -> None:
    contracted_on = find_day(OPENED_AT)
    fields = {
        "판매ㆍ공급계약 내용": "가상 부품 공급",
        "해지금액(원)": "5,000,000,000",
        "계약상대방": "가상전자",
        "해지일자": str(find_day(now())),
        "관련공시": f"{contracted_on} {CONTRACT_TITLE}",
    }
    kit.receive_disclosure(TERMINATION_TITLE, fields)


def _save_themes(kit: BuildKit, codes: tuple[str, ...]) -> None:
    moment = now()
    members = [
        ThemeMember(
            day=find_day(moment),
            theme_code="T1",
            theme_name="가상부품",
            stock=code,
            source=SOURCE,
            received_at=moment + i * SECOND // 1_000,
        )
        for i, code in enumerate(codes)
    ]
    save_theme_members(kit.connection, members)


def _find_article(kit: BuildKit, title: str) -> int:
    return kit.fetch_value(
        "SELECT id FROM 원본.articles WHERE title = %s", title
    )
