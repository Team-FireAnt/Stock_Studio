"""이름표를 붙여 적은 글을 문장으로 바꾼다: "종목: 한미반도체 / 조건: 3% 상승 / 수량: 10주" → "3% 상승하면 한미반도체를 10주 사 줘".

문서나 메모, 표에 적어 둔 규칙을 그대로 붙여 넣어도 읽을 수 있게 한다. 이름표가 없는 글은 글머리표와 번호만 떼고 그대로 둔다.
"""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Sequence
from itertools import takewhile

from ..alchemy.korean import josa
from .phrasebook import compiled
from .work import ending

Told = dict[str, list[str]]  # 이름표의 종류마다 적힌 글

# 자주 틀리게 치는 글자
_TYPOS = ((re.compile(r"(?<=:\d\d)\s?[-–—]\s?(?=\d{1,2}:\d\d)"), "~"), (re.compile(r"(?<=%)\s?(?:→|->|=>)\s?(?=\d[\d.]*%)"), "에서 "),
          (re.compile(r"\*\*|(?m:^[ \t]*#{1,6}[ \t]+)"), ""), (re.compile("떄"), "때"), (re.compile(r"(?<=[배주원봉분%로])루(?![가-힣])"), "로"), (re.compile(r"(?<![가-힣])젤(?![가-힣])"), "제일"))
_BULLET = re.compile(r"(?m)^[ \t]*(?:[-*•·▪▶☞✓■●○]|\(?\d{1,2}[.)]|[①-⑳]|[a-hA-H가나다라마바사][.)])[ \t]+")
_TAG = (r"(?P<label>[A-Za-z&]{0,4}[가-힣]{1,7}(?: [가-힣]{1,4}){0,2} ?\d?)[ \t]*[:：]"
        r"(?!(?<=\d[:：])[0-5]\d(?![\d,.]|\s?(?:분|봉|주|배|%|프로|만|일)))")  # "오전 9:30"의 "9:"는 이름표가 아니다
_LABEL = re.compile(rf"(?:^|(?<=[\n,;/|]))[ \t]*{_TAG}[ \t]*")
_HANGING = re.compile(rf"([가-힣](?:면|때|고)|거나|,)[ \t]*\n(?!\s*{_TAG})\s*")  # "1. 3% 오르면"과 "2. 10주 산다"는 한 문장이다
_KINDS = {kind: compiled(pattern) for kind, pattern in {
    "name": "(?:전략 )?(?:이름|제목|전략명)",
    "target": "(?:매수|매매|거래|투자|관심|살|사는|사고팔)? (?:대상 )?(?:종목|대상|주식)(?:명)?",
    "time": "(?:매수|매매|거래|진입)? (?:시간|시간대|시각)",
    "when": r"(?:매수|진입|사는|살)? (?:조건|신호|시점|타이밍)(?: \d)?|진입|언제|대장주|선도주|선행 종목",
    "buy": "매수|구매|사기",
    "size": "(?:매수|주문)? (?:수량|금액|주수)|매수량|투자금|주문",
    "sell": r"(?:매도|청산|파는|팔) (?:조건|신호|시점|타이밍|시간|시각)(?: \d)?|매도|청산|팔기",
    "hold": "(?:최대 )?(?:보유|홀딩) (?:시간|기간)?|시간 (?:청산|제한)",
    "act": "할 일|할일|동작|행동|액션|조치",
    "alert": "(?:알림|알람) (?:조건|신호|시점)?",
}.items()}
_PLAIN = re.compile(r"(?m)^[ \t]*(주문|수량|금액|종목|시간|매수|매도)[ \t]+(?=\S)(?![^\n:：]{0,12}[:：])")  # 목록 안에서 ":" 없이 적은 "주문 5주"
_PAIRED = re.compile(r"(?P<first>익절|손절)\s?/\s?(?:익절|손절)\s?[:：]\s*[-+]?(?P<one>[\d.]+)\s?%?\s?/\s?[-+]?(?P<two>[\d.]+)\s?%")  # "익절/손절: +4% / -2%"

# ---- 짧은 메모 ---------------------------------------------------------------------

# "매수 3% 상승 / 손절 2% / 익절 5%", "3% 오르면 매수/2% 하락 시 손절/5% 익절". 구분은 쉼표, 빗금, 줄바꿈, 마침표다
_WHEN = r"(?:하면|이면|나면|할 ?때| ?시)?"
_LOSES = rf"(?:하락|손실|이탈){_WHEN}|(?:떨어지|내리|빠지|밀리)면|(?:떨어질|내릴|빠질|밀릴) ?때|이하(?:이?면)?"
_GAINS = rf"(?:상승|수익|이익){_WHEN}|(?:오르|뛰)면|(?:오를|뛸) ?때"
_PASSES = rf"넘으면|넘을 ?때|(?:초과|도달){_WHEN}|이상(?:이면)?|되면|이면|에서?"
_MADE = r"(?: ?(?:해 ?줘|해|하기|한다|할 것|함))?"
_CUT = r"(?:[ \t]*(?:\n|[;/|,]|\.(?=\s))[ \t\n]*|^[ \t]*|[ \t]+)(?:(?:또는|혹은|및|그리고|or)[ \t]+)?"
_MEMO_EXIT = re.compile(
    rf"{_CUT}(?:(?P<first>손절|익절)[가률선]?[은는]?[ \t]*[:：]?[ \t]*(?P<rate>[-+]?\d[\d.]*) ?(?:%|프로|퍼센트)(?: ?(?P<way>{_LOSES}|{_GAINS}|{_PASSES}))?{_MADE}"
    rf"|(?P<rate2>[-+]?\d[\d.]*) ?(?:%|프로|퍼센트)(?: ?(?P<way2>{_LOSES}|{_GAINS}|{_PASSES}))? ?(?P<last>손절|익절){_MADE})"
    rf"(?:(?:와|과|하고|이?랑)(?=[ \t]))?"
    rf"(?=[ \t]*(?:$|\n|[;/|,]|\.(?:\s|$))|[ \t]+(?:(?:또는|혹은|및|그리고|or)[ \t]+)?(?:손절|익절|매수|진입|[-+]?\d[\d.]* ?(?:%|프로|퍼센트)))")
_MEMO_BUY = re.compile(r"(?:(?P<name>[가-힣A-Za-z&0-9]{2,12})[ \t]+)?(?P<head>(?:매수|진입)(?: ?(?:조건|신호|시점|타이밍))?)(?:은|는)?[ \t]*(?P<colon>[:：])?[ \t]*(?P<when>(?!하|해|\d ?[:：])\S.*)")
_MEMO_BOUGHT = re.compile(rf".*(?:면|때|시|경우|즉시) ?(?:매수|진입){_MADE}")
_MEMO_NEXT = re.compile(rf"\n|[ \t]*(?:[;/|,]|\.(?=\s))[ \t]*(?={_TAG}|(?:매수|진입|종목|수량)[은는]?[ \t]|\d[\d,]*[ \t]?주(?![가-힣]))")
_MEMO_NONE = re.compile(rf"{_CUT}(?:손절|익절)[가률선]?[은는]?[ \t]*[:：]?[ \t]*(?:없음|없이|안 ?함|미설정|[Xx-])(?=[ \t]*(?:$|\n|[;/|,]|\.(?:\s|$)))")  # "익절 없음"
_NOT_NAMES = re.compile("분할|자동|신규|추가|즉시|바로|지금|오늘|시장가|지정가|조건부?|첫|재|[0-9]+차")

# ---- 표와 제목 ---------------------------------------------------------------------

_ROW = re.compile(r"(?m)^[ \t]*\|?[ \t]*(?P<label>[^|:\n]{1,12}?)[ \t]*\|[ \t]*(?P<value>[^|\n]+?)[ \t]*\|?[ \t]*$")
_RULED = re.compile(r"(?m)^[ \t|:-]*-{2,}[ \t|:-]*$\n?")
_HEADER = ("구분", "항목", "이름", "내용")
_REMARKS = ("비고", "메모", "설명", "참고", "이유")
_EXIT = compiled("(?:손절|익절)(?:가|률|선)?|목표 (?:가|수익률?)")
_BRACKET = re.compile(r"(?m)^[ \t]*[\[<【(][ \t]*(?P<label>[^\]>】)\n]{1,30}?)[ \t]*[\]>】)][ \t]*[:：]?[ \t]*")
_DRAWN = re.compile(r"^(?:차트에\s?)?(?P<verb>그릴|표시할|칠할|띄울)\s?(?:것|거|선)(?:들)?\s?[:：]?\n(?P<rows>.+)", re.DOTALL)
_DRAWS = {"그릴": "그려 줘", "띄울": "그려 줘", "표시할": "표시해 줘", "칠할": "칠해 줘"}

# ---- 조건과 할 일 ------------------------------------------------------------------

_HEAD = re.compile(r"\s*(?:아래|다음|이렇게|이대로)[^\n:：\d]*(?:[:：]|\n)\s*")  # "아래처럼 바꿔 줘:"
_THEN = re.compile(r"(?:맞으면|맞을 때|맞는 순간|만족하면|만족할 때|(?:만족|충족) 시|충족하면|충족되면|되면|이면|때)(?P<act>[^:：\n]+)")
_NTH = r"\d번?(?:\s?(?:,|와|과|및)\s?\d번?)*\s?"
_ALL_MET = re.compile(rf"^(?:(?:위|이|그|모든)?\s?(?:두|세)?\s?조건\s?(?:{_NTH})?(?:이|을|를)?\s?|{_NTH}(?:이|을|를)?\s?)?(?:둘|셋|넷|다섯|모두|전부|다)?\s?(?:다\s?)?(?:모두\s?)?(?:맞으면|만족하면|충족하면|충족되면|되면|(?:만족|충족)\s시)\s?")
_ANY_MET = re.compile(r"^(?:(?:위|이|그)?\s?조건\s?)?(?:중\s?(?:에|에서)?\s?)?(?:(?:둘|셋|넷)\s?중\s?(?:에|에서)?\s?)?(?:어느\s?)?하나(?:라도|만)?\s?(?:맞으면|맞아도|만족하면|만족해도|충족하면|충족되면|되면)\s?")
_ENDED = re.compile(r"(?:면|때|때만|시|경우)$")
_SIZED = re.compile(r"\d\s*(?:주|[만천]? ?원(?:어치)?)$")
_NOUN_VERB = re.compile(r"(?:상승|하락|돌파|급등|급락|증가|감소|이탈|경과|도달)$")
_NOMINAL = {"오름": "오르면", "내림": "내리면", "떨어짐": "떨어지면", "넘음": "넘으면", "넘어섬": "넘어서면", "지남": "지나면"}
_MOMENT = re.compile(r"(?:\d|시|분|전|직전|마감|종가)$")
# 동사 없이 적은 조건: "거래량이 평균의 4배 이상", "20분 신고가", "코스닥 플러스"
_BARE = re.compile(rf"(?:이상|이하|초과|미만|{_NOUN_VERB.pattern[3:-2]}|{'|'.join(_NOMINAL)}|신고가|신저가|크로스|플러스|마이너스|양봉|음봉|위|아래|[\d한두세네]\s?배|%|프로)$")
_AFTER = re.compile(r"(?:(?:그로부터|그\s?(?:후|뒤|다음)(?:에)?|이후(?:에)?)\s*)?(?=\d+\s?(?:분|시간|봉)\s?(?:안|이내|내))")  # "그 후 15분 이내 …"
_TIMELY = re.compile(r"(?P<part>오전|오후|점심|\d{1,2}(?::\d\d|\s?시)[^가-힣]*(?:[^가-힣]|까지|부터|이전|이후|전|반)*)(?:\s?장)?(?:\s?에)?(?:\s?만)?")
_DOES = re.compile(r"알려|알림|알람|울려|칠|표시|그려|매수|사(?:\s?[줘주기자고]|$)|산다|담|구매|들어가")
_BUYS = re.compile(r"매수|사(?:\s?[줘주기자고]|$)|산다|담|구매|들어가")
_WITH_ACT = re.compile(r"(?P<when>.*?(?:면|때|시|순간|즉시))\s+(?P<act>\S.*)")
_YES, _NO = re.compile(r"(?:O|o|예|네|응|켜기|켬|받기|받음|필요|함|on|ON)$"), re.compile(r"(?:X|x|안\s?함|없음|금지|하지\s?않음|no|아니오|끔|끄기|꺼짐|해제|off|OFF)$")
_NOT_BUYING = re.compile(r"\s*[(,]\s*(?:매수|매매|구매)(?:는|은)?\s*(?:X|x|안\s?함|없음|금지|하지\s?않음)\s*\)?")
_EITHER = re.compile(r"\s+(?:or|OR|또는|혹은)\s+|\s*/\s*|\s*,\s*(?=[-+]?\d[\d.]*\s*%\s*(?:익절|손절|수익|손실))")
_RATE = re.compile(r"(?P<word>수익률?|이익률?|손실률?|손해|익절|손절)?\s*(?P<sign>[-+])?\s*(?P<rate>\d[\d.]*\s*(?:%|프로|퍼센트))\s*(?P<after>익절|손절|수익|이익|손실)?(?:\s?시)?")
_CHOSEN = re.compile(r"^([가-힣A-Za-z&0-9]+?)(?:으로|로) (?:할게|할래|하자|가자|정했|할 거|하려고)[가-힣]*[.,!\s]+(?=\S)")  # "하이닉스로 할게. 2% 오르면 …"
# "매수 대상은 기아야. 3% 오르면 …", "살 종목은 카카오고 3% 오르면 …"
_BOUGHT_IS = re.compile(r"^(?:매수|매매|거래|사는|살)\s?(?:대상|종목)(?:은|는)?\s+([가-힣A-Za-z&0-9]+?)"
                        r"(?:이야|야|이에요|예요|입니다|이고|고|(?:으로|로)(?:\s?하고)?)[.,!\s]+(?=\S)")
# "요즘 한미반도체가 하이닉스 따라 움직이잖아요."는 하라는 말이 아니다
_CHAT = re.compile(r"(?:^|(?<=[.!?\n]))[^.!?\n\d]*(?:잖아요?|더라고요?|더라|거든요?|던데요?)[ \t]*[.!~\n]+\s*")
# "장 시작하고 30분은 지켜보다가 …"
_WATCHED = re.compile(r"(?:장\s?|개장\s?)(?:시작|열리)?(?:하고|하면|고|한\s?뒤|\s?후)?\s?(?:에\s?)?(?:처음\s?)?(\d+\s?분)\s?(?:간|동안)?(?:은|까지는|정도는)?\s?"
                      r"(?:지켜보|기다리|기다렸|관망하|쉬었|쉬|넘기|건너뛰|안\s?사)(?:다가|고(?:\s?나서)?)(?![가-힣])")
_WRONG = re.compile(r"^(?:아니다|아니|아뇨|노노)(?:야|요)?[\s,.!~]+(?=\S)(?!다시|\S+[\s.!~]*$)")  # "아니 카카오 5주 사 줘"
_ASKED = re.compile("사(?:지|줘| 줘|면 안)|팔|알려|칠|그려|빼|바꿔|손절|익절|매수|매도|싶|원어치|피하|오전|오후")


# "가로선: 5만원", "차트: 5만원 가로선". 동사 없이 두면 5만원이 살 금액이 된다
_LINED = re.compile(r"(?m)^[ \t]*(?:가로\s?선[ \t]*[:：][ \t]*(?P<at>[^\n]+)|(?:(?:차트|표시|차트 표시)[ \t]*[:：][ \t]*)?(?P<said>\d[^\n:：]*?)(?:에)?[ \t]*가로\s?선)[ \t]*$")


_FORMULA = re.compile(r"\s*=\s+(?=(?:[^\s=]+\s+)?(?:\d[\d,]*\s?(?:주|만\s?원|원)\S*\s+)?(?:매수|매도|청산|사|팔|알림|알려))")  # "거래량 급증 + 양봉 = 매수"
_MEAN = r"(?P<what>(?:지수\s?)?(?:이동\s?평균|이평|평균)\s?선?)"
_NUMBERS = r"(?P<bars>\d{1,3}(?:\s?[봉분])?(?:(?:\s*[,/·]\s*|\s*(?:이랑|랑|하고|와|과)\s*|\s+)\d{1,3}(?:\s?[봉분])?(?![\d%.]))+)"
_AVERAGES = (re.compile(rf"{_NUMBERS}\s?(?:의\s)?{_MEAN}(?:들)?(?:을|를|은|는|도)?"),  # "5, 20, 60 이평선"
             re.compile(rf"{_MEAN}(?:들)?(?:을|를|은|는|도)?\s*(?:\d\s?개(?:를)?\s*)?(?P<act>\S*(?:그려|보여|띄워|넣어|깔아)\S*(?:\s?(?:줘|주세요))?)?\s*[:：]?\s*{_NUMBERS}"))
_DRAWS_LINES, _NOT_LINES = re.compile("그려|그리|보여|띄워|깔아|추가|넣어|표시"), re.compile("[면때]|크로스|말고|바꿔|바꾸|빼|지워|없애")
_UNITED = r"\d[\d.,]*\s?(?:%|프로|퍼센트|주|만\s?원|원|분|봉|배)"
_ARROW = re.compile(rf"(?m)(?P<old>{_UNITED})\s*(?:→|⇒|[-=]+>)\s*(?P<new>{_UNITED})(?=[ \t]*(?:$|,))")  # "손절 1.5% → 2%"


_GAP = re.compile(r"\s{20,}")
# "바꿔 주실 수 있을까요?"와 "바꿀 수 있나요?"는 할 수 있는지 묻는 말이 아니라 바꿔 달라는 말이다
_CAN = r"\s?수\s?(?:있|없)(?:(?:으시|으실|으신|을|나|는지|는가|어|겠|습니까)(?![가-힣]*\s?(?:때|만큼))[가-힣]*)"
_KINDLY = re.compile(rf"\s?주(?:실{_CAN}|실래[가-힣]*|시겠[가-힣]*|셨으면(?:\s?(?:좋겠|합|하|해)[가-힣]*)?|시면\s?(?:안\s?)?(?:될까|되나|되겠|돼|감사|고맙|좋겠)[가-힣]*)")
_DOABLE = {"바꿀": "바꿔", "고칠": "고쳐", "늘릴": "늘려", "올릴": "올려", "높일": "높여", "줄일": "줄여", "내릴": "내려", "낮출": "낮춰", "뺄": "빼", "없앨": "없애",
           "지울": "지워", "넣을": "넣어", "더할": "더해", "그릴": "그려", "띄울": "띄워", "칠할": "칠해", "볼": "보여", "알릴": "알려", "살": "사", "팔": "팔아", "만들": "만들어"}
_ABLE = re.compile(rf"(?<![가-힣])(?P<verb>{'|'.join(_DOABLE)}|(?<=[로게록]\s)할|(?P<noun>추가|변경|수정|삭제|제거|표시|색칠|매수|매도|구매|청산|설정|조정|적용)(?:을|를)?\s?할){_CAN}")
_WONDERS = re.compile("어디|어떻게|어떤|언제|왜|뭐|뭘|무엇|무슨|얼마|몇")
_SHALL = re.compile(rf"(?<![가-힣])(?P<verb>{'|'.join(v for v in _DOABLE if v not in ('볼', '살', '팔', '만들'))}|(?:추가|변경|삭제)?할)까요?[\s?.!~]*$")


def tidy(text: str) -> str:
    """길게 이어진 빈칸을 하나로 줄인다. 낱말 사이의 빈칸을 건너뛰는 규칙이 많아서, 빈칸이 수백 개면 답하는 데 몇 분씩 걸린다.
    정중하게 부탁하는 말은 "-해 주세요"로 적는다."""
    text = _KINDLY.sub(" 주세요", _GAP.sub(lambda gap: "\n" if "\n" in gap[0] else " ", text.replace("\r\n", "\n")))
    return _ABLE.sub(lambda found: _please(found, text), text)


def _please(found: re.Match[str], text: str) -> str:
    """ "몇 주까지 살 수 있나요?"는 사 달라는 말이 아니다."""
    asks = _WONDERS.search(re.split(r"[.!?\n]", text[: found.start()])[-1])
    does = f"{found['noun'] or ''}해" if found["verb"].endswith("할") and found["verb"] not in _DOABLE else _DOABLE[found["verb"]]
    return found[0] if asks else f"{does} 주세요"


def wondered(text: str) -> str:
    """ "손절을 3%로 바꿀까?"처럼 할지 말지 묻는 말이면, 그대로 하라는 말로 고쳐 돌려준다. 아니면 빈 글자다."""
    found = _SHALL.search(text)
    if not found or _WONDERS.search(text):  # "몇 %로 할까?"
        return ""
    verb = found["verb"]
    return f"{text[: found.start()]}{_DOABLE.get(verb) or f'{verb[:-1]}해'} 줘"


def as_sentences(text: str, as_block: bool = False) -> str:
    for typed, meant in _TYPOS:  # "3배루", "오를떄"
        text = typed.sub(meant, text)
    text = _ARROW.sub(lambda found: f"{found['old']}에서 {found['new']}{ending(found['new'], '으로/로')}", text)
    text = _WATCHED.sub(r"장 시작 \1 뒤부터", _FORMULA.sub(" → ", _WRONG.sub("", text.strip())))
    if _DRAWS_LINES.search(text) and not _NOT_LINES.search(text):
        for pattern in _AVERAGES:
            text = pattern.sub(_each_average, text)
    text = _CHAT.sub(lambda found: found[0] if _ASKED.search(found[0]) else "", text.strip()) or text.strip()
    text = _PAIRED.sub(_exits, _untabled(_unfolded(text)))
    for named in (_CHOSEN, _BOUGHT_IS):
        text = named.sub(lambda found: f"{josa(found[1], '은/는')} ", text)
    lines = _BULLET.sub("", _bracketed(text))
    if drawn := _DRAWN.match(lines):
        return "\n".join(f"{row.strip()} {_DRAWS[drawn['verb']]}" for row in drawn["rows"].splitlines() if row.strip())
    lines = _LINED.sub(lambda m: f"{m['at'] or m['said']}에 가로선 그려 줘", lines)
    listed, memo = len(_BULLET.findall(text)) > 1, _memo(lines)
    text = memo or _HANGING.sub(r"\1 ", _gathered(lines))
    head = None if memo else _HEAD.match(text)
    if head and head.end() < len(text):
        act, text = _THEN.search(head[0]), text[head.end():]
        if act:  # "아래 조건이 맞으면 알려 줘: 3% 오르고 거래량 3배 이상"
            rows = [row.strip() for row in text.splitlines()]
            below = list(takewhile(lambda row: row and not _starts(row), rows))
            return "\n".join([f"{_condition(_joined(below))} {act['act'].strip()}", as_sentences("\n".join(rows[len(below):]))]).strip()
    labels = [(match, _kind(match["label"])) for match in _LABEL.finditer(text)]
    plain = listed and len(_PLAIN.findall(text)) > 1  # "- 종목 한화시스템 / - 수량 10주"
    if not plain and not any(kind for _, kind in labels):
        text = re.sub(rf"[ \t]*[;/|][ \t]*(?={_TAG})", "\n", text)  # "색: 초록색 / 익절: 4%"
        text = _LABEL.sub(lambda m: f" {m['label']} ", text).strip()  # "기아: 손절 2%"
        return _run_on(text.splitlines()) if listed else text
    text = _PLAIN.sub(r"\1: ", text)
    found = [(match, _kind(match["label"])) for match in _LABEL.finditer(text)]
    # "종목: 기아 / 손절: 2% / 종목: 현대차 / 손절: 3%"처럼 종목마다 묶어 적었으면 묶음마다 그 종목의 이야기다
    blocks = [match.start() for match, kind in found if kind == "target"]
    if len(blocks) == 1 and not {kind for _, kind in found} & {"when", "buy", "act", "time"} and not as_block:  # "종목: 기아 / 손절: 2%"
        return _about(text)
    if len(blocks) > 1 and blocks[0] == found[0][0].start():
        return "\n".join(_about(text[start:end]) for start, end in zip(blocks, [*blocks[1:], len(text)], strict=True))
    told, left = defaultdict(list), [text[: found[0][0].start()]]
    for (match, kind), after in zip(found, [match.start() for match, _ in found[1:]] + [len(text)], strict=True):
        line, rest = _split_line(text[match.end() : after])
        if kind == "when" and _SIZED.search(line):  # "진입: 10시 30분, 삼성전자 10주"
            kind = "buy"
        told[kind].append(line) if kind and line else left.append(f"{match['label']} {line}")
        # "조건 1: … 조건 2: …" 뒤의 "조건 1, 2 모두 만족하면 한미반도체 10주 매수"는 그 조건들의 할 일이다
        met = next((row for row in rest.splitlines() if _ALL_MET.match(row) and _DOES.search(row)), "") if told["when"] else ""
        if met:
            told["act"].append(_ALL_MET.sub("", met))
        left.append(rest.replace(met, "", 1))
    if not told["when"]:  # 이름표들 사이에 조건만 적은 줄
        lines = [line.strip() for part in left for line in part.split("\n")]
        told["when"] = [_joined(bare)] if (bare := [line for line in lines if _is_bare(line)]) else []
        left = [line for line in lines if line not in bare]
    return "\n".join(s for s in [_doing(told), *_others(told), *(part.strip(" \t\n,;/|") for part in left)] if s)


def _memo(text: str) -> str:
    """사는 조건과 손절, 익절만 짧게 적은 글을 한 줄에 하나씩, 이름표를 붙인 글로. 그런 글이 아니면 빈 글자다.

    한 줄로 이어 읽으면 "3% 상승 / 손절 2%"의 3%가 손절할 때로 읽히고, 뒤의 익절이 사는 조건이 되기도 한다.
    """
    text, exits, out, at = _MEMO_NONE.sub("\n", text), [], [], 0
    for found in _MEMO_EXIT.finditer(text):
        rule, rate, way = found["first"] or found["last"], found["rate"] or found["rate2"], found["way"] or found["way2"] or ""
        against, wrong = (rf"\+|.*(?:{_GAINS})", "오르면") if rule == "손절" else (rf"-|.*(?:{_LOSES})", "떨어지면")
        exits.append(f"{rule} {rate.lstrip('+-')}%" + (f" {wrong}" if re.match(against, rate + way) else ""))  # "손절 5% 상승"은 뒤에서 어느 쪽인지 되묻는다
        out += [text[at : found.start()], exits[-1]]
        at = found.end()
    lines, kinds = [line.strip(" \t,;/|.") for part in [*out, text[at:]] for line in _MEMO_NEXT.split(part)[::2]], []  # 사이마다 이름표도 끼어 나온다
    for n, line in enumerate(lines):
        buy, label, heading = _MEMO_BUY.fullmatch(line), _LABEL.match(line), _kind(line.rstrip(" :："))
        kind = "size" if _SIZED.search(line) else _kind(label["label"]) if label else ""
        if buy and kind != "size" and (buy["colon"] or _BARE.search(buy["when"]) or _ENDED.search(buy["when"])) and not _NOT_NAMES.fullmatch(buy["name"] or ""):
            kind = _kind(buy["head"])
            lines[n] = f"{'종목: ' if buy['name'] else ''}{buy['name'] or ''}\n{buy['head']}: {buy['when']}".strip()
        elif _MEMO_BOUGHT.fullmatch(line):
            kind = "buy"
        elif heading == "sell" and lines[n + 1 :] and lines[n + 1] in exits:  # "매도: 손절 2% 익절 5%"의 "매도:"
            lines[n] = ""
        elif heading:
            return ""  # 이름표의 값을 아랫줄에 적었다. _gathered 가 모은다
        kinds.append(kind)
    return "\n".join(filter(None, lines)) if exits and kinds.count("buy") <= 1 and {"buy", "when"} & {*kinds} else ""


def _each_average(found: re.Match[str]) -> str:
    """ "이평선 5 20 60"을 "5봉 평균, 20봉 평균, 60봉 평균"으로. 선마다 하나씩 그린다."""
    what = "지수평균" if found["what"].startswith("지수") else "평균"
    lines = ", ".join(f"{bars}{unit or '봉'} {what}" for bars, unit in re.findall(r"(\d+)\s?([봉분])?", found["bars"]))
    return f"{lines} {found.groupdict().get('act') or ''}".rstrip()


def _kind(label: str) -> str:
    return next((kind for kind, words in _KINDS.items() if words.fullmatch(label.strip())), "")


def _split_line(text: str) -> tuple[str, str]:
    """이름표가 가리키는 글은 그 줄의 끝까지다."""
    line, _, rest = text.partition("\n")
    return line.strip(" \t,;/|"), rest


def _about(block: str) -> str:
    first, *more = sorted(_LABEL.finditer(block), key=lambda label: _kind(label["label"]) != "target")
    more = [label for label in more if label.start() > first.start()]
    name, _ = _split_line(block[first.end() : more[0].start() if more else len(block)])
    said = [line for line in as_sentences(block, as_block=True).splitlines() if line != f"종목 {name}"]
    return "\n".join(line if name in line else f"{name} {line}" for line in said) or f"종목 {name}"


# ---- 표, 제목, 번호를 이름표로 ---------------------------------------------------------


def _untabled(text: str) -> str:
    """두 칸짜리 표 "종목 | 현대차"를 "종목: 현대차"로. 첫 칸이 이름표인 줄이 둘은 있어야 표로 본다."""
    rows = list(_ROW.finditer(text))
    whole = len(_RULED.sub("", text).strip().splitlines()) == len(rows)  # 모든 줄이 두 칸이면 첫 칸이 종목이어도 표다
    if not (whole and (len(rows) > 1 or text.strip().startswith("|"))) and sum(
            bool(_kind(row["label"]) or _EXIT.fullmatch(row["label"])) for row in rows) < 2:
        return text
    return _ROW.sub(lambda row: "" if row["label"] in _HEADER else f"{row['label']}: {row['value']}", _RULED.sub("", text)).strip()


def _unfolded(text: str) -> str:
    """칸이 셋 이상인 표를 두 칸짜리로 편다. 비고 칸은 빼고, "종목 | 기아 | 수량 | 5주"는 두 줄로 나눈다.

    첫 줄이 모두 이름표면 그 아래는 줄마다 한 묶음이다: "종목 | 수량 | 손절" 아래의 "기아 | 5주 | 1%".
    """
    def named(cell: str) -> bool:
        return bool(_kind(cell) or _EXIT.fullmatch(cell))

    rows = [[cell.strip() for cell in re.split(r"[|\t]", line.strip().strip("|"))] for line in _RULED.sub("", text).strip().splitlines()]
    head = rows[0] if rows else []
    if len(head) < 3 or any(len(row) != len(head) for row in rows):
        return text
    if len(head) == 3 and head[0] in _HEADER and head[2] in _REMARKS:
        return "\n".join(f"{row[0]} | {row[1]}" for row in rows[1:])
    if len(head) % 2 == 0 and all(named(cell) for row in rows for cell in row[::2] if cell):
        return "\n".join(f"{row[at]} | {row[at + 1]}" for row in rows for at in range(0, len(row), 2) if row[at])
    if len(rows) < 2 or not all(map(named, head)):
        return text
    return "\n\n".join("\n".join(f"{label}: {cell}" for label, cell in zip(head, row, strict=True) if cell) for row in rows[1:])


def _exits(found: re.Match[str]) -> str:
    second = "손절" if found["first"] == "익절" else "익절"
    return f"{found['first']}: {found['one']}%\n{second}: {found['two']}%"


def _bracketed(text: str) -> str:
    """ "[종목] 삼성전자"는 이름표이고, 목록의 맨 앞에 홀로 적은 "[눌림목 매매]"는 전략의 이름이다."""
    def label(found: re.Match[str]) -> str:
        valued = found[0].lstrip()[0] in "[【" and text[found.end() : found.end() + 1] not in ("", "\n")  # "[슬리피지] 1%"
        if _kind(found["label"]) or _EXIT.fullmatch(found["label"]) or valued:
            return f"{found['label']}: "
        alone = found.start() == 0 and text[found.end() : found.end() + 1] == "\n" and _LABEL.search(text, found.end())
        return f"전략 이름: {found['label']}" if alone else found[0]
    return _BRACKET.sub(label, text)


def _gathered(text: str) -> str:
    """ "매수 조건" 아래에 한 줄씩 적은 것을 그 이름표의 값으로 모은다."""
    lines, out = [line.strip() for line in text.split("\n")], []
    while lines:
        label = lines.pop(0)
        kind = _kind(label.rstrip(" :："))
        below = list(takewhile(lambda line: line and not _starts(line), lines)) if kind else []
        if not below:
            if kind != "sell" or not lines or not _EXIT.match(lines[0]):  # "매도 조건" 아래에 "손절 2%", "익절 5%"를 적었으면 그 줄들로 충분하다
                out.append(label)
            continue
        values = [_joined(below)] if kind == "when" else below if kind == "sell" else [" ".join(below)]
        out += [f"{label.rstrip(' :：')}: {value}" for value in values]
        del lines[: len(below)]
    return "\n".join(out)


_HEADING = re.compile(r"(?:손절|익절)\s|(?:손절|익절|목표|슬리피지|(?:하루|일일) (?:최대 )?(?:손실|매수)|봉)[가-힣 ]{0,8}$")


def _starts(line: str) -> bool:
    """새 이름표로 시작하는 줄인지."""
    return bool(_LABEL.match(line) or _PLAIN.match(line) or _kind(line) or _HEADING.match(line))


# 조건이 아니라 값을 정하는 줄: "손절 2%", "기아 익절 4%", "슬리피지 1%", "하루 손실 한도 3만원"
_SETS = re.compile(r"(?:[가-힣A-Za-z&]+\s)?(?:손절|익절|목표|슬리피지|(?:하루|일일)\s(?:최대\s)?(?:손실|매수))")


def _run_on(lines: Sequence[str]) -> str:
    """번호를 매겨 적은 "거래량 4배 이상", "20분 신고가", "20주 매수"는 한 문장이다. 조건만 적은 줄들을 할 일을 적은 줄에 잇는다."""
    out, bare = [], []
    for line in map(str.strip, lines):
        if _is_bare(line):
            bare.append(line)
            continue
        if bare and not _SETS.match(line):
            act = _ANY_MET.sub("", _ALL_MET.sub("", line))
            line = f"{_condition(' 또는 '.join(bare) if _ANY_MET.match(line) else _joined(bare))} {act}" + (" 사 줘" if _SIZED.search(act) else "")
            bare = []
        out.append(line)
    return "\n".join([*out, *bare])


def _is_bare(line: str) -> bool:
    """조건만 적은 줄인지. "익절 2.5% 손절 1%"는 조건이 아니다."""
    return bool(_BARE.search(line)) and not (
        _DOES.search(line) or _RATE.fullmatch(line) or _EXIT.search(line) or _SETS.match(line))


_LEVEL = re.compile(r"(?:신고가|신저가)$")  # "신고가, 3% 상승"은 신고가보다 3% 위로 읽힌다


def _joined(parts: Sequence[str]) -> str:
    """조건들을 한 문장으로 잇는다. "그 후 10분 안에 …"의 앞은 "…이면"으로 끝나야 한다."""
    out = ""
    for part in parts:
        if out:
            out = f"{_condition(out)} " if _AFTER.match(part) else f"{out}이고 " if _LEVEL.search(out) else f"{out}, "
        out += _AFTER.sub("", part, count=1)
    return out


# ---- 문장으로 ----------------------------------------------------------------------


def _doing(told: Told) -> str:
    """언제 무엇을 할지를 이루는 이름표들을 한 문장으로. 할 일을 따로 적지 않았으면 사라는 말이다."""
    refused = any(_NO.match(text) for text in told["buy"]) or any(_NOT_BUYING.search(text) for text in told["act"])
    told["buy"] = [text for text in told["buy"] if not _NO.match(text)]
    acts, whens = [_NOT_BUYING.sub("", text) for text in told["act"]], []
    timed = [text for text in told["buy"] if _BARE.search(text) or _ENDED.search(text)]  # "매수: 5분선이 20분선 상향돌파"
    told["buy"] = [text for text in told["buy"] if text not in timed]
    for text in ", ".join(told["when"] + timed).split(", ") if told["when"] or timed else []:
        if timely := _TIMELY.fullmatch(text):
            told["time"].append(timely["part"])
        else:
            whens.append(text)
    when = _joined(whens)
    if (both := _WITH_ACT.fullmatch(when)) and _DOES.search(both["act"]):  # "조건: 4% 넘게 빠지면 알려 줘"
        when = both["when"]
        acts.append(both["act"])
    told["alert"], yes = [t for t in told["alert"] if not _YES.match(t)], any(_YES.match(t) for t in told["alert"])
    time, target, size, act = " ".join(told["time"]), " ".join(told["target"]), " ".join(told["size"]), " ".join(acts)
    if not (when or told["buy"] or act):
        return "\n".join([f"{time}에만 사 줘"] * bool(time) + [f"종목 {target}"] * bool(target) + [f"수량 {size}"] * bool(size) + ["살 때 알려 줘"] * yes)
    buys = not refused and (not act or _BUYS.search(act) is not None)
    if yes and not buys and not act:
        act = "알려 줘"
    parts = [f"{time}에" if time else "", josa(target, "이/가") if target and not buys else "", _condition(when),
             josa(target, "을/를") if target and buys else "", *told["buy"], size, act]
    said = " ".join(part for part in parts if part) + (" 사 줘" if buys and not _BUYS.search(act) else "")
    return f"{said}. 살 때 알려 줘" if yes and buys else said


_HELD = re.compile(r"\s?(?:이내|까지|뒤|후|지나면|경과)?(?:에)?\s?(?:매도|청산|정리)?$")  # "30분 이내", "30분 후 매도"


def _others(told: Told) -> list[str]:
    return [*(_sold(part) for text in told["sell"] for part in _EITHER.split(text)),
            *(f"산 지 {_HELD.sub('', text.removeprefix('최대')).strip()}이 지나면 팔아 줘" for text in told["hold"]),
            *(f"{_condition(text)} 알려 줘" for text in told["alert"] if not _NO.match(text)),
            *(f"전략 이름을 “{name}”{ending(name, '으로/로')} 바꿔 줘" for name in told["name"])]


def _sold(text: str) -> str:
    """파는 때 하나. "수익률 3%", "-3%"는 익절과 손절이다."""
    if rate := _RATE.fullmatch(text):
        loses = rate["sign"] == "-" or (rate["word"] or rate["after"] or "").startswith("손")
        return f"{'손절' if loses else '익절'} {rate['rate']}"
    if text == "당일":
        return "당일 청산"
    return f"{text}에 팔아 줘" if _MOMENT.search(text) else f"{_condition(text)} 팔아 줘"


def _condition(text: str) -> str:
    """ "3% 상승, 거래량 3배 이상"을 "…이면"으로 끝나게 한다."""
    text = text.strip().rstrip(".")
    if not text or _ENDED.search(text):
        return text
    if ending := next((ending for ending in _NOMINAL if text.endswith(ending)), None):
        return text.removesuffix(ending) + _NOMINAL[ending]
    return f"{text}하면" if _NOUN_VERB.search(text) else josa(text, "이면/면")
