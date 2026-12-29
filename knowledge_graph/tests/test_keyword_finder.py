import pytest

from knowledge_graph.supply.errors import SupplyError
from knowledge_graph.supply.keyword_finder import (
    KEYWORD_PATH,
    find_keywords,
    read_keyword_rules,
)

RULES = read_keyword_rules(KEYWORD_PATH)


def _write(tmp_path, text, encoding="utf-8"):
    path = tmp_path / "keywords.tsv"
    path.write_text(text, encoding=encoding)
    return path


# 모두 실제 공시에 적힌 말이다.
@pytest.mark.parametrize("content, expected", [
    ("반도체 제조 장비", ("반도체 제조장비",)),
    ("반도체제조장비(네오콘)", ("반도체 제조장비",)),
    ("반도체 검사장비 (HBM4 WAFER TESTER)", ("반도체 검사장비", "HBM")),
    ("Wafer Inspection System 공급계약", ("반도체 검사장비",)),
    ("[수출] 사우디 MSAM-Ⅱ MFR 수출사업_하모니필터2외 9건계약",
     ("다기능레이다", "유도무기")),
    ("SA-MSAM 사업 다기능레이더 분야 양산", ("다기능레이다", "유도무기")),
    ("K21 장갑차 4차 양산 물품공급 계약", ("전차·장갑차",)),
    ("군위성통신체계 현존전력성능극대화 사업", ("위성",)),
    ("잠수함 전투체계", ("함정 전투체계",)),
    ("신한울원자력발전소 3,4호기 원자로계통 설계용역",
     ("원자력발전소",)),
])
def test_v64_finds_keywords_written_in_disclosure(content, expected):
    assert find_keywords(content, RULES) == expected


@pytest.mark.parametrize("content", [
    "(광양 양극재 5단계)EIC설비",
    "자동차선 장기대선계약",
    "전기차량 냉각수 밸브 공급",
    "KCTC 과학화 전투훈련체계 경미한 성능개량 물품공급",
    "무인전투차량 자율주행 고도화를 위한 VILS 공급",
    "[P4 Ph2(하동)] 그린동 변전소 및 복합동, 대기방지, UPW 마감공사",
    "[위성통신]JTDLS(완성형)체계종합시제 LINK-22 Devices 외",
    "PROCESS ROBOT",
    "공사수주",
    "",
])
def test_v64_does_not_force_a_keyword(content):
    assert find_keywords(content, RULES) == ()


def test_v64_code_does_not_match_longer_code(tmp_path):
    rules = read_keyword_rules(_write(tmp_path, "전차\tK2\n"))
    assert find_keywords("k2 부품", rules) == ("전차",)
    assert find_keywords("폴란드K2전차", rules) == ("전차",)
    for content in ("K21 부품", "AK2", "K2GF"):
        assert find_keywords(content, rules) == ()


def test_v64_roman_number_is_same_as_letters(tmp_path):
    rules = read_keyword_rules(_write(tmp_path, "가\t철매-II\n"))
    assert find_keywords("철매-Ⅱ 성능개량", rules) == ("가",)
    assert find_keywords("철매-Ⅲ 성능개량", rules) == ()


def test_v64_special_letters_are_plain_words(tmp_path):
    rules = read_keyword_rules(_write(tmp_path, "가\tA.B (C)\n"))
    assert find_keywords("a.b(c)", rules) == ("가",)
    assert find_keywords("AXB (C)", rules) == ()


def test_v64_same_keyword_is_given_once(tmp_path):
    rules = read_keyword_rules(
        _write(tmp_path, "# 설명\n\n나\t둘\n가\t하나\n가\t셋\n", "utf-8-sig")
    )
    assert find_keywords("하나 둘 셋", rules) == ("나", "가")


@pytest.mark.parametrize("text, message", [
    ("가 하나\n", "keywords.tsv:1"),
    ("가\t\n", "keywords.tsv:1"),
    ("가\t하나\n나\t하나\n", "keywords.tsv:2: expected new words"),
])
def test_v64_wrong_line_is_an_error(tmp_path, text, message):
    with pytest.raises(SupplyError, match=message):
        read_keyword_rules(_write(tmp_path, text))
