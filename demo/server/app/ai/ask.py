"""종목 질문에 답한다. 물은 것이 무엇인지 낱말로 고르고, 저장된 사실만 묶어서 준다.

다른 것의 답이 물음의 답처럼 보이면 안 된다. 그래서 물음에 적힌 때와 값, 종류, 차례는 그대로 써서 답하고(_exact),
쓰지 못한 것은 쓰지 못했다고 먼저 말한다(ask_missing.py).

- ask_words.py: 물음에 나오는 말의 표. 새 표현은 여기에 더한다. 날짜는 ask_times.py, 시각은 ask_hours.py, 이름은 ask_names.py 가 읽는다.
- ask_read.py: 위의 것으로 물음을 읽어 Asked(ask_question.py)로 만든다.
- ask_prices.py, ask_papers.py: 시세와 공시를 물은 것에 어느 사실로 답할지 고른다. 사실은 facts.py 가 만든다.
"""
from __future__ import annotations

from datetime import date, timedelta

from ..market import rules
from ..market.memo import Memo
from . import ask_words as words
from .ask_names import names_in
from .ask_nouns import item_in
from .ask_papers import days_of, kind_in, last_filed, narrowed
from .ask_prices import prices
from .ask_question import Asked
from .ask_read import read
from .ask_times import first_since
from .facts import Block, Facts, Line
from .facts_base import Span
from .facts_words import SHOWN
from .names import Names

NOTE = "저장된 과거 기록만 모은 답이에요. 함께 움직였다고 해서 한쪽이 원인이라는 뜻은 아니에요. 예측이나 추천은 하지 않아요."

_PREDICTS = "앞으로 오를지, 사거나 팔아야 하는지는 답하지 않아요. 아무도 알 수 없는 일이라서요. 대신 저장된 사실을 보여 드릴게요."


class Asker:
    def __init__(self, facts: Facts, names: Names):
        self._facts = facts
        self._names = names
        self._asked = Memo(16)

    def refusal(self, question: str) -> list[Block]:
        """예측이나 추천을 물었으면 하지 않는다는 한마디."""
        asks = "predict" in words.topics(names_in(self._names, question)[2])
        return [Block("예측이나 추천은 하지 않아요", (Line(_PREDICTS),))] if asks else []

    def missing(self, symbol: str, question: str) -> list[Block]:
        """물은 것 가운데 없거나 다르게 답하는 것을 먼저 말하고, 콕 집어 물은 것에 답한다. 다른 사실이 그 답처럼 보이지 않게 한다."""
        asked = self._read(symbol, question)
        said = tuple(Line(text) for text in dict.fromkeys((*asked.gaps, *asked.notes)))
        first = [Block("물어본 자료가 없어요" if asked.gaps else "물음과 다른 점", said)] if said else []
        return first + self._exact(symbol, asked)

    def news(self, symbol: str, question: str) -> list[Block]:
        """왜 움직였는지 물었거나 뉴스를 찾을 때 보여 줄 기사 제목."""
        asked, facts = self._read(symbol, question), self._facts
        if wanted := "news" in asked.topics:
            about, only = asked.about or [symbol], narrowed(facts, self._names, asked, "news")
        else:  # 까닭을 물었으면 그때의 기사만 보여 준다. 없으면 없다고 하고 다른 날의 기사를 대신 보여 주지 않는다
            about, only = asked.about if asked.why else [], (None, asked.spans[0] if asked.spans else Span.of(facts.day))
        many = asked.limit or SHOWN
        blocks = [facts.reported(s, *only, wanted, many) if only else facts.articles(s, many) for s in about]
        if len(blocks) > 1 and not wanted:  # 두 종목의 까닭을 물었으면 있는 기사만 한데 모은다
            lines = tuple(dict.fromkeys(line for block in blocks for line in block.lines if line.link))
            return [Block("제목에 이 종목들이 나온 기사", lines)] if lines else []
        return [facts.named(block, stock, symbol) for block, stock in zip(blocks, about)]

    def found(self, symbol: str, question: str) -> list[Block]:
        """질문에 답하는 사실 묶음들. missing 이 이미 답한 것은 되풀이하지 않는다."""
        asked, facts = self._read(symbol, question), self._facts
        out = self._between(symbol, asked)
        if asked.compares and not asked.spans and words.measured_by(asked.text) == "change_pct":
            out.append(facts.compared(asked.about, gap=asked.says(words.APART)))
        for stock in asked.about:
            out += [facts.named(block, stock, symbol) for block in self._stored(stock, asked)]
        # 알아들은 것 같지만 답할 것이 없는 물음. 뉴스는 news 가 따로 답한다
        nothing = not (out or asked.gaps or "news" in asked.topics)
        unread = not (asked.topics or asked.gaps) and asked.shows_day and asked.about
        if (nothing or unread) and not self._exact(symbol, asked):
            if asked.bought and asked.notes:  # "18일에 100만 원어치 샀으면"의 18일을 모른다고 하고 "아래는 …의 사실이에요"라고 적었다
                return [facts.named(facts.today(stock), stock, symbol) for stock in asked.about]
            out.insert(0, Block("이렇게 물어봐 주세요", (Line(self._help(symbol)),)))
        return out

    def _help(self, stock: str) -> str:
        """보기로 드는 것은 지금 저장된 것으로 답할 수 있는 물음뿐이다."""
        filed, kept = self._facts.has.filings, self._facts.recent(stock)
        days = bool(kept) and not kept.one_day
        within = bool(kept) and not filed
        asks = {"왜 올랐어?": filed, "고가와 저가는 언제 나왔어?": within, "언제 거래가 제일 많았어?": within, "공급사 알려 줘": True,
                "같이 움직이는 종목 알려 줘": days, "최근 공시": filed, "과거에 비슷했던 날": days}
        examples = ", ".join(f"“{ask}”" for ask, known in asks.items() if known)
        return f"이 질문에 답할 자료를 고르지 못했어요. {examples}처럼 물어봐 주세요."

    def _read(self, symbol: str, question: str) -> Asked:
        """물음 하나에 답하면서 여러 번 부른다. 같은 초에 받은 같은 물음이면 읽어 둔 것을 준다."""
        return self._asked.get((symbol, question, int(rules.now())), lambda: read(self._facts, self._names, symbol, question))

    def _between(self, symbol: str, asked: Asked) -> list[Block]:
        """두 회사의 사이: 저장된 관계와, 같이 움직인 기록."""
        facts, out, page = self._facts, [], symbol if len(asked.pairs) == 1 else ""
        moves_too = asked.says(words.TOGETHER, words.LEADS, "움직")
        supply_only = asked.says(words.SUPPLY_ONLY) and not (moves_too or asked.says("관계|사이|연관|영향"))
        # 사고파는 사이나 저장되지 않은 것만 물었으면 같이 움직인 기록은 그 답이 아니다. "둘 중에 뭐가 더 같이 움직여?"는 기록만 나란히 둔다
        alone = supply_only or asked.gaps or asked.says(r"같은\s?(?:업종|테마|섹터|분야)")
        moves_only = not alone and len(asked.pairs) > 1 and moves_too and not asked.says("관계|사이|연관|납품|공급")
        for one, other in asked.pairs:
            if "partners" in asked.topics and asked.says(words.SHARED):
                blocks = [facts.shared(one, other)]
            else:
                blocks = [] if moves_only else [facts.between(one, other, supply_only)]
                blocks += [] if alone else [facts.together(one, other, words.rise_in(asked.text))]
                if asked.says(words.LEADS, "먼저") and not asked.says(words.WHY, "때문"):
                    blocks.reverse()
            out += [facts.paired(block, one, other, page) for block in blocks]
        return out

    def _stored(self, stock: str, asked: Asked) -> list[Block]:
        """한 종목에 저장된 관계와 기록, 화면에 보이는 날의 사실, 공시."""
        facts, out = self._facts, []
        lists = set() if asked.group or asked.stands else asked.topics
        if "similar" in lists and not asked.big_move:
            out.append(facts.similar_days(stock))
        if "partners" in lists and not asked.says(words.FOREIGN):
            side, item = words.side_of(asked.text), item_in(asked.text)
            out.append(facts.partners(stock, side, asked.limit or SHOWN * 2, item, asked.without))
        # 관련주를 물었으면 테마의 종목은 _exact 가 보여 준다. 든 테마가 없을 때만 없다고 말한다
        members = "related" in lists and facts.themes_of(stock)
        if not asked.themes and not members and lists & {"related", "themes"}:
            out.append(facts.themes(stock))
        # 테마의 이름을 말했거나 대장주를 물었으면 이 종목의 기록은 그 답이 아니다
        if "companions" in lists or "related" in lists and not asked.themes and not asked.says(words.LEADER):
            out.append(facts.companions(stock, words.rise_in(asked.text), asked.limit or SHOWN))
        shows_day = asked.shows_day and (asked.topics or not last_filed(facts, asked))
        priced = asked.topics & words.PRICE_TOPICS or asked.picked
        if shows_day or not facts.stored(stock) and priced and not asked.compares:
            out.append(facts.today(stock, only=asked.lines, last=asked.says(words.NOW)))
        dated = asked.says(words.FILED_WHEN, words.FILED_DAYS)
        if "filings" in asked.topics and not narrowed(facts, self._names, asked, "filings") and not dated:
            out.append(facts.filings(stock, asked.limit or SHOWN))
        return out

    # ---- 콕 집어 물은 것 -----------------------------------------------------------

    def _exact(self, page: str, asked: Asked) -> list[Block]:
        """때나 값, 종류, 차례를 콕 집어 물은 것의 답. AI 모델이 부르는 도구에는 없는 사실이라서, 어느 쪽으로 답하든 앞에 붙는다."""
        return self._priced(page, asked) + self._filed(page, asked) + ([] if asked.group else self._of_themes(asked))

    def _priced(self, page: str, asked: Asked) -> list[Block]:
        facts, by, span = self._facts, words.measured_by(asked.text), asked.spans[0] if asked.spans else None
        if "hours" in asked.topics:
            return [facts.hours(_open_day(asked), auction=asked.says(r"동시\s?호가"), outside=_asks_outside(asked))]
        if asked.group:
            stock, least = asked.about[0], words.threshold_in(asked.text)
            by, many = least.by if least else by, asked.limit or SHOWN
            return [facts.named(facts.ranked(stock, asked.group, by, span, asked.falling, many, least), stock, page)]
        if asked.compares:
            if not span and by == "change_pct":  # found 가 견준다
                return []
            return [facts.compared(asked.about, by, span, gap=asked.says(words.APART), share=asked.says(words.SHARE))]
        if asked.of_one_day:
            return [facts.compared(asked.pairs[0], span=span)]
        return [facts.named(block, stock, page) for stock in asked.about for block in prices(facts, stock, asked)]

    def _filed(self, page: str, asked: Asked) -> list[Block]:
        """종류나 때를 정해서 물은 공시."""
        facts, out = self._facts, []
        for stock in asked.about if "filings" in asked.topics else ():
            if asked.says(words.FILED_WHEN, words.FILED_DAYS):
                tell = facts.filed_at if asked.says(words.FILED_WHEN) else facts.filed_days
                block = tell(stock, days_of(facts, asked), kind_in(self._names, asked.text, "filings"))
                out.append(facts.named(block, stock, page))
            elif only := narrowed(facts, self._names, asked, "filings"):
                out.append(facts.named(facts.filed(stock, *only, asked.limit or SHOWN), stock, page))
        return out + ([last] if (last := last_filed(facts, asked)) else [])

    def _of_themes(self, asked: Asked) -> list[Block]:
        """테마의 이름을 말했거나 관련주를 물었으면 그 테마의 종목들. 몇 번째인지 물었으면 이 종목의 자리만 말한다."""
        facts, stock = self._facts, asked.about[0] if asked.about else ""
        ours = facts.themes_of(stock) if stock and ("related" in asked.topics or asked.stands) else []
        themes = (asked.themes or ours)[:3]
        by, least = words.measured_by(asked.text), words.threshold_in(asked.text)
        by = least.by if least else by if by in ("value", "volume", "market_cap") else "change_pct"
        if asked.stands and themes and stock:
            return [facts.standings(stock, themes, by)]
        if asked.says(words.LEADER):  # 어느 것이 대장주인지는 모른다. 종목을 늘어놓으면 그 차례로 보인다
            return []
        if asked.themes and stock and asked.says(words.BELONGS):
            return [facts.belongs(stock, themes)]
        each = asked.limit or (3 if asked.says(words.MOST, words.WHICH_FIRST) else SHOWN * 2 // max(1, len(themes)))
        return [facts.members(theme, each, asked.falling, by, least) for theme in themes]


def _asks_outside(asked: Asked) -> bool:
    """정규장 밖의 거래도 물었는지. 정규장이 끝난 뒤에 물은 "지금 거래할 수 있어?"도 그렇다."""
    now = asked.says(words.NOW, r"(?:장|거래)\S?\s?(?:끝났|마감[됐했])") and rules.phase(rules.now_kst()) not in ("regular", "auction", "holiday")
    return now or asked.says(words.AFTER_HOURS, words.VENUES, words.BEFORE_OPEN, r"밤|저녁|새벽|아침")


def _open_day(asked: Asked) -> date:
    """장이 열리는지 물은 날. "월요일에 열려?"나 "1월 1일에 열려?"는 다가오는 그날이다."""
    today = rules.now_kst().date()
    if asked.says(r"주말") and today.weekday() < 5:
        return today + timedelta(5 - today.weekday())
    if not asked.whens:
        return today
    when = asked.whens[0]
    past = when.span.since < today and not asked.says(r"열렸|쉬었|쉰|닫혔|했")
    return first_since(today, when.said, when.span.since) if past else when.span.since
