"""기사 읽기의 정답지(명세 5.7) (검증 5). 기사와 답은 모두 지어낸 것이다."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from kit import COMPANIES, BuildKit
from scripted_reader import create_event

from knowledge_graph.building.people_choices import Choice, merge_event_kind
from knowledge_graph.clock import now
from knowledge_graph.errors import GraphError
from knowledge_graph.kinds import SKIP_MARKET_SUMMARY, SKIP_PROMOTION
from knowledge_graph.prices.daily_prices import FixedPrices
from knowledge_graph.reading import questions
from knowledge_graph.reading.stored_answers import StoredAnswerReader
from knowledge_graph.review import run_review
from knowledge_graph.reviewing.score_commands import (
    ScoreDesk,
    add_bundle,
    score_sheet,
)
from knowledge_graph.storage.kind_rows import KIND_NEW, read_event_kinds

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

type Change = Callable[[list[dict[str, Any]]], None]


def test_new_bundle_is_a_draft_until_a_person_corrects_it(
    kit: BuildKit, tmp_path: Path
) -> None:
    """열 개는 따로 빼 둔다. 확인하지 않은 묶음은 세지 않는다."""
    _receive_articles(kit, 40)
    with pytest.raises(GraphError, match="found 0. --ask also takes"):
        add_bundle(_create_desk(kit, tmp_path))
    desk = _create_desk(kit, tmp_path, is_asking=True)
    shown = "\n".join(add_bundle(desk))
    assert "묶음 1번(기사 30개)" in shown
    (bundle,) = _read_sheet(tmp_path)["bundles"]
    assert bundle["checked_by"] is None
    assert len({item["article"] for item in bundle["articles"]}) == 30
    assert sum(item["is_held_back"] for item in bundle["articles"]) == 10
    assert len(kit.reader.asked) == 30
    with pytest.raises(GraphError, match="expected a bundle with checked_by"):
        score_sheet(desk)
    with pytest.raises(GraphError, match="found 10"):
        add_bundle(desk)


def test_score_shows_what_is_wrong_but_not_the_held_back_ones(
    kit: BuildKit, tmp_path: Path
) -> None:
    desk = _create_bundle(kit, tmp_path)

    def correct(articles: list[dict[str, Any]]) -> None:
        for item in _find_shown(articles)[:3]:
            item["right"]["events"][0]["kind"] = "실적"
        _find_shown(articles)[3]["right"] = {"skip": SKIP_PROMOTION}
        _find_held_back(articles)[0]["right"]["events"][0]["stage"] = "취소"

    _correct_sheet(tmp_path, correct)
    lines = score_sheet(desk)
    shown = "\n".join(lines)
    row = "1번 25/30 (83%) 25/30 (83%) 9/10 (90%)"
    assert lines[3].split() == row.split()
    assert "[지금 틀린 것] 4개" in shown
    assert f"{SKIP_PROMOTION}: 빼야 하는데 남김" in shown
    assert "취소" not in shown
    assert "  3번 종류: 실적인데 계약" in shown
    assert "[맞던 것이 틀려진 것] 없다" in shown


def test_broken_answers_are_shown_until_the_rule_is_reverted(
    kit: BuildKit, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """규칙을 고치면 다시 묻는다. 전에 맞던 것이 틀려지면 되돌린다."""
    desk = _create_bundle(kit, tmp_path)
    _correct_sheet(tmp_path, lambda articles: None)
    assert "30/30 (100%)" in "\n".join(score_sheet(desk))
    monkeypatch.setattr(questions, "INSTRUCTION_VERSION", 2)
    unread = "\n".join(score_sheet(_create_desk(kit, tmp_path)))
    assert "기사 30개는 지금의 규칙으로 읽은 답이 없다" in unread
    assert "모름" in unread
    (bundle,) = _read_sheet(tmp_path)["bundles"]
    broken = _find_shown(bundle["articles"])[0]
    kit.reader.set_skip(broken["title"], SKIP_MARKET_SUMMARY)
    for _ in range(2):
        shown = "\n".join(score_sheet(desk))
        assert "[맞던 것이 틀려진 것] 1개" in shown
        assert f"{SKIP_MARKET_SUMMARY}: 남겨야 하는데 뺌" in shown
    (bundle,) = _read_sheet(tmp_path)["bundles"]
    assert len(_find_shown(bundle["articles"])[0]["readings"]) == 2
    monkeypatch.setattr(questions, "INSTRUCTION_VERSION", 1)
    assert "틀려진 것] 없다" in "\n".join(score_sheet(desk))


def test_three_good_new_bundles_allow_running_by_itself(
    kit: BuildKit, tmp_path: Path
) -> None:
    """규칙을 고쳐서 나중에 맞힌 것은 처음 본 것으로 치지 않는다."""
    _receive_articles(kit, 120)
    desk = _create_desk(kit, tmp_path, is_asking=True)

    def correct_four(articles: list[dict[str, Any]]) -> None:
        for item in articles[:4]:
            item["right"]["events"][0]["companies"] = ["가상화학"]

    changes: list[Change] = [correct_four, *[lambda articles: None] * 3]
    found = []
    for change in changes:
        add_bundle(desk)
        _correct_sheet(tmp_path, change)
        found.append(score_sheet(desk)[-1])
    assert "0번 이어졌다" in found[0]
    assert "1번 이어졌다. 3번이 되면" in found[1]
    assert "2번 이어졌다" in found[2]
    assert "3번 이어졌다. 이제 자동으로 돌려도 된다" in found[3]


def test_same_things_with_other_names_are_right(
    kit: BuildKit, tmp_path: Path
) -> None:
    """합친 종류, 회사의 다른 표기, 회사와 테마의 순서."""
    title = "가상기계와 가상화학, 우주 임무 소식"
    new_kind = {"name": "우주 임무", "meaning": "뜻", "reason": "맞지 않음"}
    event = create_event(
        title,
        companies=["가상기계", "가상화학"],
        kind=None,
        new_kind=new_kind,
    )
    kit.reader.set_events(title, [event])
    kit.receive_article(title)
    kit.run()
    names = [
        kind.values.name
        for kind in read_event_kinds(kit.connection)
        if kind.values.status == KIND_NEW
    ]
    assert names == ["우주 임무"]
    merge_event_kind(kit.workspace, names[0], "계약", Choice("나", "시험"))
    kit.clock.skip(1)
    _receive_articles(kit, 29)
    desk = _create_desk(kit, tmp_path, is_asking=True)
    add_bundle(desk)

    def correct(articles: list[dict[str, Any]]) -> None:
        (item,) = [one for one in articles if one["title"] == title]
        assert item["right"]["events"][0]["kind"] == "우주 임무"
        item["right"]["events"][0]["kind"] = "계약"
        item["right"]["events"][0]["companies"] = ["(주)가상화학", "가상기계"]

    _correct_sheet(tmp_path, correct)
    assert "30/30 (100%)" in "\n".join(score_sheet(desk))


def test_wrong_sheet_is_refused_and_kept(
    kit: BuildKit, tmp_path: Path
) -> None:
    """잘못 적은 정답은 늘 틀린 것으로 세게 되므로 어디인지 알린다."""
    desk = _create_bundle(kit, tmp_path)
    _correct_sheet(tmp_path, lambda articles: None)
    path = tmp_path / "answer_sheet.json"
    good = path.read_bytes()
    for changes, message in _WRONG_CHANGES:
        path.write_bytes(good)
        _correct_sheet(
            tmp_path, lambda articles, new=changes: articles[0].update(new)
        )
        wrong = path.read_bytes()
        with pytest.raises(GraphError, match=message):
            score_sheet(desk)
        assert path.read_bytes() == wrong
    path.write_bytes(good)
    assert "30/30 (100%)" in "\n".join(score_sheet(desk))


def test_copied_article_is_not_picked(kit: BuildKit, tmp_path: Path) -> None:
    """베낀 기사는 따로 읽지 않는다. 같은 답을 두 번 세지 않는다."""
    _receive_articles(kit, 30)
    kit.run()
    original = kit.fetch_value("SELECT title FROM 원본.articles LIMIT 1")
    copy = kit.receive_article(original)
    kit.run()
    add_bundle(_create_desk(kit, tmp_path))
    (bundle,) = _read_sheet(tmp_path)["bundles"]
    assert copy not in {item["article"] for item in bundle["articles"]}


def test_command_warns_that_the_articles_are_made_up(
    kit: BuildKit, tmp_path: Path
) -> None:
    """지어낸 기사는 정해 둔 규칙이 읽는다. builder를 끄지 않아도 된다."""
    _receive_articles(kit, 30)
    arguments = ["score", "--new-bundle", "--ask"]
    prices = FixedPrices()
    lines = run_review(kit.connection, prices, tmp_path, arguments)
    assert "지어낸 기사" in lines[0]
    _correct_sheet(tmp_path, lambda articles: None)
    lines = run_review(kit.connection, prices, tmp_path, ["score"])
    assert "AI의 점수가 아니다" in lines[0]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


_WRONG_CHANGES = (
    ({"right": {"skip": "그냥"}}, "expected skip among"),
    ({"right": {}}, "expected either skip or events"),
    ({"right": {"events": [{"kind": "없음", "stage": "확정"}]}}, "kind"),
    ({"right": {"events": [{"kind": "계약", "stage": "끝"}]}}, "stage"),
    ({"title": "다른 제목"}, "this database has another article"),
    ({"article": 999_999}, "expected articles of this database"),
    ({"readings": []}, "expected an answer sheet"),
    ({"틀린 칸": 1}, "expected an answer sheet"),
)


def _receive_articles(kit: BuildKit, count: int) -> None:
    """서로 베낀 것으로 보이지 않게 제목을 저마다 다르게 짓는다."""
    for number in range(count):
        company = COMPANIES[number % len(COMPANIES)].name
        places = [(number * 97 + i * 1009) % 9000 for i in range(9)]
        word = "".join(chr(ord("가") + place) for place in places)
        title = f"{company}, {word} 공급"
        kit.reader.set_events(title, [create_event(title, companies=[company])])
        kit.receive_article(title)


def _create_desk(
    kit: BuildKit, folder: Path, is_asking: bool = False
) -> ScoreDesk:
    """묻지 않을 때는 받아 둔 답만 쓴다. 명령도 이렇게 고른다."""
    stored = StoredAnswerReader(kit.reader.models)
    return ScoreDesk(
        connection=kit.connection,
        reader=kit.reader if is_asking else stored,
        path=folder / "answer_sheet.json",
        at=now(),
        is_asking=is_asking,
    )


def _create_bundle(kit: BuildKit, folder: Path) -> ScoreDesk:
    _receive_articles(kit, 30)
    desk = _create_desk(kit, folder, is_asking=True)
    add_bundle(desk)
    return desk


def _read_sheet(folder: Path) -> dict[str, Any]:
    return json.loads((folder / "answer_sheet.json").read_text())


def _find_shown(articles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [item for item in articles if not item["is_held_back"]]


def _find_held_back(articles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [item for item in articles if item["is_held_back"]]


def _correct_sheet(folder: Path, change: Change) -> None:
    """사람이 마지막 묶음을 고치고 이름을 적은 것과 같다."""
    sheet = _read_sheet(folder)
    change(sheet["bundles"][-1]["articles"])
    sheet["bundles"][-1]["checked_by"] = "가상 팀원"
    path = folder / "answer_sheet.json"
    path.write_text(json.dumps(sheet, ensure_ascii=False))
