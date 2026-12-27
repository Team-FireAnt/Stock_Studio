"""되묻는 질문. 보기를 고르면 그 message 가 사용자의 다음 말로 그대로 들어온다. 그래서 message 는 규칙이 읽을 수 있는 문장이어야 한다."""
from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass, field

from ..alchemy.korean import josa
from .code import argument
from .selling import SELLS
from .work import Ask, Work, ending


@dataclass(frozen=True, slots=True)
class Question:
    id: str
    text: str
    options: tuple[tuple[str, str], ...] = field(default=())  # (보기, 고르면 보낼 문장)

    @property
    def said(self) -> str:
        """화면에 보이는 글."""
        return "\n".join((self.text, *(message for _, message in self.options)))

    def out(self) -> dict:
        options = [{"label": label, "message": message} for label, message in self.options]
        return {"id": self.id, "text": self.text, "options": options}


# 아래의 stock 은 그 종목에만 묻는 것일 때의 이름이고, 모든 종목에 묻거나 종목이 하나면 비어 있다


def _slip(stock: str) -> Question:
    who = f"{josa(stock, '은/는')} " if stock else ""
    return Question("max_slip", f"{who}신호가 난 가격보다 얼마나 비싸질 때까지 살까요? 말하지 않으면 0.5%까지예요.",
                    tuple((f"{rate}까지", f"{who}신호 가격보다 {rate} 넘게 비싸지면 사지 마") for rate in ("0.5%", "1%")))


def _unfilled(stock: str) -> Question:
    who = f"{josa(stock, '은/는')} " if stock else ""
    return Question("if_unfilled", f"{who}팔려고 했는데 팔리지 않으면 어떻게 할까요? 말하지 않으면 알려만 드려요.", (
        ("알려만 주기", f"{who}팔리지 않으면 알려 줘"), ("가격을 고쳐 다시 내기", f"{who}팔리지 않으면 가격을 고쳐서 다시 팔아 줘")))


def _amount(stock: str, sizes: Sequence[str]) -> Question:
    who = f"{stock} " if stock else ""
    return Question("amount", f"{who}얼마나 살까요? 우선 1주로 적어 두었어요.", tuple(
        (size, f"{who}수량을 {josa(size, '으로/로')} 바꿔 줘" if size.endswith("주") else
         f"{who}매수 금액을 {size.removesuffix('만원어치')}만 원으로 바꿔 줘") for size in sizes))


def _surge(stock: str) -> Question:
    who = f"{stock} " if stock else ""
    return Question("surge", "거래량이 얼마나 늘면 급증으로 볼까요? 우선 평소의 3배로 적었어요.",
                    tuple((times, f"{who}거래량 조건을 {times}로 바꿔 줘") for times in ("2배", "5배")))


def _sell(stock: str = "", why: str = " 손절 규칙이 없으면 켤 수 없어요.") -> Question:
    """stock 은 사는 종목이 여럿일 때 아직 손절이 없는 종목이다."""
    whens = ("3% 오르거나 1.5% 떨어지면", "5% 오르거나 2% 떨어지면", "1.5% 떨어지면")
    who = f"{josa(stock, '이/가')} " if stock else ""
    return Question("sell", f"{josa(stock, '은/는') + ' ' if stock else ''}언제 팔까요?{why}",
                    tuple((when, f"{who}{when} 팔아 줘") for when in whens))


def _stop(stock: str = "") -> Question:
    """파는 규칙은 있는데 손절만 없을 때."""
    who = f"{josa(stock, '이/가')} " if stock else ""
    return Question("sell", f"{josa(stock, '은/는') + ' ' if stock else ''}산 가격보다 얼마나 떨어지면 팔까요? 손절 규칙이 없으면 켤 수 없어요.",
                    tuple((f"{rate}%", f"{who}{rate}% 떨어지면 팔아 줘") for rate in ("1.5", "2", "3")))


def _count(ranked: str) -> Question:
    """ranked 는 고르는 순서를 말한 것이다: "거래량이 많은"."""
    return Question("count", f"한 번에 몇 종목까지 살까요? 우선 {ranked} 2종목으로 적어 두었어요.", (
        ("1종목", "종목 수를 1종목으로 바꿔 줘"), ("3종목", "종목 수를 3종목으로 바꿔 줘")))


def _jump(word: str, stock: str) -> Question:
    who, down = f"{josa(stock, '이/가')} " if stock else "", word in ("급락", "내림")
    now = "우선 3%로 적었어요." if word.startswith("급") else "우선 전날보다 조금이라도 움직인 것으로 적었어요."
    return Question("jump", f"얼마나 {'떨어지면' if down else '오르면'} 맞는 것으로 볼까요? {now}",
                    tuple((f"{n}%", f"{who}{n}% 이상 {'떨어질' if down else '오를'} 때로 바꿔 줘")
                          for n in ((2, 5, 7) if word.startswith("급") else (1, 3, 5))))


def _late(clock: str) -> Question:
    """시각을 정해 팔 때. 그 뒤에도 사는 조건이 맞으면 샀다가 바로 판다."""
    return Question("late", f"{clock}에 판 뒤에도 조건이 맞으면 다시 사요. {clock}부터는 사지 않게 할까요?",
                    ((f"{clock} 전까지만 사기", f"{clock} 전까지만 사 줘"),))


def missing(work: Work) -> list[Question]:
    """지금 코드에서 아직 정하지 않은 것. work.asks 는 이번에 말하지 않아서 대신 정해 둔 것이다."""
    buys, asks = work.code.buys(), work.asks
    stops = [s.call for s in work.code.statements("stop_loss") if s.call.arguments]
    guarded = [work.code.subject(argument(call, "stock", 0)) for call in stops]
    bare = [subject for _, subject in work.code.traded() if subject not in guarded]
    who = work.called(bare[0]) if bare and guarded and bare[0].kind == "stock" else ""
    sells = [work.code.subject(argument(s.call, "stock", 0)) for s in work.code.statements(*SELLS) if s.call.arguments]
    out = [(_stop if bare[0] in sells else _sell)(who)] if bare else []
    if "amount" in asks and (sizes := work.sizes(work.sized)):
        out.append(_amount(asks["amount"], sizes))
    if "count" in asks:
        out.append(_count(asks["count"]))
    if "급증" in asks:
        out.append(_surge(asks["급증"]))
    out += [_jump(word, asks[word]) for word in ("급등", "오름", "급락", "내림") if word in asks][:1]
    if buys and "draft" in asks:  # 새로 쓴 초안에는 꼭 필요하지 않은 것도 한 번 묻는다
        if (left := _left(work, ("buy",), "max_slip")) is not None:
            out.append(_slip(left))
        if (left := _left(work, SELLS, "if_unfilled")) is not None or not sells:
            out.append(_unfilled(left or ""))
    if (late := asks.get("late")) and buys and work.buys_after(late):
        out.append(_late(late))
    if title := asks.get("title"):
        out.append(Question("title", "전략 이름에 예전 종목이 남아 있어요. 이름도 바꿀까요?", ((title, f"전략 이름을 “{title}”로 바꿔 줘"),)))
    return out


def _left(work: Work, functions: Collection[str], option: str) -> str | None:
    """이 인자를 적지 않은 문장이 있는지. 모두 적지 않았으면 빈 글자, 몇 종목만이면 그 첫 종목의 이름이다."""
    calls = [s.call for s in work.code.statements(*functions) if s.call.arguments]
    without = [c for c in calls if not any(a.name == option for a in c.arguments)]
    if not without:
        return None
    whose = [work.code.trades(c) for c in without]
    if len(without) == len(calls) or whose[0] is None:
        return ""
    return work.called(work.real(whose[0])) if len({s for s in whose if s}) < len(work.code.traded()) else ""


# ---- 물어봐야 옮길 수 있는 것 -------------------------------------------------------


def asked(ask: Ask, message: str, said: str = "") -> tuple[str, Question]:
    """(답에 쓸 말, 질문). message 는 사용자가 방금 한 말이고, said 는 그 가운데 물어봐야 하는 문장이다."""
    match ask.id:
        case "when":
            return "바로 주문을 내는 일은 하지 않아요. 언제 살지 정해 주면 코드로 옮겨 드릴게요.", _when(ask)
        case "also":
            return "언제 살지 정해 주면 지금 전략에 더해 드릴게요.", _when(ask, "추가로 ")
        case "now":
            return "바로 주문을 내는 일은 하지 않아요. 지금 사려면 종목 화면의 주문 칸을 써 주세요.", Question(
                "now", "아니면 이 전략이 한 번에 사는 양을 바꿀까요?", ask.choices)
        case "rewrite":
            return "지금 전략에 이미 사는 규칙이 있어서 아직 바꾸지 않았어요.", Question(
                "rewrite", f"지금은 {josa(ask.about, '을/를')} 사는 전략이에요. 새로 말한 규칙을 어떻게 할까요?",
                tuple((label, _led(message, said, lead)) for label, lead in ask.choices))
        case "alert":
            return "언제 알릴지 정해 주면 코드로 옮겨 드릴게요.", Question("alert", "언제 알려 드릴까요?", (
                ("전날보다 3% 오르면", "3% 오르면 알려 줘"), ("거래량이 평소의 3배를 넘으면", "거래량이 평소의 3배를 넘으면 알려 줘")))
        case "unfilled":  # 다음에 파는 규칙이 생기면 rules 가 앞의 말을 다시 읽어 넣는다
            return "알겠어요. 언제 팔지 정하면 그 규칙에 함께 넣을게요.", _sell()
        case "sell":
            return "언제 팔지 정해 주면 코드로 옮겨 드릴게요.", _sell()
        case "sell_too":
            return "파는 규칙은 이미 있어요. 언제 팔지 말해 주면 바꾸거나 더할게요.", _sell(why="")
        case "how":
            return "말대로 하는 방법이 하나가 아니라서 아직 바꾸지 않았어요.", Question("how", ask.about, ask.choices)
    return "고칠 곳이 여러 곳이라서 아직 바꾸지 않았어요.", Question("which", ask.about, ask.choices)


def _led(message: str, said: str, lead: str) -> str:
    """문장 앞에 말을 붙인다. "새 전략으로"는 메시지 전체의 앞에 둔다."""
    if said not in message or lead.startswith("새"):
        return f"{lead} {message}"
    return message.replace(said, f"{lead} {said}", 1)


def _when(ask: Ask, lead: str = "") -> Question:
    whens = ("전날보다 3% 오르면", "거래량이 평소의 3배를 넘으면", "20봉 평균을 넘어서면")
    who = "차트에 열려 있는 " if ask.unnamed else ""
    whom = f"{ask.about} 중에 {ask.pick}" if ask.pick else ask.about
    whom = whom if whom.endswith("부터") else josa(whom, "을/를")
    size = f"{ask.size or ask.usual}{'씩' if ask.pick else ''}"
    lead = f"{lead}{ask.within} " if ask.within else lead  # "오전에만 뉴스가 나오면 사 줘" 다음에 "2% 떨어지면"이라고만 답해도 오전에만 산다
    return Question("also" if lead.startswith("추가로") else "when", f"{who}{josa(ask.about, '은/는')} 언제 살까요?", tuple(
        (when, f"{lead}{when} {whom} {size} 사 줘") for when in whens))


def then(message: str, size: str) -> Question:
    """조건만 말하고 무엇을 할지는 말하지 않았을 때. size 는 살 때의 양이다."""
    said = message.strip(" .!?")
    return Question("then", "그때 무엇을 할까요?", (
        (f"{size} 사기", f"{said} {size} 사 줘"), ("알리기", f"{said} 알려 줘"), ("차트에 칠하기", f"{said} 노란색으로 칠해 줘")))


def which_stock(lost: str, message: str, similar: Sequence[str], group: bool = False,
                sure: Callable[[str], str] = str) -> Question:
    """sure 는 보기의 이름을, 문장에 넣었을 때 틀림없이 그 종목으로 읽히는 말로 바꾼다."""
    text = "비슷한 테마로 바꿀까요?" if group else f"‘{lost}’{ending(lost, '은/는')} 어떤 종목인가요?"
    return Question("stock", text, tuple((name, _renamed(message, lost, sure(name))) for name in similar))


_PAIRS = {letter: pair for pair in ("이/가", "은/는", "을/를", "과/와", "이랑/랑", "으로/로") for letter in pair.split("/")}


def _renamed(message: str, lost: str, name: str) -> str:
    """모르는 이름을 고른 이름으로 바꾼 말. 뒤의 조사도 새 이름의 받침에 맞춘다: "하이닉수가" → "하이로닉이"."""
    josas = "|".join(sorted(_PAIRS, key=len, reverse=True))
    return re.sub(rf"{re.escape(lost)}(?:({josas})(?=[\s,.?!]|$))?",
                  lambda found: name + (ending(name, _PAIRS[found[1]]) if found[1] else ""), message)


def out(questions: Iterable[Question]) -> list[dict]:
    """화면으로 보낼 모양. 같은 질문은 한 번만 묻는다."""
    return list({q.id: q.out() for q in reversed(list(questions))}.values())[::-1]
