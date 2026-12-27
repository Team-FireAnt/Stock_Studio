"""물음에서 종목과 테마의 이름을 찾는다. 이름이 올 자리에 있는데 모르는 말도 여기서 찾는다."""
from __future__ import annotations

import re

from . import ask_words as words
from .ask_times import FIXED, PERIODS
from .facts import Facts
from .names import Names

# 이름이 오는 자리: "○○ 주가 알려 줘", "○○은 왜 올랐어", "○○랑 같이 움직여?", "○○ 관련주", "○○ 공시".
# 그 자리에 오지만 이름이 아닌 말은 COMMON 이고, NOT_NAMES 는 "나온 공시"처럼 꾸미는 말의 끝이다
_PRICE_OF = (r"\s*([가-힣A-Za-z0-9&]{2,20}?)(?:의)?\s?(?:주가|시세|현재가)(?:는|가|를|이|은)?\s?(?:좀\s?)?"
             r"(?:알려|얼마|어때|보여|궁금|말해|몇|[?.!]|$)")
_WHY_OF = r"\s*([가-힣A-Za-z0-9&]{2,20}?)(?:은|는|이|가)\s?(?:왜|얼마|어때|올랐|내렸|떨어졌)"
_BARE_OF = r"\s*([가-힣A-Za-z0-9&]{2,20}?)\s(?:왜|올랐|내렸|떨어졌|빠졌)"  # "삼성 왜 올랐어?"
_WITH_OF = r"\s*([가-힣A-Za-z0-9&]{2,20}?)(?:이랑|랑|하고|과|와)\s"
_TO_OF = rf"\s*([가-힣A-Za-z0-9&]{{2,20}}?)(?:에게?|한테)도?\s?(?:\S+\s)?{words.GIVES}"  # "삼성에도 납품해?"
# 두 글자 이름의 뒤에 붙여 쓴 말: "하닉오늘얼마야", "삼전왜떨어졌어"
_GLUED = re.compile(r"\S\S(?=오늘|어제|지금|요즘|주가|시세|종가|얼마|왜|공시|뉴스)")
_THEME_START = r"([가-힣A-Za-z0-9]{2,12})주(?=[들에를가는은의도\s?]|$)"  # "반도체주"
_THEME_OF = r"([가-힣A-Za-z0-9&·]{2,12})\s?(?:관련\s?주(?![요문])|관련\s?(?:종목|회사|기업|업체)|테마(?=\s|주|$)|수혜주)"
STOCK_OF = (r"(?<![가-힣A-Za-z0-9])(?!이번|지난|저번|다?다음|대장|주도|수혜|우[선량]|배당|급[등락]|테마|관련|자사|대주|실권)"
            rf"([가-힣A-Za-z0-9]{{2,10}})(?:{words.IS_OF}|주\S?\s?(?:(?:뭐|어디|어떤\s?[게거])\S*\s?있|알려|보여|목록|추천"
            r"|(?:오늘\s?)?(?:왜|다\s|모두|전부|어때|어땠|얼마나|올랐|떨어졌)))")  # "2차전지주야?", "로봇주 뭐 있어?", "은행주 다 올랐네"

# 이름이 올 자리에 있어도 이름이 아닌 낱말
COMMON = (r"오늘|지금|현재|최근|요즘|요새|이번|어제|내일|매일|그날|전날|방금|아까|장중|실시간|하루|아침|오전|오후|마감|회사|종목|주식|기업|전체|시장|업종|테마|섹터"
          r"|코스피|코스닥|지수|주가|시세|가격|거래량|공급사|고객사|협력사|경쟁사|대장주|관련주|보통주|우선주|국내|해외|미국|정확한|이거|저거|그거|여기|갑자기|도대체|혹시"
          r"|평균|평소|평상시|보통|이상|이하|미만|초과|넘게|무슨|어떤|어느|이런|같은|다른|우리|관련|전부|모든|모두|새로운|최신|신규|속보|특징주|마지막|제일|가장|목표|적정|그리고"
          r"|(?:거래|체결)\s?(?:가격|가)|왔다\s?갔다|오르락\s?내리락|바닥|꼭대기|천장|개장|오픈|정규장|시간외|프리마켓|애프터마켓|전자|거래소|인터넷|경제|증권|신문|얘네|이것|그것|사람들?|다들|(?:어디|누구|언제|얼마)\S*")
# 뺀 채로 읽어도 물음의 뜻이 같은 낱말
PLAIN = (r"최대|최고|필요|좀|쫌|총|딱|또|더|다|잘|막|걍|그냥|일단|우선|먼저|다시|아직|벌써|이미|계속|자꾸|맨날|항상|매번|보통|평소|평균|대체|대체로|거의|완전|엄청|너무|매우|아주|되게|겁나"
         r"|진짜|정말|과연|아니|근데|그런데|그럼|그러면|그래서|글고|그래|그니까|그러니까|솔직히|정확히|정확하게|대략|대충|쯤|주당|개당|하나|한\s?주|한주|한번|이렇게|그렇게|저렇게"
         r"|왜케|왜|왜이리|이리|이케|뭐[가는]?|뭔|뭘|뭣|무엇|누가|누구|어디|언제|얼마|얼마나|몇|얘|쟤|걔|이게|그게|저게|이건|그건|거기|이놈|[이그저]만큼"
         r"|나는|내가|저는|제가|저희|새로|따로|서로|사람|사람들|다들|형들|님들"
         r"|이|그|저|그동안|그때|이때|이맘때|다음|다음날|그다음|[주초말전뒤후때중안밖날쪽](?:에|에서|에는|엔|에도)|동안|사이|정도|내내|만에|있어|없어|시점|현시점|처음|거래|매매|퍼센트|프로"
         r"|원|주|배|개|번|등락률|등락|수익률|많이|같이|조금|얼마큼|얼만큼|기준|대비|비해|종목명|코드|월|년|일"
         r"|각각|각기|유독|한참|한창|살짝|겨우|고작|결국|역시|설마|둘다|남들|안녕\S*|저기|여러분|선생님|형님|행님|질문|있잖아|봐봐"
         r"|존나|졸라|시발|씨발|아오|아놔|어휴|에휴|에이|하아|하이|와씨|젠장|미친|대박|레알|리얼|제발")
NOT_NAMES = r"(?:[은는던한할된될온뜬난린른진인운]|이?랑|하고|[과와의에도만서고면지게로])$"


# ---- 아는 이름 --------------------------------------------------------------------


def stocks_in(names: Names, text: str) -> list[str]:
    """글에 나온 종목들. 나온 차례대로, 되풀이된 것도 그대로 준다."""
    return names_in(names, text)[0]


def names_in(names: Names, text: str) -> tuple[list[str], list[str], str]:
    """글에 나온 종목들과 테마들, 그리고 종목의 이름을 ○로 바꾼 글. "현대차랑"의 "대차"를 다른 낱말로 읽지 않게 한다."""
    stocks: list[str] = []
    themes: list[str] = []
    text = text.replace(words.NAME, " ")  # 물음에 적힌 ○은 이름이 있던 자리가 아니다
    # 이렇게 긴 수나 낱말은 없다. 그대로 두면 정규식마다 글자를 하나씩 옮겨 가며 다시 훑느라 서버가 멈춘다
    text = re.sub(r"(\S{40})(?=\S)", r"\1 ", re.sub(r"\d{16,}", " ", text))
    for short, full in words.READ_AS:
        text = re.sub(short, full, text)
    at, plain, read = 0, "", re.sub("한테|에게", "에 ", text)  # "기아한테". 두 글자 이름은 아는 조사가 붙어야 알아듣는다
    while at < len(text):
        hit = names.at(read, at)
        if not hit and _GLUED.match(read, at) and (hit := names.at(f"{read[: at + 2]} {read[at + 2:]}", at)):
            text, read = (f"{each[: at + 2]} {each[at + 2:]}" for each in (text, read))
        if hit:
            (stocks if hit.kind == "stock" else themes).append(hit.key)
        end = hit.end if hit else at + 1
        plain += words.NAME if hit and hit.kind == "stock" else text[at:end]
        at = end
    return stocks, themes, plain


def with_preferred(facts: Facts, page: str, said: list[str], text: str) -> tuple[list[str], str]:
    """ "우선주"나 "○ 우선주"를 그 회사의 우선주를 부른 것으로 읽는다. 우선주가 없는 회사면 그대로 둔다."""
    hit = re.search(rf"({words.NAME})?의?\s?우선주", text)
    n = text[: hit.start()].count(words.NAME) if hit else 0
    others = facts.preferred(said[n] if hit[1] else page) if hit else []
    if not others:
        return said, text
    return [*said[:n], others[0], *said[n + bool(hit[1]):]], text[: hit.start()] + words.NAME + text[hit.end():]


def themes_among(facts: Facts, text: str) -> list[str]:
    """ "HBM에서 몇 등이야?"나 "반도체 장비 중에"처럼 테마의 이름 뒤에 그 안을 가리키는 말이 온 것."""
    after = (rf"\s?(?:에서|중에|중\s|내에서|안에서|쪽|대장주|주도주|{words.IS_OF}"
             r"|(?:은|는|이|가|도)?\s?(?:오늘\s?)?(?:왜|어때|어땠|다\s|얼마나|올랐|떨어졌)|\S?\s?(?:누가\s?)?만[드들])")
    for word, themes in facts.theme_words().items():
        called = r"\s?".join(map(re.escape, word.split()))
        if re.search(rf"(?<![가-힣A-Za-z])(?i:{called}){after}", text):
            return themes
    return []


def themes_like(names: Names, text: str) -> list[str]:
    """ "반도체 관련주"나 "반도체주"처럼 앞부분만 말한 테마들."""
    hit = re.search(_THEME_OF, text) or re.search(_THEME_START, text)
    return [name for name in names.themes if hit and name.startswith(hit[1])]


# ---- 모르는 이름 -------------------------------------------------------------------


def lost_stock(names: Names, text: str) -> str:
    """종목의 이름이 올 자리에 있지만 종목명에 없는 말. 없으면 빈 글."""
    ahead = rf"^\s*(?:(?:{COMMON}|주|달)(?:이랑|하고|\S)?\s+)+"
    text = re.sub(ahead, "", text)  # "요즘 ○○ 주가"의 "요즘"이나 "이번 달이랑"은 건너뛴다
    places = [_PRICE_OF, _WHY_OF, _TO_OF, _BARE_OF] if words.NAME not in text else []  # 이름을 하나 찾았으면 그 종목의 시세를 물은 것이다
    if re.search(rf"{words.BETWEEN}|{words.COMPARED}", text):
        places.append(_WITH_OF)
    place, word = next(((pattern, hit[1]) for pattern in places if (hit := re.match(pattern, text))), ("", ""))
    if not word or not_a_name(names, word) or place == _BARE_OF and re.fullmatch(PLAIN, word):
        return ""
    # "외계인은 왜 올랐어"나 "중국에도 납품해?"처럼 이름이 아닐 수 있다
    return word if place == _PRICE_OF or place == _WITH_OF or names.similar(word) else ""


def lost_theme(names: Names, text: str) -> str:
    """테마의 이름이 올 자리에 있지만 저장된 테마에 없는 말. 없으면 빈 글."""
    hit = re.search(_THEME_OF, text) or re.search(STOCK_OF, text)
    return hit[1] if hit and not not_a_name(names, hit[1]) else ""


def not_a_name(names: Names, word: str) -> bool:
    """종목이나 테마, 종류의 이름이 아니라고 아는 말."""
    if re.fullmatch(rf"(?:{COMMON}|이|그|저|장)+자?|\d+\D{{1,2}}", word) or re.search(NOT_NAMES, word):  # "5일 주가"
        return True
    if stocks_in(names, word) or word not in FIXED and any(pattern.match(word) for pattern, _ in PERIODS):
        return True
    return bool(words.topics(word)) or any(re.search(pattern, word) for _, pattern, _ in words.MISSING)
