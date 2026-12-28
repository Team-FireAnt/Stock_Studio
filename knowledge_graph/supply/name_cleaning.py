"""회사 이름을 비교용 글자로 바꾼다. (검증 5)

바꾼 글자는 비교할 때만 쓰고 저장하지 않는다.
"""

import re
import unicodedata

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

ENGLISH_COMPANY_WORDS = (
    "INCORPORATED|CORPORATION|COMPANY|LIMITED|CORP|INC|LTD|CO"
)


def clean_name(name: str) -> str:
    """표기만 다른 이름은 같은 글자가 된다. 남는 글자가 없으면 빈 문자열."""
    text = _remove_company_words(_unify_characters(name))
    return "".join(_convert_letter(letter) for letter in text)


def split_bracketed_name(name: str) -> tuple[str, str] | None:
    """이름 끝에 괄호가 있으면 (괄호 앞, 괄호 안)으로 나눈다."""
    match = _BRACKETED_NAME.fullmatch(_unify_characters(name).strip())
    return None if match is None else (match[1], match[2])


def has_company_word(name: str) -> bool:
    """(주), 유한회사, Co., Ltd.처럼 회사라는 표시가 있는지 본다.

    "ABC Ltd.(ABC)"처럼 뒤에 약칭이 붙으면 괄호 앞도 본다.
    """
    bracketed = split_bracketed_name(name)
    if bracketed is not None and has_company_word(bracketed[0]):
        return True
    text = _unify_characters(name)
    patterns = (
        _KOREAN_COMPANY_WORD, _ENGLISH_COMPANY_WORD, _OTHER_COMPANY_WORD
    )
    return any(pattern.search(text) for pattern in patterns)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 유한회사와 LLC는 빼지 않는다. 이름이 같은 주식회사와 다른 회사일 수 있다.
_KOREAN_COMPANY_WORD = re.compile(
    r"\(\s*주\s*\)|^\s*주식회사|주식회사\s*$"
)
_ENGLISH_COMPANY_WORD = re.compile(
    rf"(?:[\s,.]+(?:{ENGLISH_COMPANY_WORDS}))+[\s,.]*$"
)
_OTHER_COMPANY_WORD = re.compile(
    r"유한회사|\(\s*유\s*\)|\b(?:LLC|GMBH|PLC|PTE)\b"
)
_BRACKETED_NAME = re.compile(r"(.*[^\s(])\s*\(([^()]+)\)")

_LETTER_NAMES = {
    "A": "에이", "B": "비", "C": "씨", "D": "디", "E": "이",
    "F": "에프", "G": "지", "H": "에이치", "I": "아이", "J": "제이",
    "K": "케이", "L": "엘", "M": "엠", "N": "엔", "O": "오",
    "P": "피", "Q": "큐", "R": "알", "S": "에스", "T": "티",
    "U": "유", "V": "브이", "W": "더블유", "X": "엑스", "Y": "와이",
    "Z": "제트", "&": "앤",
}


def _unify_characters(name: str) -> str:
    # NFKC는 ㈜를 (주)로, 전각 글자를 보통 글자로 바꾼다.
    return unicodedata.normalize("NFKC", name).upper()


def _remove_company_words(text: str) -> str:
    text = _KOREAN_COMPANY_WORD.sub(" ", text)
    return _ENGLISH_COMPANY_WORD.sub("", text)


def _convert_letter(letter: str) -> str:
    if letter in _LETTER_NAMES:
        return _LETTER_NAMES[letter]
    return letter if letter.isalnum() else ""
