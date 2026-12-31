"""사람이 적는 별명 파일을 읽는다."""

from pathlib import Path

from knowledge_graph.supply.errors import SupplyError

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

ALIAS_PATH = Path(__file__).with_name("company_aliases.tsv")


def read_aliases(path: Path) -> dict[str, str]:
    """별명 → 종목코드. 빈 줄과 #으로 시작하는 줄은 건너뛴다."""
    # 메모장이나 엑셀로 저장하면 파일 맨 앞에 BOM이 붙는다.
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    aliases: dict[str, str] = {}
    for number, line in enumerate(lines, start=1):
        if not line.strip() or line.startswith("#"):
            continue
        alias, stock_code = _parse_line(line, f"{path.name}:{number}")
        if aliases.setdefault(alias, stock_code) != stock_code:
            raise SupplyError(
                f"{path.name}:{number}: expected one stock code for"
                f" {alias!r} but got two"
            )
    return aliases


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _parse_line(line: str, place: str) -> tuple[str, str]:
    cells = [cell.strip() for cell in line.split("\t")]
    if len(cells) != 2 or not all(cells):
        raise SupplyError(
            f"{place}: expected 'alias<TAB>stock code' but got {line!r}"
        )
    return cells[0], cells[1]
