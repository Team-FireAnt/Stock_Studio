"""한국어 문장을 만드는 도구: 조사 고르기와 숫자 읽기 좋게 쓰기."""
from __future__ import annotations

import re
from collections.abc import Sequence
from decimal import Decimal

from ..contracts import MICRO

# 대문자는 글자를 하나씩 읽는다. 받침이 있는 알파벳(엘, 엠, 엔, 알)과 숫자(영, 일, 삼, 육, 칠, 팔). ㄹ 받침은 "로"가 붙는다
_ENDS = {"L": "ㄹ", "R": "ㄹ", "M": "ㅁ", "N": "ㄴ", "0": "ㅇ", "1": "ㄹ", "3": "ㅁ", "6": "ㄱ", "7": "ㄹ", "8": "ㄹ"}
# 소문자 낱말은 읽는 소리를 따른다. 시그널, 테이블 / 볼륨, 라인, 스톡, 타깃, 갭
_SOUNDS_L = re.compile("(?:l|[^aeiou]le)$")
_SOUNDS_FINAL = re.compile("(?:[mn]e?|ng|[aiou]ck|(?:^|[^aeiou])[aeiou][pbtc])$")
# 위의 규칙과 다르게 읽는 이름
_WORDS = {"NAVER": "", "S-Oil": "ㄹ", "LS ELECTRIC": "ㄱ", "SIMPAC": "ㄱ", "SOOP": "ㅍ", "E1": "ㄴ", "E8": "", "kosdaq": "ㄱ"}
_WORD = re.compile(f"(?<![0-9A-Za-z가-힣])({'|'.join(_WORDS)})$")
_TAIL = re.compile(r"(?<=\S)\([^()]*\)$|[^0-9A-Za-z가-힣%]+$")  # 괄호로 덧붙인 말과 기호는 읽지 않는다


def final_consonant(word: str) -> str:
    """마지막 글자의 받침. 없으면 빈 글자. ㄹ 이 아닌 받침은 어떤 것인지 가리지 않는다."""
    while not (known := _WORD.search(word)) and (tail := _TAIL.search(word)) and tail.start():
        word = word[: tail.start()]
    if known:
        return _WORDS[known[0]]
    last = word[-1:]
    if "가" <= last <= "힣":
        number = (ord(last) - ord("가")) % 28
        return "" if number == 0 else "ㄹ" if number == 8 else "ㄴ"
    if spoken := re.search("(?<![A-Z])[a-z]{2,}$", word):
        return "ㄹ" if _SOUNDS_L.search(spoken[0]) else "ㄴ" if _SOUNDS_FINAL.search(spoken[0]) else ""
    return _ENDS.get(last.upper(), "")


def josa(word: str, pair: str) -> str:
    """josa("한미반도체", "을/를") → "한미반도체를". 앞이 받침 있는 말에 붙는 조사다."""
    with_final, without = pair.split("/")
    final = final_consonant(word)
    if pair == "으로/로" and final == "ㄹ":
        return word + without
    return word + (with_final if final else without)


def named(name: str, pair: str) -> str:
    """named("volume", "은/는") → "'volume'은". 코드에 나온 이름을 문장에 넣는다."""
    return josa(f"'{name}'", pair)


def decimal(micro: int, places: int = 6) -> str:
    """1,234,500,000 → "1,234.5". 뒤에 붙는 0 은 쓰지 않는다."""
    value = round(Decimal(micro) / MICRO, places)
    text = f"{value:,f}"
    text = text.rstrip("0").rstrip(".") if "." in text else text
    return "0" if text == "-0" else text


def percent(micro: int, places: int = 6) -> str:
    return decimal(micro * 100, places) + "%"


def price(micro: int) -> str:
    """주당 가격. 호가와 견주어 보도록 끝자리까지 쓴다."""
    return decimal(micro, 2) + "원"


def money(micro: int) -> str:
    """금액. 0 을 세지 않도록 만과 억으로 쓴다."""
    for unit, name in ((100_000_000 * MICRO, "억"), (10_000 * MICRO, "만")):
        if abs(micro) >= unit and micro % (unit // 10) == 0:
            return f"{decimal(micro * MICRO // unit)}{name}원"
    return price(micro)


def shares(micro: int) -> str:
    return decimal(micro, 1) + "주"


def listed(words: Sequence[str], limit: int = 5, unit: str = "종목") -> str:
    """이름 여러 개. 너무 많으면 앞의 것만 쓰고 나머지는 수를 적는다."""
    return ", ".join(words[:limit]) + (f" 외 {len(words) - limit}{unit}" if len(words) > limit else "")
