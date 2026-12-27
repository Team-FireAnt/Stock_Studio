"""물음에서 이름씨를 찾는다: "수출 얼마나 해?"의 수출, "TC 본더 공급사"의 TC 본더.

모르는 낱말을 물었는데 다른 것으로 답하면 그 낱말의 답처럼 읽힌다. 그래서 모르는 낱말을 찾아 모른다고 말한다.
"""
from __future__ import annotations

import re

from ..alchemy.korean import josa
from . import ask_words as words
from .ask_hours import HOURS_OF_DAY, VAGUE
from .ask_names import COMMON, PLAIN
from .ask_times import TIMES

# 어떤 물건인지 가리키지 않는 말: "장비 누가 대?", "주요 고객사"
_GOODS = r"자동차|차량|부품|장비|소재|원료|재료|자재|제품|물건|설비|반도체|주요|핵심|주력|대표|최대|메인|직접|주로"
# 바로 앞의 낱말이 물은 것인 말: "점유율 얼마야?", "특허 몇 개야?", "양산은 언제야?"
_ASKS = r"얼마(?!\s?전)|몇\s?(?!시)\S|언제|어때|어땠|어(?:떻게|케)\s?[되됐돼됨]|때문|땜에|덕분|탓"
# 앞의 낱말이 이름씨라고 알 수 있을 때만 물은 것으로 보는 말: "디램 가격은 왜 올랐어?".
# 움직임을 물은 말(_MOVED)이면 물음의 첫 낱말은 조사가 없어도 이름씨로 본다. 모르는 회사의 이름일 때가 많다: "외계인 왜 올랐어?"
_MOVED = r"왜|올랐|올라|내렸|떨어졌|빠졌"
_ASKS_TOO = r"늘었|줄었|알려|보여|궁금"
# "얼마나 수출해?"의 수출
_HOW_MUCH = r"얼마(?:나|를|만큼)?\s(?:\S+\s)?([가-힣]+[^\W야지게고면서도려])(?:하|해|했|할|한|되|됐|돼|된|됨|함)(?![가-힣]{3})"
_IS_IT = r"(?<![가-힣○])([가-힣A-Za-z]{2,}?)(?<!이)(?<!움직)(?:이야|야|이에요|예요|인가요?|임)\W*$"  # "하이닉스 독점이야?"의 독점
_ENDINGS = (r"(?:들)?(동안|정도|내내|에서[는도]?|에[는도]?|으?로[는도]?|한테|에게|까지|부터|보다|처럼|만큼|만에|이?랑|하고|과|와|은|는|이|가|을|를|도|의|만|요|좀|이?나|들)$")
_ADJUNCT = r"에서.?|에.?|으?로.?|한테|에게|까지|부터|보다|처럼|만큼|만에"  # 이 조사가 붙은 말은 물은 것이 아니라 곁들인 말이다
_AND = r"이?랑|하고|과|와"
# 끝의 "가"나 "나"가 조사가 아닌 말
_WHOLE = r"(?:호|공모|발행|기준|평균|행사|전환|매[수도]|분양|출고|판매|정|원|단|청약)가$|코로나$"
# 뒤의 말을 꾸미기만 하는 이름씨: "디램 가격", "신제품 반응"
_HEADS = (r"가격|시세|값|단가|금액|액수|비율|수|수량|개수|규모|크기|수준|정도|상황|상태|현황|흐름|분위기|동향|추이|추세|변화|움직임|반응|소식|이슈|문제|결과|날짜|일정"
          r"|시기|시간|시각|기간|날|때|이유|원인|영향|얘기|이야기|차트|그래프|합계|느낌|모습|효과|의미|뜻|내용|정보|자료|기록|데이터|숫자|수치|물량|건")
# 앞 문장이 끝난 말. 여기서 더 앞은 다른 이야기다
_JOINS = (r"(?:(?<![재광창])고|(?<![화측액])면|서는|(?<![계약])서|니까|데|지만|다가?|네|냐|(?<!선)거|게|던|중|뒤|후|[았었렸졌났갔왔했됐]\S{0,2})$")
_MODIFIES = r"(?:[은는던한할된될온뜬난린른진인운간친킨낸준]|[았었였렸졌났갔왔했됐쌌샀컸섰탔]을|[열닫]릴)$"
_VERBAL = r"(?:하|되|있|없|시키|만드|나오|오르|내리|움직이|떨어지|빠지|뛰|따라가|보이|겹치|나가|들어가|맡)는$"  # "같이 움직이는 종목"의 움직이는
_ADVERB = r"(?:[^무]게|히|껏|토록|듯이?|같이|씩|째|마다|마자)$"  # 이름씨가 아니라 움직임을 꾸미는 말의 끝
_NOUN_END = r"(?:[율률량액값수비]|잔고)$"  # 조사가 없어도 물은 것이 틀림없는 이름씨의 끝: "가동률 알려 줘"
# 뜻을 아는 낱말 모두
_READ = re.compile("|".join([
    *(pattern for _, pattern in words.TOPICS), *(pattern for _, pattern, _ in words.MISSING), TIMES.pattern,
    *(pattern.pattern for pattern, _, _ in HOURS_OF_DAY), VAGUE, words.VENUES, words.AFTER_HOURS, words.BEFORE_OPEN,
    words.PROFIT, words.SAID_UP, words.SAID_DOWN, words.STANDING, words.COMPARED, words.APART, words.BETWEEN,
    words.RUNS, words.SWINGS, words.WIDEST, r"비[쌌쌀싸싼]|대비|(?:정규|국|본|주식시?|개|폐)장", COMMON]))


def unread(text: str) -> str:
    """물은 것인데 알아듣지 못한 낱말이 있으면 그렇다는 문장. "수출 얼마나 해?"의 수출이다. 없으면 빈 글."""
    text = re.sub(r"(상장|발행)된?\s(?=주식)", r"\1", text)  # "상장 주식 수 알려 줘"의 상장은 따로 물은 것이 아니다
    for hit in re.finditer(rf"({words.BECAUSE})|({_ASKS})|({_MOVED})|{_ASKS_TOO}", text):
        before = re.split(r"[?!.,~…]", text[: hit.start()])[-1]
        noun = _noun_before(before, sure=bool(hit[1] or hit[2]), moved=bool(hit[3]))
        if noun:
            return (f"‘{noun}’ 때문인지는 이 답에 쓰는 자료로 알 수 없어요." if hit[1] else
                    f"{josa(f'‘{noun}’', '은/는')} 이 답에 쓰는 자료에서 찾지 못했어요.")
    did = re.search(_HOW_MUCH, text) or words.NAME in text and re.search(_IS_IT, text)
    lost = did and not _understood(did[1]) and not re.fullmatch(f"{PLAIN}|{COMMON}", did[1])
    return f"{josa(f'‘{did[1]}’', '은/는')} 이 답에 쓰는 자료에서 찾지 못했어요." if lost else ""


def item_in(text: str) -> str:
    """ "램프는 누가 대?"나 "TC 본더 공급사"에서 대는 물건. "부품"처럼 두루 쓰는 말이면 빈 글."""
    hit = re.search(rf"{words.SUPPLIERS}|{words.CUSTOMERS}|납품|공급(?!\s?계약)", text)
    inner = re.match(r"(?:누가|누구|어디|에|한테)\S*\s(?!거|것|꺼)(\S+)\s", hit[0]) if hit else None  # "누가 TC본더 납품해?"
    before = text[: hit.start()] if hit and hit[0][0] != "에" else ""  # "삼성에도 납품해?"의 삼성은 물건이 아니다
    before = f"{before} {inner[1]}" if inner else before
    noun = _noun_before(before, sure=True)
    while noun and re.fullmatch(_GOODS, noun):  # "노광 장비"의 노광
        before = before[: before.rindex(noun)]
        noun = _noun_before(before, sure=True)
    front = re.search(rf"([A-Za-z0-9]+)\s{re.escape(noun)}", before) if noun else None  # "TC 본더"
    return "" if re.search(_MODIFIES, noun) else f"{front[1]} {noun}" if front else noun


def _noun_before(text: str, sure: bool, moved: bool = False) -> str:
    """물은 말의 바로 앞에 있는 모르는 이름씨. sure 가 아니면 이름씨가 틀림없는 모양이거나, moved 이고 첫 낱말일 때만 고른다. 없으면 빈 글."""
    head = ""  # "디램 가격"의 가격처럼 뒤에 붙은 말
    for n, token in reversed(list(enumerate(text.split()))):
        word, ending = _bare(token)
        if words.NAME in word or re.search(f"{_JOINS}|{_VERBAL}", word + ending) or re.fullmatch(_ADJUNCT, ending):
            return ""
        plain = re.fullmatch(f"(?:{PLAIN}|{COMMON})(?:{re.escape(ending)})?", word + ending)
        if re.fullmatch(_HEADS, word):
            head = f"{word} {head}".strip()
        elif plain or len(word) < 2 or word[0].isdigit() or re.search(_ADVERB, word):
            continue
        elif not (_understood(word) or _understood(word + ending)):  # "체결강도"의 "도"는 조사가 아니다
            if head and not ending and re.search(_MODIFIES, word):  # "새로 나온 제품 반응"
                continue
            certain = sure or head or ending in ("은", "는", "이", "가", "도") or re.search(_NOUN_END, word) or moved and n == 0
            return f"{word} {head}".strip() if certain else ""
        elif not re.fullmatch(_AND, ending):
            return ""
    return ""


def _understood(word: str) -> bool:
    """물음의 갈래나 때, 없는 자료로 알아들은 말. "신주가격"처럼 아는 낱말이 섞였을 뿐인 말은 아니다."""
    return len(re.sub(_READ, "", word)) < 2


def _bare(word: str) -> tuple[str, str]:
    """ "점유율은"을 "점유율"과 "은"으로. 떼고 나면 한 글자인 "나이"나 "공모가"의 "가"는 조사로 보지 않는다."""
    word = re.sub(r"^[^\w○]+|[^\w○%]+$|[ㄱ-ㅎㅏ-ㅣ]", "", word)
    ending = None if re.search(_WHOLE, word) else re.search(_ENDINGS, word)
    short = word[:1] in "날값수때건뜻말쪽곳것거"  # "제일 비쌌던 날은"
    return (word[: ending.start()], ending[1]) if ending and (ending.start() > 1 or short) else (word, "")
