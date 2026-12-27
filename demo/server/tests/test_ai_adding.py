"""이미 있는 사는 규칙에 조건을 더하는 말: 지금 조건과 겹치거나 어긋나는 말을 뜻대로 옮기는지."""
from __future__ import annotations

import pytest
from test_ai_edits import MINE, TWO
from test_ai_rules import ENV, UP, ask

from app.alchemy import compile
from app.strategies import examples

LAST = f"\n            and kospi.{UP} > 0%"  # MINE 의 사는 조건 가운데 마지막 줄
AVERAGE = "sma(leader.volume[1], 20)"


def added(term: str) -> str:
    """MINE 의 사는 조건에 한 줄이 더해진 코드."""
    return MINE.replace(LAST, f"{LAST}\n            and {term}")


@pytest.mark.parametrize("said, held", [
    ("코스피가 떨어지면 사지 마", "코스피가 전날보다 오름"),
    ("코스피가 1% 떨어지면 사지 마", "코스피가 전날보다 오름"),
    ("코스피가 떨어지고 코스닥도 떨어지면 사지 마", "코스피가 전날보다 오름"),
    ("한미반도체가 최고가를 못 넘으면 사지 마", "직전 20봉 최고가를 넘어섬"),
])
def test_what_the_rule_already_keeps_is_not_loosened(said, held):
    """전에는 "떨어지면 사지 마"가 "오를 때만"을 "내리지 않을 때"로 느슨하게 바꾸었다."""
    reply = ask(said, MINE)
    assert reply.source is None and not reply.unsupported
    assert "지금도 " in reply.text and held in reply.text and "따로 더하지 않았어요" in reply.text


@pytest.mark.parametrize("said, line", [
    # 10분 안에 있었던 일은 지금도 그렇다는 뜻이 아니라서 새 줄로 더한다
    ("SK하이닉스가 1% 떨어지면 사지 마", f"leader.{UP} > -1%"),
    ("SK하이닉스 거래량이 2배가 안 되면 사지 마", f"leader.volume >= {AVERAGE} * 2"),
    ("SK하이닉스 거래량이 2배 미만이면 사지 마", f"leader.volume >= {AVERAGE} * 2"),
    ("코스닥이 떨어지면 사지 마", f"kosdaq.{UP} >= 0%"),
    ("코스피나 코스닥이 떨어지면 사지 마", f"kosdaq.{UP} >= 0%"),
    ("코스피 코스닥 둘 중 하나라도 떨어지면 사지 마", f"kosdaq.{UP} >= 0%"),
    ("조건이 맞아도 코스닥이 떨어지면 사지 마", f"kosdaq.{UP} >= 0%"),
    ("신호가 나와도 코스닥이 떨어지면 사지 마", f"kosdaq.{UP} >= 0%"),
    ("신호가 나왔는데 코스닥이 떨어지면 사지 마", f"kosdaq.{UP} >= 0%"),
    ("조건이 맞고 코스닥이 1% 오르면 사 줘", f"kosdaq.{UP} >= 1%"),
    # "안 되면"은 그 값보다 적을 때다
    ("RSI가 50이 안 되면 사지 마", "rsi(target.close, 14) >= 50"),
    ("RSI가 50이 안 될 때만 사 줘", "rsi(target.close, 14) < 50"),
    ("RSI가 30 이하가 아니면 사지 마", "rsi(target.close, 14) <= 30"),
    ("주가가 20만 원이 안 될 때만 사 줘", "target.close < 200000KRW"),
    ("9봉 RSI가 30 이하일 때만 사 줘", "rsi(target.close, 9) <= 30"),
    # 어느 하나만 맞아도 된다는 말
    ("SK하이닉스 거래량이 5배 넘거나 코스닥이 1% 오를 때만 사 줘",
     f"(leader.volume > {AVERAGE} * 5 or kosdaq.{UP} >= 1%)"),
    ("코스닥이 1% 오르거나 거래량이 2배일 때만 사 줘", f"(kosdaq.{UP} >= 1% or target.volume >= sma(target.volume[1], 20) * 2)"),
    # 때
    ("10시 이후일 때만 사 줘", 'between_time("10:00", "15:20")'),
    ("10시부터 11시 사이일 때만 사 줘", 'between_time("10:00", "11:00")'),
    ("오전일 때만 사 줘", 'between_time("09:00", "12:00")'),
    ("10시 전에는 사지 마", 'not between_time("09:00", "09:59")'),
    ("한미반도체는 10시 이후에만 사 줘", 'between_time("10:00", "15:20")'),
])
def test_a_new_line_is_added(said, line):
    reply = ask(said, MINE)
    assert reply.source == added(line) and not reply.unsupported and compile(reply.source, ENV).ok


@pytest.mark.parametrize("said, pairs", [
    ("코스피가 떨어질 때만 사 줘", [(f"kospi.{UP} > 0%", f"kospi.{UP} < 0%")]),
    ("코스피가 오르면 사지 마", [(f"kospi.{UP} > 0%", f"kospi.{UP} <= 0%")]),
    ("SK하이닉스가 1% 떨어질 때만 사 줘", [(f"leader.{UP} >= 3%", f"leader.{UP} <= -1%")]),
    ("코스피가 1% 이상 오르지 않으면 사지 마", [(f"kospi.{UP} > 0%", f"kospi.{UP} >= 1%")]),
    ("SK하이닉스가 5%도 못 오르면 사지 마", [(f"leader.{UP} >= 3%", f"leader.{UP} >= 5%")]),
    ("SK하이닉스 거래량이 5배가 안 되면 사지 마", [(f"leader.volume > {AVERAGE} * 3", f"leader.volume >= {AVERAGE} * 5")]),
    ("코스피가 오르거나 코스닥이 오를 때만 사 줘", [(f"kospi.{UP} > 0%", f"(kospi.{UP} > 0% or kosdaq.{UP} > 0%)")]),
    ("한미반도체가 20봉 최고가를 넘거나 5% 오를 때만 사 줘",
     [("crosses_above(target.close, highest(target.high[1], 20))",
       f"(crosses_above(target.close, highest(target.high[1], 20)) or target.{UP} >= 5%)")]),
    ("코스피와 코스닥이 1% 이상 오를 때만 사 줘",
     [(f"kospi.{UP} > 0%", f"kospi.{UP} >= 1%\n            and kosdaq.{UP} >= 1%")]),
])
def test_a_condition_that_cannot_stay_is_replaced(said, pairs):
    """함께 맞을 수 없는 조건을 쌓으면 아무것도 사지 않는 전략이 되고, "또는"을 새 줄로 더하면 뜻이 좁아진다."""
    want = MINE
    for old, new in pairs:
        want = want.replace(old, new)
    reply = ask(said, MINE)
    assert reply.source == want and "조건을 바꿨어요" in reply.text and not reply.unsupported


@pytest.mark.parametrize("said, why", [
    ("코스피가 1% 오르거나 외국인이 살 때만 사 줘", "투자자별 매매 동향은 모으지 않아서"),
    ("코스피가 떨어지고 외국인이 팔면 사지 마", "투자자별 매매 동향은 모으지 않아서"),
    ("주가가 20만 원이 5주 사 줘", "값이 어떻게 될 때인지"),
    ("거래량 조건이 맞으면 사 줘", "거래량"),
    ("조건이 맞거나 코스닥이 오르면 사 줘", "‘또는’으로 잇지는 못해요"),
    ("칠한 곳에서 코스피가 오르면 10주 사 줘", "조건을 모두 한 문장으로"),
    ("조건이 맞은 뒤 10분 안에 2% 오르면 알려 줘", "앞의 조건까지 한 문장으로"),
    ("조건이 두 개 이상 맞으면 사 줘", "조건 가운데 몇 개만"),
    ("조건이 안 맞으면 팔아 줘", "조건이 맞지 않는 때"),
    ("현대차가 떨어지면 기아는 사지 마", "기아를 사지 않아서"),
])
def test_half_of_what_was_said_is_not_added(said, why):
    reply = ask(said, MINE)
    assert reply.source is None and why in " ".join(reply.unsupported)


@pytest.mark.parametrize("said, line", [
    ("코스닥이 1% 오를 때만 20주 사 줘", f"kosdaq.{UP} >= 1%"),
    ("조건이 맞고 코스닥이 1% 오르면 20주 사 줘", f"kosdaq.{UP} >= 1%"),
    ("코스닥이 1% 오를 때만 한미반도체를 20주 사 줘", f"kosdaq.{UP} >= 1%"),
    ("SK하이닉스가 양봉일 때만 20주 사 줘", "leader.close > leader.open"),
    ("10시 이후에만 20주 사 줘", 'between_time("10:00", "15:20")'),
])
def test_a_limit_can_come_with_a_new_size(said, line):
    """전에는 "…일 때만 20주"를 새 규칙으로 보고 물었다. "지금 전략에 더하기"를 고르면 조건이 넓어졌다."""
    reply = ask(said, MINE)
    assert reply.source == added(line).replace("10shares", "20shares") and not reply.unsupported


def test_a_new_rule_for_the_same_stock_is_asked_with_three_ways():
    [question] = ask("코스닥이 1% 오르면 10주 사 줘", MINE).questions
    both, apart, fresh = (ask(option["message"], MINE).source for option in question["options"])
    assert both == added(f"kosdaq.{UP} >= 1%")
    assert f"entry2 = kosdaq.{UP} >= 1%" in apart and "if (entry or entry2) and not holding(target)" in apart
    assert "SK하이닉스" not in fresh and f"kosdaq.{UP} >= 1%" in fresh


@pytest.mark.parametrize("said, source", [("코스닥이 1% 오르면 20주 사 줘", MINE), ("코스닥이 1% 오르면 10주 사 줘", TWO)])
def test_a_way_that_cannot_work_is_not_offered(said, source):
    """한 종목은 한 가지 양으로만 살 수 있어서, 양이 다르면 "이때도 따로 사기"는 고를 수 없다."""
    [question] = ask(said, source).questions
    assert [option["label"] for option in question["options"]] == ["지금 조건까지 모두 맞을 때 사기", "새 전략으로 다시 쓰기"]
    assert all(ask(option["message"], source).source for option in question["options"])


def test_the_answer_reads_the_new_condition_only():
    reply = ask("추가로 코스닥이 1% 오르면 10주 사 줘", MINE)
    assert reply.text == "이런 때에도 한미반도체를 10주 사도록 더했어요: 코스닥이 전날보다 1% 이상 오름." and not reply.unsupported


@pytest.mark.parametrize("said", ["조건이 맞고 코스닥이 1% 오르면 기아를 20주 사 줘", "추가로 조건이 맞고 코스닥이 1% 오르면 10주 사 줘",
                                  "새 전략으로 조건이 맞고 코스닥이 1% 오르면 10주 사 줘"])
def test_the_condition_in_the_code_is_never_lost_quietly(said):
    reply = ask(said, MINE)
    assert reply.source is None and "조건을 모두 한 문장으로" in reply.unsupported[0]


def test_or_cannot_join_conditions_that_are_kept_apart():
    both = added(f"kosdaq.{UP} > 0%")
    reply = ask("코스피가 오르거나 코스닥이 오를 때만 사 줘", both)
    assert reply.source is None and "따로 지키는 조건들이라서" in reply.unsupported[0]


# ---- 묶음에서 골라 사는 전략 ------------------------------------------------------------

BUSY = "volume > sma(volume[1], 20) * 3"
GROUP = next(e["source"] for e in examples() if ".suppliers" in e["source"]).replace("volume > sma(volume[1], 20)", BUSY)


@pytest.mark.parametrize("said, new", [
    ("거래량이 5배 넘을 때만 사 줘", "volume > sma(volume[1], 20) * 5"),
    ("거래량이 5배 넘거나 3% 오를 때만 사 줘", f"(volume > sma(volume[1], 20) * 5 or {UP} >= 3%)"),
])
def test_a_condition_that_picks_from_the_group_is_replaced(said, new):
    reply = ask(said, GROUP)
    assert reply.source == GROUP.replace(BUSY, new) and not reply.unsupported
    assert reply.text.startswith("조건을 바꿨어요: SK하이닉스 공급사 거래량이 최근 20봉 평균의 3배 초과 → SK하이닉스 공급사 거래량이 ")


def test_a_group_keeps_a_stricter_condition():
    reply = ask("거래량이 2배가 안 되면 사지 마", GROUP)
    assert reply.source is None and "2배 이상”은 따로 더하지 않았어요" in reply.text


# ---- 두 종목을 사는 전략 ---------------------------------------------------------------


@pytest.mark.parametrize("said, pairs", [
    ("현대차는 10시 이후에만 사 줘",
     [(f"hyundai.{UP} >= 1%", f'hyundai.{UP} >= 1%\n           and between_time("10:00", "15:20")')]),
    ("코스피가 떨어지면 기아는 사지 마",
     [(f"kia.{UP} >= 1%", f"kia.{UP} >= 1%\n         and kospi.{UP} >= 0%")]),
    ("3% 오를 때만 사 줘", [(f"kia.{UP} >= 1%", f"kia.{UP} >= 3%"), (f"hyundai.{UP} >= 1%", f"hyundai.{UP} >= 3%")]),
    ("기아가 3% 오를 때만 기아를 사 줘", [(f"kia.{UP} >= 1%", f"kia.{UP} >= 3%")]),
])
def test_only_the_rule_of_the_named_stock_changes(said, pairs):
    want = TWO
    for old, new in pairs:
        assert old in want
        want = want.replace(old, new)
    reply = ask(said, TWO)
    assert reply.source == want and not reply.unsupported


@pytest.mark.parametrize("said", ["현대차는 빼 줘", "현대차는 사지 마", "현대차는 이제 그만 사 줘", "기아만 사 줘", "현대차 말고 기아만 사 줘"])
def test_one_of_two_stocks_can_be_dropped(said):
    reply = ask(said, TWO)
    assert "hyundai" not in reply.source and "현대차" not in reply.source
    assert reply.source == TWO[: TWO.index("    rise =")] .replace('hyundai = stock("현대차")\n', "") + \
        "    stop_loss(kia, 1%)\n    take_profit(kia, 3%)\n}\n"
    assert "현대차를 사고파는 규칙을 모두" in reply.text and not reply.unsupported


@pytest.mark.parametrize("said, source, why", [
    ("한미반도체는 사지 마", MINE, "사는 종목이 한미반도체뿐이라서"),
    ("현대차는 사지 마", MINE, "현대차를 사지 않아서"),
    ("기아랑 현대차는 빼 줘", TWO, "사는 종목이 기아, 현대차뿐이라서"),
    ("오전에는 기아만 사 줘", TWO, "말한 때에 한 종목만 사는 규칙"),
])
def test_a_stock_that_cannot_be_dropped_is_told(said, source, why):
    reply = ask(said, source)
    assert reply.source is None and why in reply.unsupported[0]


# ---- 조건을 풀라는 말 -----------------------------------------------------------

FREE = MINE.replace(LAST, "")  # 코스피가 올라야 산다는 조건을 뺀 코드


@pytest.mark.parametrize("said", [
    "코스피가 떨어져도 사 줘", "코스피가 1% 떨어져도 사 줘", "코스피가 떨어질 때도 사 줘", "코스피가 떨어지더라도 사 줘", "코스피가 오르지 않아도 사 줘",
    "코스피가 내려도 상관없어", "코스피가 떨어져도 괜찮아", "코스피가 떨어져도 돼", "코스피가 떨어져도 되니까 사 줘",
    "코스피는 상관없이 사 줘", "코스피랑 상관없이 사 줘", "코스피는 신경 쓰지 마", "코스피 안 보고 사 줘", "코스피 조건은 빼고 사 줘",
])
def test_a_condition_can_be_let_go(said):
    """전에는 "떨어져도 사 줘"를 "떨어질 때만 사 줘"로 옮겼다."""
    reply = ask(said, MINE)
    assert reply.source == FREE and not reply.unsupported and "코스피가 전날보다 오름" in reply.text


def test_letting_go_can_come_with_a_new_size():
    reply = ask("코스피가 떨어져도 20주 사 줘", MINE)
    assert reply.source == FREE.replace("buy(target, 10shares", "buy(target, 20shares") and not reply.unsupported


@pytest.mark.parametrize("said, why", [
    ("SK하이닉스가 5% 올라도 사 줘", "막는 조건은 없어요"),  # 3% 넘게 오르면 산다
    ("코스닥이 떨어져도 사 줘", "막는 조건은 없어요"),
    ("오후에도 사 줘", "막는 조건은 없어요"),
    ("코스닥은 상관없이 사 줘", "코스닥을 보는 조건은 없어요"),
])
def test_what_is_free_already_is_told(said, why):
    reply = ask(said, MINE)
    assert reply.source is None and not reply.unsupported and why in reply.text


@pytest.mark.parametrize("said, gone", [
    ("거래량이 줄어도 사 줘", f"\n              and leader.volume > {AVERAGE} * 3"),
    ("거래량이 3배가 안 돼도 사 줘", f"\n              and leader.volume > {AVERAGE} * 3"),
    ("최고가를 넘지 못해도 사 줘", "\n            and crosses_above(target.close, highest(target.high[1], 20))"),
])
def test_other_conditions_can_be_let_go_too(said, gone):
    reply = ask(said, MINE)
    assert MINE.count(gone) == 1 and reply.source == MINE.replace(gone, "") and not reply.unsupported


def test_another_time_to_buy_is_asked():
    """ "5% 떨어질 때도"는 조건을 빼라는 말일 수도, 그때도 따로 사라는 말일 수도 있다."""
    reply = ask("SK하이닉스가 5% 떨어질 때도 사 줘", MINE)
    options = dict((o["label"], o["message"]) for o in reply.questions[0]["options"])
    assert reply.source is None and list(options) == ["이 조건을 빼기", "그때도 따로 사기"]
    assert f"leader.{UP} >= 3%" not in ask(options["이 조건을 빼기"], MINE).source
    both = ask(options["그때도 따로 사기"], MINE).source
    assert f"entry2 = leader.{UP} <= -5%" in both and "if (entry or entry2) and" in both and f"leader.{UP} >= 3%" in both


@pytest.mark.parametrize("before, said, after", [
    ('between_time("09:00", "12:00")', "오후에도 사 줘", ""),  # 하루 내내다
    ('between_time("09:00", "13:00")', "2시까지도 사 줘", 'between_time("09:00", "14:00")'),
    ('between_time("10:00", "11:00")', "11시 이후에도 사 줘", 'between_time("10:00", "15:20")'),
    ('between_time("10:00", "11:00")', "오후에도 사 줘", '(between_time("10:00", "11:00") or between_time("12:00", "15:20"))'),
    ('not between_time("12:00", "13:00")', "점심에도 사 줘", ""),
])
def test_the_time_to_buy_gets_longer(before, said, after):
    reply = ask(said, added(before))
    assert reply.source == (added(after) if after else MINE) and not reply.unsupported


def test_a_condition_joined_by_or_is_not_let_go():
    kept = MINE.replace(f"kospi.{UP} > 0%", f"(kospi.{UP} > 0% or kosdaq.{UP} > 0%)")
    reply = ask("코스피가 떨어져도 사 줘", kept)
    assert reply.source is None and "묶여 있어서" in str(reply.unsupported)


def test_a_new_strategy_is_not_limited_by_what_does_not_matter():
    reply = ask("코스피가 떨어져도 SK하이닉스가 3% 오르면 한미반도체 10주 사 줘. 손절 2%")
    assert "kospi" not in reply.source and f"leader.{UP} >= 3%" in reply.source and "막는 조건은 없어요" in reply.text
    reply = ask("삼성전자가 5% 떨어져도 사 줘")  # 언제 살지는 말하지 않았다
    assert reply.source is None and reply.questions[0]["id"] == "when"


@pytest.mark.parametrize("said, line", [
    ("코스피가 1% 넘게 떨어지지만 않으면 사 줘", f"kospi.{UP} >= -1%"),
    ("SK하이닉스가 5% 올라도 사지 마", None),
])
def test_other_words_that_end_alike_keep_their_meaning(said, line):
    reply = ask(said, MINE)
    assert reply.source == (MINE.replace(f"kospi.{UP} > 0%", line) if line else added(f"leader.{UP} < 5%"))
