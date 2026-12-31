"""이름으로 회사를 찾는다(명세 7.2) (검증 29).

짐작해서 잇지 않는다. 하나로 정할 수 없으면 까닭을 돌려준다.
"""

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from knowledge_graph.settings import DATA_FOLDER

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class NamedCompany:
    """이름을 맞출 때 쓰는 회사. `other_names`는 확인된 별명이다."""

    number: int
    names: tuple[str, ...]


@dataclass(frozen=True)
class NameMatch:
    """찾았으면 `companies`에, 못 찾았으면 `reason`에 까닭이 있다."""

    companies: tuple[int, ...]
    reason: str | None

    @property
    def is_ambiguous(self) -> bool:
        """이름이 같은 회사가 둘 이상이라 고르지 못했다."""
        return self.reason == _SAME_NAME


class CompanyDirectory:
    def __init__(self, companies: Iterable[NamedCompany] = ()) -> None:
        self._numbers: dict[str, set[int]] = {}
        for company in companies:
            self.add(company)

    def add(self, company: NamedCompany) -> None:
        for name in company.names:
            key = simplify_name(name)
            self._numbers.setdefault(key, set()).add(company.number)

    def find_one(self, text: str) -> NameMatch:
        """회사 하나의 이름으로 읽는다."""
        whole = self._find_whole(text)
        if whole.companies or whole.is_ambiguous:
            return whole
        return self._find_with_parentheses(text) or whole

    def find_all(self, text: str) -> NameMatch:
        """여러 곳이 적혀 있으면 조각이 모두 회사일 때만 잇는다."""
        single = self.find_one(text)
        if single.companies or _has_branch_word(text):
            return single
        # "Co., Ltd."의 쉼표에서 나뉘지 않게 먼저 뺀다
        shortened = _COMPANY_WORDS.sub("", text)
        parts = _SEPARATOR.split(shortened)
        pieces = [part for part in parts if part.strip()]
        if len(pieces) < 2:
            return single
        found = [self.find_one(piece) for piece in pieces]
        if any(not match.companies for match in found):
            return NameMatch((), "나눈 이름 가운데 우리 목록에 없는 곳이 있음")
        numbers = [match.companies[0] for match in found]
        return NameMatch(tuple(dict.fromkeys(numbers)), None)

    def _find_whole(self, text: str) -> NameMatch:
        numbers = self._numbers.get(simplify_name(text), set())
        if not numbers:
            return NameMatch((), "우리 목록에 없는 이름")
        if len(numbers) > 1:
            return NameMatch((), _SAME_NAME)
        return NameMatch(tuple(numbers), None)

    def _find_with_parentheses(self, text: str) -> NameMatch | None:
        """앞과 안이 같은 회사일 때만 잇는다. A사(베트남)은 A사가 아니다."""
        parts = _PARENTHESES.match(text.strip())
        if parts is None:
            return None
        outside = self._find_whole(parts.group(1))
        inside = self._find_whole(parts.group(2))
        if outside.companies and outside.companies == inside.companies:
            return outside
        return NameMatch((), "괄호 안과 밖이 같은 회사인지 알 수 없음")


def simplify_name(text: str) -> str:
    """유한회사와 LLC는 다른 회사일 수 있어서 빼지 않는다."""
    return _SPACES.sub("", _COMPANY_WORDS.sub("", text)).casefold()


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


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_SAME_NAME = "이름이 같은 회사가 둘 이상"
_SEPARATOR = re.compile(r"[,/;、\n]|\s및\s")
_PARENTHESES = re.compile(r"^(.+?)\s*[(（](.+)[)）]$")
_COMPANY_WORDS = re.compile(
    r"\(주\)|（주）|㈜|주식회사|\bco\.?\s*,?\s*ltd\.?", re.IGNORECASE
)
_SPACES = re.compile(r"\s+")
_BRANCH_WORDS = ("법인", "지사", "공장")


def _has_branch_word(text: str) -> bool:
    return any(word in text for word in _BRANCH_WORDS)
