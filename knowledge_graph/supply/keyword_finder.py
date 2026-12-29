"""공시에 적힌 계약 내용에서 키워드를 찾는다. (검증 64)

사람이 적은 목록에 있는 말만 찾는다. 없으면 억지로 붙이지 않는다.
"""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from knowledge_graph.supply.errors import SupplyError

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

KEYWORD_PATH = Path(__file__).with_name("contract_keywords.tsv")


@dataclass(frozen=True)
class KeywordRule:
    keyword: str
    pattern: re.Pattern[str]


def read_keyword_rules(path: Path) -> tuple[KeywordRule, ...]:
    """적은 순서대로. 빈 줄과 #으로 시작하는 줄은 건너뛴다."""
    # 메모장이나 엑셀로 저장하면 파일 맨 앞에 BOM이 붙는다.
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    rules: dict[re.Pattern[str], KeywordRule] = {}
    for number, line in enumerate(lines, start=1):
        if not line.strip() or line.startswith("#"):
            continue
        place = f"{path.name}:{number}"
        rule = _parse_line(line, place)
        if rule.pattern in rules:
            raise SupplyError(f"{place}: expected new words but got {line!r}")
        rules[rule.pattern] = rule
    return tuple(rules.values())


def find_keywords(
    content: str, rules: Iterable[KeywordRule]
) -> tuple[str, ...]:
    """목록에 적힌 순서다. 하나도 없으면 빈 튜플이다."""
    text = _unify_characters(content)
    found = [rule.keyword for rule in rules if rule.pattern.search(text)]
    return tuple(dict.fromkeys(found))


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _parse_line(line: str, place: str) -> KeywordRule:
    cells = [cell.strip() for cell in line.split("\t")]
    if len(cells) != 2 or not all(cells):
        raise SupplyError(
            f"{place}: expected 'keyword<TAB>words' but got {line!r}"
        )
    return KeywordRule(cells[0], _create_pattern(cells[1]))


def _create_pattern(words: str) -> re.Pattern[str]:
    words = _unify_characters(words)
    pattern = r"\s*".join(map(re.escape, words.split()))
    # 앞뒤가 영어나 숫자면 더 긴 말의 일부가 아닌지 본다.
    if _is_code(words[0]):
        pattern = r"(?<![0-9A-Z])" + pattern
    if _is_code(words[-1]):
        pattern += r"(?![0-9A-Z])"
    return re.compile(pattern)


def _is_code(letter: str) -> bool:
    return letter.isascii() and letter.isalnum()


def _unify_characters(text: str) -> str:
    # 로마 숫자 Ⅱ나 전각 글자를 보통 글자로 바꾼다.
    return unicodedata.normalize("NFKC", text).upper()
