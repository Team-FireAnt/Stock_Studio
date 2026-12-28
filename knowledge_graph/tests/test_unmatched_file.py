from knowledge_graph.supply.company_lookup import UnmatchedReason
from knowledge_graph.supply.counterparty import UnmatchedName
from knowledge_graph.supply.unmatched_file import write_unmatched_names


def test_most_frequent_name_comes_first(tmp_path):
    rare = UnmatchedName("ABC", UnmatchedReason.UNKNOWN)
    frequent = UnmatchedName("(주)삼신", UnmatchedReason.UNLISTED)
    path = tmp_path / "unmatched.csv"
    write_unmatched_names(path, [rare, frequent, frequent])
    assert path.read_text(encoding="utf-8-sig").splitlines() == [
        "횟수,이유,공시에 적힌 이름",
        "2,종목코드 없음,(주)삼신",
        "1,목록에 없음,ABC",
    ]
