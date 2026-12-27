"""규칙으로 옮기기: 열쇠도 인터넷도 없이 한국어 문장을 Alchemy 로 바꾼다.

앞의 물음에 답한 짧은 말이면 먼저 온전한 문장으로 만든다(replies).
문장 읽기(reader) → 코드 고치기(writer) → 컴파일 → 빠진 것 묻기(questions)
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from ..alchemy.source import show
from ..contracts import CompileEnv, CompileResult
from . import memory, questions, replies
from .code import Code
from .labels import as_sentences, tidy, wondered
from .names import Names
from .omitted import changed_lines, omitted
from .phrasebook import FOREIGN
from .pieces import Cutter
from .pointing import point
from .reader import read
from .selling import SELLS, like_the_others
from .wishes import Request, Unread, Wish
from .work import ending
from .writer import Writer

EXAMPLES = (
    "SK하이닉스가 3% 오르면 한미반도체를 10주 사 줘",
    "3% 오르거나 1.5% 떨어지면 팔아 줘",
    "거래량이 급증한 구간을 노란색으로 칠해 줘",
)
_CAN = "이렇게 말하면 코드로 옮길 수 있어요.\n" + "\n".join(f"· {e}" for e in EXAMPLES)
_LIMITS = ("거래 헌법과 안전장치는 제가 바꾸거나 건너뛸 수 없어요. 한도는 내 투자의 거래 헌법에서 직접 바꿀 수 있고, 손절 규칙이 없는 전략은 켤 수 없어요.")
_READY = "이제 켤 수 있어요."
_CHECK_FIRST = "켜기 전에 이 부분을 먼저 확인해 주세요."
_WHEN_SAID = "언제 무엇을 살지 말해 주면 함께 넣을게요. '한미반도체가 3% 오르면 10주 사 줘'처럼요."
_SAME = re.compile(r"(?:똑같이|같은 걸로|마찬가지로|그렇게|같이)(?:\s?(?:해|바꿔|부탁)[가-힣 ]*)?")  # "기아도 똑같이"
_TOO = re.compile(r"(.+도)(?:\s?(?:같이|함께))?")  # "노란 배경도", "5만5천원도 같이"
_VAGUE = re.compile("전 ?고점|신고가|전 ?저점|신저가")
# "손절을 3%로 하면 어때?": 고치라는 말이 아니라 어떻게 생각하는지 묻는 말이다. 앞은 하던 말이고 뒤는 그대로 시킬 때의 말이다
_DOING = {"하": "해", "바꾸": "바꿔", "고치": "고쳐", "올리": "올려", "높이": "높여", "낮추": "낮춰", "줄이": "줄여", "늘리": "늘려",
          "빼": "빼", "없애": "없애", "넣": "넣어", "추가하": "추가해", "사": "사", "팔": "팔아"}
_OPINION = re.compile(rf"(?P<verb>{'|'.join(sorted(_DOING, key=len, reverse=True))})(?:으?면|는\s?(?:게|것이|건|편이))\s?(?:더\s?)?"
                      r"(?:어때|어떨까|어떨지|어떤가|좋을까|나을까|괜찮을까|될까)[가-힣]*[\s?.!~]*$")
_SHOWS = ("알리기", "알리기만", "칠하기", "표시하기", "그리기")
_MUST = re.compile(r"야\s?(?:만\s?)?(?:돼|되|된|한|해|함|하)")  # "거래량도 평균 두 배는 돼야 돼"
_DOUBTFUL = ("W_NEVER_TRUE", "W_ALWAYS_TRUE", "W_NO_ENTRY", "W_NO_INDEX", "W_ORDER_LIMIT")  # 컴파일은 되지만 말한 뜻일 리 없는 조건과 막힐 주문
_TALK = {
    "advice": f"어떤 종목이나 전략이 좋은지는 추천하지 않고, 앞으로 오를지도 알 수 없어요. 조건을 말해 주면 코드로 옮겨 드릴게요. {_CAN}",
    "constitution": _LIMITS,
    "undo": "바꾼 것은 그 답에 있는 ‘되돌리기’로 돌릴 수 있어요. 그 버튼이 없는 답은 코드를 바꾸지 않은 거예요. 한 줄만 빼려면 ‘거래량 조건은 빼 줘’처럼 말해 주세요.",
    "run": "저는 코드만 써 드려요. 백테스트와 모의투자는 화면에서 직접 시작해 주세요.",
    "help": f"말로 한 규칙을 전략 코드로 옮겨 드려요. {_CAN}",
    "fix": f"저는 정해진 규칙으로 옮기기 때문에 같은 문장에는 같은 코드가 나와요. 문장을 짧게 나누어 다시 말해 주세요. {_CAN}",
}


@dataclass(slots=True)
class Reply:
    """화면으로 보내기 전의 답. source 는 바뀐 것이 없으면 None 이다."""

    text: str
    source: str | None = None
    questions: list[dict[str, Any]] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)
    settled: bool = False  # 말한 것을 빠짐없이 옮겼거나 답했는지. 아니면 앞의 물음에 대한 답인지 본다
    waits: bool = False  # 사는 규칙이 생기면 넣을 말이 있는지


class Rules:
    def __init__(self, names: Names):
        self._names = names

    def reply(self, message: str, source: str, env: CompileEnv, history: Sequence[str] = (),
              asked: replies.Questions = ()) -> Reply:
        """history 는 사용자가 앞에서 한 말이고, asked 는 바로 앞의 답이 물은 것이다."""
        message, history = tidy(message), [tidy(said) for said in history]
        asked = [q for q in asked if q["options"]]
        if picked := replies.chosen(message, asked):
            question, label, whole = picked
            reply = self._read(whole, source, env, history, sized=question["id"] not in ("when", "also"))
            return _continued(reply, f"“{label}”{ending(label, '을/를')} 고른 것으로", question, asked)
        if whole := self._shown_too(message, history):
            return self._read(whole, source, env, history)
        if whole := self._resized(message, source, env, history):
            reply = self._read(whole, source, env, history[:-1])
            reply.text = f"바로 앞의 말에서 수량만 바꿔 {_quoted(whole)}{ending(whole, '으로/로')} 읽었어요. {reply.text}"
            return reply
        if found := _OPINION.search(message):
            return _no_opinion(f"{message[: found.start()]}{_DOING[found['verb']]} 줘", bool(source))
        if whole := wondered(message):
            return _no_opinion(whole, bool(source))
        called, does = self._called(message)
        alone = None if replies.takes_first(message, asked, called) else self._read(message, source, env, history)
        half = None
        if alone is None or not alone.settled:
            for question, whole in replies.filled(message, asked, called, does):
                reply = self._read(whole, source, env, history, sized=replies.sized(message))
                if reply.source is not None and reply.settled:
                    return _continued(reply, f"앞의 물음에 이어서 {_quoted(whole)}{ending(whole, '으로/로')}", question, asked)
                if half is None and (alone is None or question["id"] == "then"):
                    half = reply
            if alone is None and (alone := self._read(message, source, env, history)).settled:
                return _still_open(alone, asked)
            if half:
                return _still_open(half, asked)
            for whole in self._joined(message, source, env, history):
                reply = self._read(whole, source, env, history)
                if reply.source is not None and reply.settled:
                    if whole != message.strip(" .!~").replace(",", "."):
                        reply.text = f"바로 앞의 말과 이어서 {_quoted(whole)}{ending(whole, '으로/로')} 읽었어요. {reply.text}"
                    return reply
            if whole := self._same_again(message, history):
                reply = self._read(whole, source, env, history)
                reply.text = f"바로 앞의 말과 같이 {_quoted(whole)}{ending(whole, '으로/로')} 읽었어요. {reply.text}"
                return reply
        return _still_open(alone, asked)

    def _called(self, message: str) -> tuple[str, frozenset[str]]:
        """이 말에서 부른 종목이나 지수의 이름(하나가 아니면 빈 글자)과, 하라고 한 일."""
        pieces = Cutter(message, self._names).run()
        does = frozenset(p.data for p in pieces if p.kind == "action")
        # "삼성전자는 언제 살까요?"에 "하이닉스가 3% 오르면 사 줘"라고 답했으면 하이닉스는 조건을 볼 종목이다. 몇 주인지까지 말했으면 새 규칙이다
        answers = "사기" in does and not replies.sized(message)
        found = {message[p.start : p.end].removesuffix(p.josa) for p in pieces
                 if p.kind == "name" and not (answers and p.josa in ("이", "가"))}
        return found.pop() if len(found) == 1 else "", does

    def _joined(self, message: str, source: str, env: CompileEnv, history: Sequence[str]) -> list[str]:
        """옮기지 못한 바로 앞의 말과 이은 문장들: "조건 하나 빼 줘" 다음의 "코스피"."""
        said = message.strip(" .!~")
        if "," in said:  # "5배, 20주"
            return [said.replace(",", ".")]
        before = self._read(history[-1], source, env, history[:-1]) if history and "\n" not in said + history[-1] else None
        if before is None or before.settled or before.source is not None:
            return []
        last, value = history[-1], [p.kind for p in Cutter(said, self._names).run()]
        did = [p for p in Cutter(last, self._names).run() if p.kind == "action"]
        if value == ["amount"] and did and did[-1].data in ("늘리기", "줄이기", "바꾸기", "정하기") and not said.endswith("만큼"):
            at = did[-1].start  # "얼마로 바꿀지 알려 주세요" 다음의 "5%"는 새 값이다: "익절 좀 5%로 올려 줘"
            new = said if re.search("(?<!프)로$", said) else said + ending(said, "으로/로")
            return [f"{last[:at]}{new} {last[at:]}"]
        vague = _VAGUE.search(last)
        return [*([last.replace(vague[0], said, 1)] if vague else []), f"{said} {last}", f"{last} {said}"]

    def _resized(self, message: str, source: str, env: CompileEnv, history: Sequence[str]) -> str:
        """한도를 넘어서 막힌 "3% 오르면 10주 사 줘" 다음의 "그럼 1주로 해 줘"는 앞의 말에서 양만 바꾼 것이다."""
        pieces = [p for p in Cutter(message, self._names).run() if p.kind not in ("filler", "stop", "comma", "more")]
        sizes = [p for p in pieces if p.kind == "amount" and p.data.unit in ("주", "원")]
        does = {p.data for p in pieces if p.kind == "action"}
        if not history or len(sizes) != 1 or len(pieces) != 1 + len(does) or not does <= {"사기", "바꾸기", "정하기", "줄이기"}:
            return ""
        last = as_sentences(history[-1])
        old = [p for p in Cutter(last, self._names).run() if p.kind == "amount" and p.data.unit in ("주", "원")]
        before = self._read(history[-1], source, env, history[:-1])
        if len(old) != 1 or before.source is not None or before.settled or before.questions:
            return ""
        new = message[sizes[0].start : sizes[0].end].removesuffix(sizes[0].josa)
        return last[: old[0].start] + new + last[old[0].end :]

    def _shown_too(self, message: str, history: Sequence[str]) -> str:
        """ "6만원 되면 알려 줘" 다음의 "5만5천원도 같이"는 값을 바꾸라는 말이 아니라 하나 더 알려 달라는 말이다."""
        words = _TOO.fullmatch(message.strip(" .!~"))
        if not words or not history or any(p.kind not in ("amount", "filler", "also") for p in Cutter(message, self._names).run()):
            return ""
        last = as_sentences(history[-1])
        did = [p for p in Cutter(last, self._names).run() if p.kind == "action"]
        return f"{words[1]} {last[did[-1].start : did[-1].end]}" if did and did[-1].data in _SHOWS else ""

    def _same_again(self, message: str, history: Sequence[str]) -> str | None:
        """ "기아도 똑같이"는 바로 앞의 말에서 종목만 바꾼 것이다."""
        pieces = Cutter(message, self._names).run()
        name = next(iter(pieces), None)
        alone = name is not None and name.kind == "name" and name.josa == "도" and not message[name.end :].strip(" .!~")
        if history and len(message) < 20 and pieces and not alone and not any(p.kind in ("action", "verb") for p in pieces):
            did = [p for p in Cutter(as_sentences(history[-1]), self._names).run() if p.kind == "action"]
            words = _TOO.fullmatch(message.strip(" .!~"))
            if did and words:  # "주황선 지워 줘" 다음의 "노란 배경도"
                return f"{words[1]} {as_sentences(history[-1])[did[-1].start : did[-1].end]}"
        if not history or not name or name.kind != "name" or not alone and not _SAME.fullmatch(message[name.end :].strip(" .!~")):
            return None
        last = as_sentences(history[-1])
        old = [p for p in Cutter(last, self._names).run() if p.kind == "name" and p.data.kind == "stock"]
        if len({p.data for p in old}) != 1:
            return None
        for p in reversed(old):
            last = last[: p.start] + message[name.start : name.end].removesuffix(name.josa) + p.josa + last[p.end :]
        return last

    def _read(self, message: str, source: str, env: CompileEnv, history: Sequence[str], sized: bool = True) -> Reply:
        """sized 는 이 말에 든 사는 양을 사용자가 이번에 말했는지다. 되물은 질문의 보기에서 온 것이면 거짓이다."""
        message = as_sentences(message)
        request = read(message, self._names)
        writer = Writer(source, env)
        if history:
            point(request, read(as_sentences(history[-1]), self._names).wishes, [subject for _, subject in writer.work.code.traded()])
        if request.talk:
            rest = " 그 말을 빼고 다시 말해 주면 나머지는 코드로 옮겨 드릴게요." if request.talk in ("constitution", "undo") and request.wishes else ""
            return Reply(_TALK[request.talk] + rest, settled=request.talk not in ("help", "fix"))
        if (wrong := writer.unreadable) and not any(w.fresh for w in request.wishes):
            return Reply(f"지금 코드의 {wrong.span.line}번째 줄을 읽을 수 없어서 고치지 못했어요. {wrong.message} 그 줄을 고친 뒤에 다시 말해 주세요.")
        limits = [c for c in request.pending if c.said.endswith("만") or _MUST.search(message)]
        if limits == request.pending and limits and writer.work.code.buys():  # "그리고 코스피가 플러스일 때만"은 사는 규칙의 이야기다
            request.wishes.append(Wish("buy", " ".join(c.said for c in limits), limits))
            request.pending = []
        earlier = (read(as_sentences(text), self._names) for text in reversed(history))
        writer.apply(request.wishes, memory.recall(earlier, request, writer.work, sized, lambda told: _writes(told, env)))
        self._remember(writer, history)
        return self._told(message, source, request, writer)

    def _remember(self, writer: Writer, history: Sequence[str]) -> None:
        """파는 규칙보다 먼저 한 "팔리지 않으면 알려 줘"를, 파는 규칙이 생겼을 때 넣는다."""
        exits = writer.work.code.statements(*SELLS)
        if not writer.work.said or not exits:
            return
        if any(a.name == "if_unfilled" for s in exits for a in s.call.arguments):
            like_the_others(writer.work, writer.before)
            return
        found = [w for text in history for w in read(as_sentences(text), self._names).wishes if w.kind == "if_unfilled"]
        writer.apply(found[-1:])

    def _told(self, message: str, source: str, request: Request, writer: Writer) -> Reply:
        """무엇을 바꿨고, 무엇을 옮기지 못했고, 무엇이 더 필요한지."""
        work = writer.work
        changed = work.code.text != source
        unread = [u for u in (*request.unread, *writer.unread) if not any(u.said in label for label in work.labels)]
        asked = [questions.asked(ask, message, ask.said) for ask in writer.asked]
        if request.pending and len(writer.waiting) == len(request.wishes) and not unread:  # 보기가 이 말을 다시 보내므로, 못 알아들은 말이 있으면 묻지 않는다
            subject = next((c.subject for c in request.pending if c.subject and c.subject.kind == "stock"), None)
            alone = message
            for said in writer.waiting:
                alone = alone.replace(said, "")
            asked.append(("조건은 알아들었어요. 그때 무엇을 할지 알려 주세요.", questions.then(alone, work.usual(subject))))
        elif request.pending:
            unread += [Unread(c.said, "그때 무엇을 할지 몰라서 넣지 않았어요.") for c in request.pending]
        lost, grouped = request.lost_name, request.lost_group
        lost = next((t for t in self._names.themes if lost and lost in t and t in message), lost)  # "2차전지"의 2는 수로 읽혔다
        if themes := self._names.similar_themes(lost) if lost else []:  # "반도체주", 테마라는 말 없이 부른 "HBM이 3% 오르면"
            grouped = True
        similar = themes or ([] if not lost or grouped else self._names.similar(lost))
        unnamed = any(ask.unnamed for ask in writer.asked)
        foreign = unnamed and any(u.why == FOREIGN for u in unread)  # "애플이 3% 오르면 사 줘"에 차트의 종목을 권하지 않는다
        whose = similar or grouped or foreign or lost and unnamed
        if whose:  # 종목부터 정해야 언제 살지 물을 수 있다
            asked = [(told, question) for told, question in asked if question.id != "when"]
        again = "새 전략으로 " if changed and not source.strip() else ""  # 남은 말로 초안을 이미 썼으면, 고른 이름으로 처음부터 다시 쓴다
        if similar:
            asked.insert(0, (f"‘{lost}’{ending(lost, '이라는/라는')} {'테마는 없어요' if grouped else '종목을 찾지 못했어요'}.",
                             questions.which_stock(lost, again + message, similar, grouped, self._names.sure)))
        doubts: list[str] = []
        if changed:
            told = [*work.said, *(f"{u.said} {u.why}" for u in unread), *(q.said for _, q in asked)]
            fresh = any(w.fresh for w in request.wishes)  # 새로 쓴 전략에 옛 코드와 같은 줄이 있어도 이번에 쓴 것이다
            before = Code("", work.env.universe) if fresh else writer.before
            unread += omitted(message, self._names, before, work, "\n".join(told))
            _, new = changed_lines(source, work.code.text)
            doubts = [d.message for d in work.compiled().diagnostics if d.code in _DOUBTFUL and d.span.line in new]
        text = list(dict.fromkeys(work.said))  # "어떤 전략인지 설명해 줘"는 설명을 두 번 부탁한 것으로 읽힌다
        if text and unread:
            text.append("옮기지 못한 말도 있어요.")
        elif not text and any(ask.id == "when" for ask in writer.asked) and unread:
            text.append("말한 조건을 옮기지 못해서 코드를 쓰지 않았어요. 언제 살지 다시 정해 주세요." if not whose else
                        "코드를 쓰지 않았어요. 국내 종목으로 다시 말해 주세요." if foreign else
                        f"‘{lost}’{ending(lost, '이/가')} {'어느 테마인지' if grouped else '어떤 종목인지'} 몰라서 코드를 쓰지 않았어요."
                        + ("" if similar else " 종목 이름이나 있는 테마로 다시 말해 주세요."))
        elif not text and asked:
            text.append(asked[0][0])
        elif not text and writer.waiting:
            text.append("알겠어요." if not unread else "코드는 아직 쓰지 않았어요.")
        elif not text:
            text.append("코드는 바꾸지 않았어요." if any(u.why for u in unread) else f"이 문장은 아직 옮기지 못했어요. {_CAN}")
        if changed:
            text += dict.fromkeys(doubts)
            state = status(work.compiled(), bool(work.code.buys()), was_ok=writer.was_ok)
            text.append(_CHECK_FIRST if state == _READY and (unread or doubts) else state)
        if waiting := ", ".join(f"‘{show(' '.join(said.split()), 60)}’" for said in dict.fromkeys(writer.waiting)):
            text.append(f"{waiting}{ending(waiting, '은/는')} {'그때 함께 넣을게요.' if asked else _WHEN_SAID}")
        ask = [question for _, question in asked] + (questions.missing(work) if changed else [])
        return Reply(" ".join(t for t in text if t), work.code.text if changed else None, questions.out(ask),
                     list(dict.fromkeys(_line(u) for u in unread)), bool(work.said or waiting) and not unread and not asked, bool(waiting))


def _writes(request: Request, env: CompileEnv) -> bool:
    """이 말만으로 사는 규칙이 써지는지."""
    writer = Writer("", env)
    writer.apply(request.wishes)
    return bool(writer.work.code.buys())


def _no_opinion(whole: str, written: bool) -> Reply:
    """무엇이 더 나은지는 말하지 않는다. 묻기만 한 것이라 코드는 두고, 그대로 하려면 누를 보기를 준다."""
    if written:
        text = "어느 쪽이 더 좋은지는 말해 드릴 수 없어서 코드는 그대로 두었어요. 백테스트를 돌리면 바꾸기 전과 견줘 볼 수 있어요."
        return Reply(text, questions=[questions.Question("do", "그렇게 바꿔 볼까요?", (("바꾸기", whole),)).out()])
    text = "좋은 전략인지는 말해 드릴 수 없어요. 코드로 옮기면 백테스트로 확인해 볼 수 있어요."
    return Reply(text, questions=[questions.Question("do", "코드로 옮길까요?", (("코드로 옮기기", whole),)).out()])


def _quoted(text: str) -> str:
    text = show(" ".join(text.split()), 80)
    return f"‘{text}’" if "“" in text else f"“{text}”"


def _still_open(reply: Reply, asked: replies.Questions) -> Reply:
    """알아듣지 못했거나 미뤄 둔 말 뒤에는 물음을 그대로 다시 보인다. 물음이 사라지면 다음 답이 차트의 종목을 사는 말이 된다."""
    if reply.source is None and (reply.waits or not reply.settled) and not reply.questions:
        reply.questions = [*asked]
        if asked:
            reply.text = reply.text.replace(_WHEN_SAID, "언제 살지 정하면 함께 넣을게요.")
    return reply


def _continued(reply: Reply, how: str, question: dict[str, Any], asked: replies.Questions) -> Reply:
    """앞의 물음과 이어 읽었다고 알린다. 아직 답하지 않은 물음은 다시 보인다."""
    reply.text = f"{how} 읽었어요. {reply.text}"
    known = {q["id"] for q in reply.questions} | {question["id"]}
    reply.questions += [q for q in asked if q["id"] in replies.LATER and q["id"] not in known]
    return reply


def _line(unread: Unread) -> str:
    """옮기지 못한 말 한 줄."""
    return f"‘{show(' '.join(unread.said.split()), 60)}’: {unread.why or '무슨 뜻인지 몰라서 넣지 않았어요.'}"


def status(after: CompileResult, trades: bool, was_ok: bool) -> str:
    """이제 켤 수 있는지. 그림만 있는 코드에는 할 말이 없다."""
    if not trades or after.ok and was_ok:
        return ""
    if after.ok:
        return _READY
    first = next(d for d in after.diagnostics if d.is_error)
    return f"아직 켤 수는 없어요. {first.span.line}번째 줄: {first.message}"
