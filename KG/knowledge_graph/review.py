"""사람이 보고 고르는 명령.

`python -m knowledge_graph.review`

아무것도 붙이지 않으면 사람을 기다리는 것을 모두 보여 준다. 고르는 명령(kind,
approve, set)은 `지식`에 쓰는 자리가 하나뿐이라 builder를 먼저 꺼야 한다.
"""

import argparse
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from psycopg import Connection

from knowledge_graph.building.people_choices import Choice
from knowledge_graph.clock import now
from knowledge_graph.errors import GraphError
from knowledge_graph.measuring.periods import SPLIT_KINDS
from knowledge_graph.moments import find_day_start
from knowledge_graph.prices.clickhouse_prices import ClickhousePrices
from knowledge_graph.prices.daily_prices import StockSource
from knowledge_graph.reading.reader_choice import choose_reader
from knowledge_graph.reviewing.choice_commands import (
    add_kind,
    approve,
    drop_kind,
    merge_kind,
    resolve,
    set_parameter,
)
from knowledge_graph.reviewing.measure_commands import (
    MeasureDesk,
    measure,
    measure_real_exam,
    split_kind,
    write_question_titles,
)
from knowledge_graph.reviewing.score_commands import (
    ScoreDesk,
    add_bundle,
    score_sheet,
)
from knowledge_graph.reviewing.waiting import read_waiting
from knowledge_graph.reviewing.waiting_texts import describe_waiting
from knowledge_graph.settings import (
    VAR_FOLDER,
    load_environment,
    read_clickhouse_settings,
    read_database_url,
)
from knowledge_graph.storage.database import connect_database, update_tables
from knowledge_graph.storage.parameter_rows import read_parameters
from knowledge_graph.storage.source_reader import has_only_sample

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def run_review(
    connection: Connection,
    prices: StockSource,
    folder: Path,
    arguments: Sequence[str],
) -> list[str]:
    """보여 줄 글을 돌려준다. `folder`는 사람과 주고받는 파일의 자리다."""
    options = _create_parser().parse_args(arguments)
    update_tables(connection)
    desk = MeasureDesk(connection, prices, folder, now())
    match options.command:
        case None | "list":
            waiting = read_waiting(connection, desk.at)
            return describe_waiting(waiting, options.all)
        case "kind":
            return _run_kind(connection, options)
        case "resolve":
            return resolve(connection, options.numbers)
        case "split":
            return split_kind(desk, options.kind, options.day)
        case "measure":
            is_real = options.real_exam
            return measure_real_exam(desk) if is_real else measure(desk)
        case "titles":
            return write_question_titles(desk)
        case "score":
            return _run_score(desk, options)
        case "approve":
            choice = _create_choice(options)
            return approve(connection, options.number, options.names, choice)
        case "set":
            choice = _create_choice(options)
            return set_parameter(
                connection, options.name, options.value, choice
            )
    raise GraphError(f"review: expected a command but got {options.command}")


def main() -> None:
    load_environment()
    prices = ClickhousePrices(read_clickhouse_settings())
    try:
        with connect_database(read_database_url()) as connection:
            lines = run_review(connection, prices, VAR_FOLDER, sys.argv[1:])
    except GraphError as error:
        raise SystemExit(f"review: {error}") from error
    print("\n".join(lines))


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_SHEET_FILE = "answer_sheet.json"


def _create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m knowledge_graph.review", description=__doc__
    )
    parser.set_defaults(all=False)
    commands = parser.add_subparsers(dest="command", metavar="명령")
    _add_looking_commands(commands)
    _add_kind_commands(commands)
    _add_measuring_commands(commands)
    _add_scoring_command(commands)
    _add_choosing_commands(commands)
    return parser


def _add_looking_commands(commands: argparse._SubParsersAction) -> None:
    listing = commands.add_parser("list", help="사람을 기다리는 것 모두 보기")
    listing.add_argument("--all", action="store_true", help="줄이지 않고 모두")
    resolving = commands.add_parser(
        "resolve", help="잇지 못한 것을 확인했다고 적기"
    )
    resolving.add_argument("numbers", type=int, nargs="+", help="list의 번호")


def _add_kind_commands(commands: argparse._SubParsersAction) -> None:
    kind = commands.add_parser("kind", help="새 종류 넣기, 합치기, 버리기")
    actions = kind.add_subparsers(dest="action", required=True)
    adding = actions.add_parser("add", help="넣기. 전략 조건에 쓴다")
    adding.add_argument("name")
    adding.add_argument("--meaning", help="AI에게 보여 줄 뜻을 고쳐 적기")
    merging = actions.add_parser("merge", help="있는 종류에 합치기")
    merging.add_argument("name")
    merging.add_argument("target", help="남을 종류")
    dropping = actions.add_parser("drop", help="버리기. 화면에만 보인다")
    dropping.add_argument("name")
    for action in (adding, merging, dropping):
        _add_choice_options(action)


def _add_measuring_commands(commands: argparse._SubParsersAction) -> None:
    splitting = commands.add_parser(
        "split", help="과거 자료가 없는 종류의 기간을 재기 전에 나누기"
    )
    splitting.add_argument("kind", choices=SPLIT_KINDS)
    splitting.add_argument(
        "day", type=date.fromisoformat, nargs="?", help="뒤쪽의 첫날"
    )
    measuring = commands.add_parser(
        "measure", help="관계의 쓸모를 재고 새 값을 제안하기"
    )
    measuring.add_argument(
        "--real-exam", action="store_true", help="2025~2026년. 한 번만 된다"
    )
    commands.add_parser("titles", help="GPT에게 물을 제목을 파일로 쓰기")


def _add_scoring_command(commands: argparse._SubParsersAction) -> None:
    scoring = commands.add_parser(
        "score", help="기사 읽기를 정답지로 다시 맞혀 보기"
    )
    scoring.add_argument(
        "--new-bundle",
        action="store_true",
        help="새 기사 한 묶음의 초안을 정답지에 더하기",
    )
    scoring.add_argument(
        "--ask", action="store_true", help="답이 없으면 묻기. 돈이 든다"
    )


def _add_choosing_commands(commands: argparse._SubParsersAction) -> None:
    approving = commands.add_parser("approve", help="제안을 승인하기")
    approving.add_argument("number", type=int, help="제안의 번호")
    approving.add_argument("names", nargs="*", help="빼면 제안의 전부")
    setting = commands.add_parser("set", help="제안 없이 값을 정하기")
    setting.add_argument("name", help="명세 13절의 이름")
    setting.add_argument("value", help="JSON으로 적은 값")
    for command in (approving, setting):
        _add_choice_options(command)


def _add_choice_options(command: argparse.ArgumentParser) -> None:
    command.add_argument("--by", required=True, help="승인한 사람")
    command.add_argument("--why", required=True, help="까닭")
    command.add_argument(
        "--from",
        dest="start_day",
        type=date.fromisoformat,
        help="이날 0시부터. 빼면 지금부터",
    )


def _create_choice(options: argparse.Namespace) -> Choice:
    day = options.start_day
    starts_at = None if day is None else find_day_start(day)
    return Choice(options.by, options.why, starts_at)


def _run_score(desk: MeasureDesk, options: argparse.Namespace) -> list[str]:
    is_sample = has_only_sample(desk.connection)
    scoring = ScoreDesk(
        connection=desk.connection,
        reader=choose_reader(
            is_sample, options.ask, read_parameters(desk.connection, desk.at)
        ),
        path=desk.folder / _SHEET_FILE,
        at=desk.at,
        is_asking=options.ask,
    )
    return add_bundle(scoring) if options.new_bundle else score_sheet(scoring)


def _run_kind(
    connection: Connection, options: argparse.Namespace
) -> list[str]:
    choice = _create_choice(options)
    match options.action:
        case "add":
            return add_kind(connection, options.name, options.meaning, choice)
        case "merge":
            return merge_kind(connection, options.name, options.target, choice)
    return drop_kind(connection, options.name, choice)


if __name__ == "__main__":
    main()
