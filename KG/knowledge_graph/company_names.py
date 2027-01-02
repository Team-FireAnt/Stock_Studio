"""이름으로 회사를 찾는다(명세 7.2) (검증 29).

짐작해서 잇지 않는다. 하나로 정할 수 없으면 까닭을 돌려준다.
"""

import json
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence, Set
from dataclasses import dataclass
from pathlib import Path

from knowledge_graph.settings import DATA_FOLDER, VAR_FOLDER

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class NamedCompany:
    """이름을 맞출 때 쓰는 회사.

    `aliases`는 사람이 확인한 이름이라, 이름이 같은 다른 회사가 있어도 이
    회사다.
    """

    number: int
    names: tuple[str, ...]
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class NameMatch:
    """찾았으면 `companies`에, 못 찾았으면 `reason`에 까닭이 있다.

    `has_others`는 찾은 회사 말고도 함께 적힌 곳이 있는지다.
    """

    companies: tuple[int, ...]
    reason: str | None
    has_others: bool = False

    @property
    def is_ambiguous(self) -> bool:
        """이름이 같은 회사가 둘 이상이라 고르지 못했다."""
        return self.reason == _SAME_NAME


class CompanyDirectory:
    """`unlisted_keys`는 비상장사의 이름을 `simplify_name`으로 바꾼 것이다.

    이름이 같은 비상장사가 있는 상장사를 잘못 고르지 않으려고 받는다.
    """

    def __init__(
        self,
        companies: Iterable[NamedCompany] = (),
        unlisted_keys: Set[str] = frozenset(),
    ) -> None:
        self._numbers: dict[str, set[int]] = {}
        self._aliases: dict[str, set[int]] = {}
        self._unlisted = unlisted_keys
        for company in companies:
            self.add(company)

    def add(self, company: NamedCompany) -> None:
        for known, names in (
            (self._numbers, company.names),
            (self._aliases, company.aliases),
        ):
            for name in names:
                known.setdefault(simplify_name(name), set()).add(
                    company.number
                )

    def find_one(self, text: str) -> NameMatch:
        """회사 하나의 이름으로 읽는다."""
        whole = self._find_whole(text)
        if whole.reason != _UNKNOWN_NAME:
            return whole
        return self._find_with_parentheses(text) or whole

    def find_all(self, text: str) -> NameMatch:
        """여러 곳이 적혀 있으면 조각이 모두 회사일 때만 잇는다."""
        single = self.find_one(text)
        if single.companies or _BRANCH_WORDS.search(text) is not None:
            return single
        listed, other_count = _OTHERS.subn("", text)
        pieces = [part.strip() for part in _SEPARATOR.split(listed)]
        found = {piece: self.find_one(piece) for piece in pieces if piece}
        if len(found) < 2 and not other_count:
            return single
        if not all(_is_company(*item) for item in found.items()):
            return NameMatch((), "나눈 이름 가운데 회사인지 모르는 것이 있음")
        numbers = [
            number for match in found.values() for number in match.companies
        ]
        if not numbers:
            return single
        has_others = other_count > 0 or len(numbers) < len(found)
        return NameMatch(tuple(dict.fromkeys(numbers)), None, has_others)

    def find_key(self, text: str | None) -> frozenset[int | str]:
        """같은 곳이 적혔는지 견줄 때 쓴다. 적혀 있지 않으면 비어 있다.

        "에스케이하이닉스"와 "SK hynix"처럼 달리 적어도 같은 회사면 같다.
        """
        if text is None:
            return frozenset()
        name = simplify_name(text)
        return frozenset(self.find_all(text).companies or {name} - {""})

    def _find_whole(self, text: str) -> NameMatch:
        name = simplify_name(text)
        if not name:
            return NameMatch((), "이름이 적혀 있지 않음")
        numbers = self._aliases.get(name) or self._numbers.get(name, set())
        is_shared = name in self._unlisted and name not in self._aliases
        if not numbers:
            reason = _UNLISTED_NAME if is_shared else _UNKNOWN_NAME
            return NameMatch((), reason)
        if len(numbers) > 1 or is_shared:
            return NameMatch((), _SAME_NAME)
        return NameMatch(tuple(numbers), None)

    def _find_with_parentheses(self, text: str) -> NameMatch | None:
        """앞과 안이 같은 회사일 때만 잇는다. A사(베트남)은 A사가 아니다."""
        parts = _PARENTHESES.match(_unify_characters(text).strip())
        if parts is None:
            return None
        outside = self._find_whole(parts.group(1))
        inside = self._find_whole(parts.group(2))
        if outside.companies and outside.companies == inside.companies:
            return outside
        return _UNSURE_PARENTHESES


def simplify_name(text: str) -> str:
    """표기만 다른 이름은 같은 글자가 된다. 남는 글자가 없으면 빈 글자다.

    알파벳은 한 글자씩 한글 이름으로 바꾼다. "SK"와 "에스케이"가 같아진다.
    유한회사와 LLC는 다른 회사일 수 있어서 빼지 않는다.
    """
    unified = _KOREAN_COMPANY_WORD.sub(" ", _unify_characters(text))
    shortened = _ENGLISH_COMPANY_WORD.sub("", unified)
    return "".join(_convert_letter(letter) for letter in shortened)


def read_aliases(
    path: Path = DATA_FOLDER / "company_aliases.json",
) -> Mapping[str, Sequence[str]]:
    """종목코드마다 확인된 별명. 줄마다 근거 공시 번호가 있어야 한다."""
    listed = json.loads(path.read_text(encoding="utf-8"))["aliases"]
    names: dict[str, list[str]] = {}
    for alias in listed:
        if alias["disclosure_id"]:
            names.setdefault(alias["code"], []).append(alias["name"])
    return names


def read_unlisted_keys(
    path: Path = VAR_FOLDER / "unlisted_names.txt",
) -> frozenset[str]:
    """한 줄에 이름 하나. 아직 받지 않았으면 파일이 없고, 비어 있다.

    이름이 수십만 개라 오래 걸린다. 프로그램마다 한 번만 부른다.
    """
    if not path.exists():
        return frozenset()
    names = path.read_text(encoding="utf-8").splitlines()
    return frozenset(map(simplify_name, names))


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_SAME_NAME = "이름이 같은 회사가 둘 이상"
_UNKNOWN_NAME = "우리 목록에 없는 이름"
_UNLISTED_NAME = "상장사가 아닌 회사"
_UNSURE_PARENTHESES = NameMatch((), "괄호 안과 밖이 같은 회사인지 알 수 없음")
_ENGLISH_WORDS = "INCORPORATED|CORPORATION|COMPANY|LIMITED|CORP|INC|LTD|CO"
# "Co., Ltd."의 쉼표에서는 나누지 않는다
_SEPARATOR = re.compile(
    rf",(?!\s*(?:{_ENGLISH_WORDS})\b)|[/;、\n]|\s및\s", re.IGNORECASE
)
_OTHERS = re.compile(r"\s+외\s*(?:\d+\s*\S*|다수)\s*$")
_PARENTHESES = re.compile(r"^(.*[^\s(])\s*\(([^()]+)\)$")
_KOREAN_COMPANY_WORD = re.compile(r"\(\s*주\s*\)|^\s*주식회사|주식회사\s*$")
_ENGLISH_COMPANY_WORD = re.compile(
    rf"(?:[\s,.]+(?:{_ENGLISH_WORDS}))+[\s,.]*$"
)
_OTHER_COMPANY_WORD = re.compile(
    r"유한회사|\(\s*유\s*\)|\b(?:LLC|GMBH|PLC|PTE)\b"
)
# "가상전자, 베트남 법인"을 나누면 본사로 잘못 이어진다
_BRANCH_WORDS = re.compile("법인|지사|지점|공장|사업부|사업장")
_LETTER_NAMES = {
    "A": "에이", "B": "비", "C": "씨", "D": "디", "E": "이",
    "F": "에프", "G": "지", "H": "에이치", "I": "아이", "J": "제이",
    "K": "케이", "L": "엘", "M": "엠", "N": "엔", "O": "오",
    "P": "피", "Q": "큐", "R": "알", "S": "에스", "T": "티",
    "U": "유", "V": "브이", "W": "더블유", "X": "엑스", "Y": "와이",
    "Z": "제트", "&": "앤",
}  # fmt: skip


def _unify_characters(text: str) -> str:
    # NFKC는 ㈜를 (주)로, 전각 글자를 보통 글자로 바꾼다
    return unicodedata.normalize("NFKC", text).upper()


def _convert_letter(letter: str) -> str:
    if letter in _LETTER_NAMES:
        return _LETTER_NAMES[letter]
    return letter if letter.isalnum() else ""


def _is_company(name: str, match: NameMatch) -> bool:
    """목록에 없어도 (주)나 GmbH 같은 말이 있으면 회사로 본다."""
    is_known = match.reason in (None, _SAME_NAME, _UNLISTED_NAME)
    return is_known or _has_company_word(name)


def _has_company_word(text: str) -> bool:
    """뒤에 괄호로 줄인 이름이 붙어 있으면 괄호 앞도 본다."""
    unified = _unify_characters(text).strip()
    parts = _PARENTHESES.match(unified)
    if parts is not None and _has_company_word(parts.group(1)):
        return True
    patterns = (
        _KOREAN_COMPANY_WORD,
        _ENGLISH_COMPANY_WORD,
        _OTHER_COMPANY_WORD,
    )
    return any(pattern.search(unified) for pattern in patterns)
