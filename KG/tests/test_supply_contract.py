"""공급계약 공시에서 만든 관계 (검증 2, 28)."""

from collections.abc import Mapping
from datetime import date

import pytest
from kit import (
    CONTRACT_TITLE,
    CORRECTION_TITLE,
    OPENED_AT,
    TERMINATION_TITLE,
    BuildKit,
    create_contract_fields,
)
from made_graph import MadeLine, create_graph

from knowledge_graph.disclosures.supply_contract import (
    calculate_strength,
    calculate_yearly_amount,
    parse_contract,
)
from knowledge_graph.graph.line_table import LineTable
from knowledge_graph.graph.relation_lookup import (
    find_customers,
    find_supply_rows,
)
from knowledge_graph.kinds import SUPPLY
from knowledge_graph.moments import find_day_start
from knowledge_graph.parameters import Parameters
from knowledge_graph.source_rows import Disclosure
from knowledge_graph.storage.source_reader import read_disclosures

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

SCALE = Parameters().supply_strength_scale
UNKNOWN_STRENGTH = Parameters().supply_unknown_strength
# 명세 7.2의 예: 300억 원 계약, 파는 회사 매출 1,000억, 사는 회사 매출 60조
AMOUNT = 30_000_000_000
SELLER_REVENUE = 100_000_000_000
BUYER_REVENUE = 60_000_000_000_000


def test_v28_five_year_contract_is_a_fifth_of_one_year() -> None:
    """굵기가 1을 넘지 않게 파는 회사의 매출을 세 배로 잡는다."""
    revenue = SELLER_REVENUE * 3
    one_year = _find_strength("2027-05-31", revenue)
    five_years = _find_strength("2031-05-31", revenue)
    assert one_year == pytest.approx(1 / 3)
    assert five_years == pytest.approx(one_year / 5)


def test_v28_matches_example_of_spec() -> None:
    assert _find_strength("2027-05-31", SELLER_REVENUE) == 1.0
    to_buyer = _find_strength("2027-05-31", BUYER_REVENUE)
    assert to_buyer == pytest.approx(0.002, abs=0.0005)
    assert to_buyer < Parameters().min_path_score
    five_years = _find_strength("2031-05-31", SELLER_REVENUE)
    assert five_years == pytest.approx(0.2)


def test_v28_contract_under_a_year_keeps_its_amount() -> None:
    short = _find_strength("2026-08-31", SELLER_REVENUE * 3)
    assert short == pytest.approx(1 / 3)


@pytest.mark.parametrize(
    ("missing", "years"),
    [((), 1), (("시작일",), 2), (("시작일", "계약(수주)일자"), 3)],
)
def test_v28_counts_from_first_written_day(
    missing: tuple[str, ...], years: int
) -> None:
    """시작일, 계약한 날, 공시한 날의 차례로 센다."""
    fields = {
        "계약금액(원)": f"{AMOUNT:,}",
        "시작일": "2028-06-01",
        "계약(수주)일자": "2027-06-01",
        "종료일": "2029-05-31",
    }
    kept = {name: fields[name] for name in fields if name not in missing}
    terms = parse_contract(_create_disclosure(kept))
    assert calculate_yearly_amount(terms) == pytest.approx(AMOUNT / years)


def test_v28_first_revenue_is_the_seller() -> None:
    terms = parse_contract(_create_disclosure(_create_two_revenues()))
    assert terms.seller_revenue == SELLER_REVENUE
    assert terms.buyer_revenue == BUYER_REVENUE


def test_reads_form_of_main_market() -> None:
    """유가증권시장의 서식은 항목의 이름이 다르고 앞에 번호가 붙는다."""
    terms = parse_contract(
        _create_disclosure(
            {
                "1. 판매ㆍ공급계약 구분": "공사수주",
                "- 체결계약명": "가상 공장 짓기",
                "확정 계약금액": "1,000",
                "조건부 계약금액": "500",
                "계약금액 총액(원)": "1,500",
                "3. 계약상대": "가상전자(주)",
                "시작일": "2026-06-01",
                "종료일": "2027-05-31",
                "7. 계약(수주)일": "2026-05-29",
                "※ 관련공시": "2026-04-01 수주공시",
            }
        )
    )
    assert terms.content == "가상 공장 짓기"
    assert terms.buyer_text == "가상전자(주)"
    assert terms.amount == 1_500
    assert terms.contracted_on == date(2026, 5, 29)
    assert terms.related_days == (date(2026, 4, 1),)


def test_reads_amount_of_termination_and_drops_fraction() -> None:
    fields = {"계약금액(원)": "-", "해지금액(원)": "1,234,567.89"}
    assert parse_contract(_create_disclosure(fields)).amount == 1_234_567


def test_v28_strength_follows_side_of_receiver(kit: BuildKit) -> None:
    """사는 회사의 소식은 파는 회사의 매출로, 그 반대는 반대로 나눈다."""
    fields = create_contract_fields(f"{AMOUNT:,}", **_create_two_revenues())
    kit.receive_disclosure(CONTRACT_TITLE, fields)
    kit.run()
    query = "SELECT strength, strength_back FROM 지식.relations"
    [(to_buyer, to_seller)] = kit.fetch_rows(query)
    assert float(to_seller) == 1.0
    expected = AMOUNT / BUYER_REVENUE / SCALE
    assert float(to_buyer) == pytest.approx(expected)


def test_v28_unwritten_revenue_is_not_zero() -> None:
    """매출을 모르는 관계가 0점이 되지 않는다."""
    assert calculate_strength(AMOUNT, None, SCALE) is None
    assert calculate_strength(None, SELLER_REVENUE, SCALE) is None
    line = MadeLine(SUPPLY, 0, 1, float("nan"))
    assert _find_line_value([line], 0) == pytest.approx(UNKNOWN_STRENGTH)


def test_v28_contracts_of_one_pair_add_up() -> None:
    first = MadeLine(SUPPLY, 0, 1, 0.2, back=0.7)
    second = MadeLine(SUPPLY, 0, 1, 0.3, back=0.6)
    assert _find_line_value([first, second], 0) == pytest.approx(0.5)
    assert _find_line_value([first, second], 1) == 1.0


def test_contract_lives_until_end_of_last_day(kit: BuildKit) -> None:
    kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields())
    kit.run()
    seller, buyer = kit.find_place("가상소재"), kit.find_place("가상전자")
    day_after = find_day_start(date(2027, 6, 1))
    assert find_customers(kit.graph, seller, day_after - 1) == [buyer]
    assert find_customers(kit.graph, seller, day_after) == []


def test_customer_stays_while_one_contract_is_left(kit: BuildKit) -> None:
    for end in ("2026-12-31", "2027-12-31"):
        fields = create_contract_fields(**{"종료일": end})
        kit.receive_disclosure(CONTRACT_TITLE, fields)
        kit.run()
    seller, buyer = kit.find_place("가상소재"), kit.find_place("가상전자")
    between = find_day_start(date(2027, 3, 1))
    assert len(find_supply_rows(kit.graph, seller, OPENED_AT) or ()) == 0
    assert find_customers(kit.graph, seller, between) == [buyer]
    assert len(find_supply_rows(kit.graph, seller, between) or ()) == 1


@pytest.mark.parametrize(
    ("changes", "what"),
    [
        ({"종료일": "-"}, "종료일 없음"),
        ({"계약상대방": "비밀 유지로 밝히지 않음"}, "이름"),
        ({"계약상대방": "목록에 없는 상사"}, "이름"),
        ({"계약상대방": "가상전자(베트남)"}, "이름"),
        ({"계약상대방": "가상전자 베트남 법인"}, "이름"),
        ({"계약상대방": "가상전자, 목록에 없는 상사"}, "이름"),
        ({"계약상대방": "주식회사 가상소재"}, "이름"),
    ],
)
def test_contract_that_can_not_be_linked_goes_to_people(
    kit: BuildKit, changes: dict[str, str], what: str
) -> None:
    """사건은 만들고, 관계는 짐작해서 잇지 않는다."""
    fields = create_contract_fields(**changes)
    kit.receive_disclosure(CONTRACT_TITLE, fields)
    kit.run()
    assert kit.fetch_value("SELECT count(*) FROM 지식.events") == 1
    assert kit.fetch_value("SELECT count(*) FROM 지식.relations") == 0
    assert kit.fetch_rows("SELECT what FROM 지식.unresolved") == [(what,)]


def test_contract_with_several_buyers_links_each(kit: BuildKit) -> None:
    """저마다 얼마인지는 알 수 없어서 굵기는 모른다."""
    fields = create_contract_fields(buyer="가상전자, (주)가상항공")
    kit.receive_disclosure(CONTRACT_TITLE, fields)
    kit.run()
    query = "SELECT strength, strength_back FROM 지식.relations"
    assert kit.fetch_rows(query) == [(None, None)] * 2


@pytest.mark.parametrize(
    "buyer", ["가상전자 외 2곳", "가상전자, (주)목록에없는상사"]
)
def test_v28_share_of_listed_buyer_is_unknown(
    kit: BuildKit, buyer: str
) -> None:
    """이은 회사가 하나여도 함께 산 곳이 있으면 굵기를 모른다."""
    kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields(buyer=buyer))
    kit.run()
    query = "SELECT strength, strength_back FROM 지식.relations"
    assert kit.fetch_rows(query) == [(None, None)]


def test_contract_of_subsidiary_is_told_in_evidence(kit: BuildKit) -> None:
    title = f"{CONTRACT_TITLE}(자회사의 주요경영사항)"
    kit.receive_disclosure(title, create_contract_fields())
    kit.run()
    evidence = kit.fetch_value("SELECT evidence FROM 지식.relations")
    assert evidence.startswith("자회사가 맺은 계약")


def test_v2_correction_to_other_buyer_moves_relation(kit: BuildKit) -> None:
    kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields())
    kit.run()
    before = kit.graph.relations["known_at"][-1]
    _receive_correction(kit, buyer="가상항공")
    seller = kit.find_place("가상소재")
    old, new = kit.find_place("가상전자"), kit.find_place("가상항공")
    after = kit.graph.relations["known_at"][-1]
    assert find_customers(kit.graph, seller, int(before)) == [old]
    assert find_customers(kit.graph, seller, int(after)) == [new]


def test_v2_correction_never_revives_terminated_contract(
    kit: BuildKit,
) -> None:
    kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields())
    kit.run()
    _receive_termination(kit)
    _receive_correction(kit, amount="7,000,000,000")
    seller = kit.find_place("가상소재")
    last = int(kit.graph.relations["known_at"][-1])
    assert find_customers(kit.graph, seller, last) == []
    query = "SELECT status FROM 지식.relations ORDER BY seq"
    assert kit.fetch_rows(query) == [("active",), ("ended",)]


def test_v2_correction_of_unknown_contract_goes_to_people(
    kit: BuildKit,
) -> None:
    """같은 날의 계약이 하나뿐이어도 다른 계약이면 잇지 않는다."""
    fields = create_contract_fields(**{"계약(수주)일자": "2026-05-29"})
    kit.receive_disclosure(CONTRACT_TITLE, fields)
    kit.run()
    _receive_correction(kit, buyer="가상항공")
    assert kit.fetch_value("SELECT count(*) FROM 지식.relations") == 1
    assert kit.fetch_rows("SELECT what FROM 지식.unresolved") == [("정정",)]


def test_v2_correction_finds_closest_of_same_day(kit: BuildKit) -> None:
    """같은 날 맺은 계약이 둘이면 사는 회사와 내용까지 견준다."""
    for buyer in ("가상전자", "가상항공"):
        fields = create_contract_fields(buyer=buyer)
        kit.receive_disclosure(CONTRACT_TITLE, fields)
        kit.run()
    _receive_correction(kit, buyer="가상항공", **{"종료일": "2028-05-31"})
    query = "SELECT ends_at::date FROM 지식.relations ORDER BY seq DESC LIMIT 1"
    assert kit.fetch_value(query) == date(2028, 6, 1)
    assert kit.fetch_value("SELECT count(*) FROM 지식.unresolved") == 0
    assert _count_relations(kit) == 2


def test_v2_correction_compares_with_earlier_shapes(kit: BuildKit) -> None:
    """앞 정정이 틀리게 적은 것을 되돌리는 정정도 같은 계약이다."""
    kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields())
    kit.run()
    _receive_correction(kit, buyer="가상항공")
    days = {"계약(수주)일자": "2026-05-01"}
    _receive_correction(kit, buyer="(주)가상전자", **days)
    assert kit.fetch_value("SELECT count(*) FROM 지식.unresolved") == 0


def test_v2_correction_of_contract_before_our_data(kit: BuildKit) -> None:
    """첫 공시가 우리 자료보다 오래됐으면 정정부터 계약으로 쓴다."""
    old = {"정정관련 공시서류제출일": "2014-12-01"}
    for end in ("2027-05-31", "2027-12-31"):
        fields = create_contract_fields(**old, **{"종료일": end})
        kit.receive_disclosure(CORRECTION_TITLE, fields)
        kit.run()
    assert kit.fetch_value("SELECT count(*) FROM 지식.unresolved") == 0
    assert _count_relations(kit) == 1
    query = "SELECT ends_at::date FROM 지식.relations ORDER BY seq"
    ends = [row[0] for row in kit.fetch_rows(query)]
    assert ends == [date(2027, 6, 1), date(2028, 1, 1)]


def test_v2_termination_knows_other_writing_of_buyer(kit: BuildKit) -> None:
    kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields())
    kit.run()
    _receive_termination(kit, **{"계약상대방": "주식회사 가상 전자"})
    query = f"SELECT count(*) FROM 지식.relations {_ENDED}"
    assert kit.fetch_value(query) == 1


def test_v2_book_read_again_finds_same_contract(kit: BuildKit) -> None:
    """껐다 켜도 정정하기 전의 모습까지 기억한다."""
    kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields())
    kit.run()
    _receive_correction(kit, **{"종료일": "2028-05-31"})
    kit.restart()
    _receive_termination(kit)
    query = f"SELECT count(*) FROM 지식.relations {_ENDED}"
    assert kit.fetch_value(query) == 1


def test_disclosures_of_one_day_are_read_in_order(kit: BuildKit) -> None:
    """날짜만 알 때는 새 계약, 정정, 해지의 차례다."""
    titles = (TERMINATION_TITLE, CORRECTION_TITLE, CONTRACT_TITLE)
    for number, title in enumerate(titles):
        kit.connection.execute(
            "INSERT INTO 원본.disclosures (id, source, company_code, title, "
            "published_at, time_known, received_at, fields, link, live) "
            "VALUES (%s, 'sample', '990010', %s, '2026-05-01T00:00+09', "
            "false, now(), NULL, 'https://example.com', false)",
            [f"same-day-{number}", title],
        )
    read = [item.title for item in read_disclosures(kit.connection)]
    assert read == list(reversed(titles))


def test_v2_termination_finds_contract_by_end_day(kit: BuildKit) -> None:
    """같은 날 같은 회사와 맺은 계약이 둘이면 종료일로 가른다."""
    for end in ("2026-12-31", "2027-12-31"):
        fields = create_contract_fields(**{"종료일": end})
        kit.receive_disclosure(CONTRACT_TITLE, fields)
        kit.run()
    _receive_termination(kit, **{"종료일": "2027-12-31"})
    query = f"SELECT ends_at::date FROM 지식.relations {_ENDED}"
    assert kit.fetch_rows(query) == [(date(2028, 1, 1),)]


def test_v2_termination_that_fits_two_goes_to_people(kit: BuildKit) -> None:
    for _ in range(2):
        kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields())
        kit.run()
    _receive_termination(kit)
    query = f"SELECT count(*) FROM 지식.relations {_ENDED}"
    assert kit.fetch_value(query) == 0
    assert kit.fetch_rows("SELECT what FROM 지식.unresolved") == [("해지",)]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_ENDED = "WHERE status = 'ended'"


def _find_strength(ends_on: str, revenue: int) -> float | None:
    fields = create_contract_fields(f"{AMOUNT:,}", **{"종료일": ends_on})
    terms = parse_contract(_create_disclosure(fields))
    return calculate_strength(calculate_yearly_amount(terms), revenue, SCALE)


def _create_disclosure(fields: Mapping[str, str]) -> Disclosure:
    return Disclosure(
        id="made-up",
        source="sample",
        company_code="990010",
        title=CONTRACT_TITLE,
        published_at=OPENED_AT,
        received_at=OPENED_AT,
        fields=tuple(fields.items()),
        link=None,
        is_live=True,
    )


def _create_two_revenues() -> dict[str, str]:
    """진짜 표에서도 같은 항목이 두 번 나온다. 뒤의 것에는 줄표가 붙는다."""
    return {
        "최근 매출액(원)": f"{SELLER_REVENUE:,}",
        "- 최근 매출액(원)": f"{BUYER_REVENUE:,}",
    }


def _find_line_value(lines: list[MadeLine], company: int) -> float:
    """그 회사의 소식이 가장 강하게 가는 선의 값."""
    kind_value = Parameters().relation_kind_value[SUPPLY]
    table = LineTable(create_graph(lines), 1)
    table.find_partners(company)
    return float(table.values[company, 0]) / kind_value


def _count_relations(kit: BuildKit) -> int:
    return kit.fetch_value(
        "SELECT count(DISTINCT relation_id) FROM 지식.relations"
    )


def _receive_correction(kit: BuildKit, **changes: str) -> None:
    fields = create_contract_fields(**changes)
    fields["정정관련 공시서류제출일"] = "2026-06-01"
    kit.receive_disclosure(CORRECTION_TITLE, fields)
    kit.run()


def _receive_termination(kit: BuildKit, **changes: str) -> None:
    fields = {
        "판매ㆍ공급계약 내용": "가상 부품 공급",
        "해지금액(원)": "2,000,000,000",
        "계약상대방": "가상전자",
        "관련공시": f"2026-06-01 {CONTRACT_TITLE}",
        **changes,
    }
    kit.receive_disclosure(TERMINATION_TITLE, fields)
    kit.run()
