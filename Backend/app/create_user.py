"""메일 확인을 마친 시험용 회원을 만든다.

    python -m app.create_user me@example.com --nickname 새벽

비밀번호는 표준 입력으로 받는다. 명령줄에 적으면 셸의 기록에 남는다. 내 컴퓨터의 DB가 아니면 만들지 않는다.
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import sys

from psycopg import pq
from psycopg.conninfo import conninfo_to_dict

from app import db, members
from app.errors import Refused
from app.mailer import Mailer
from shared import settings

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def main() -> int:
    parser = argparse.ArgumentParser(description="메일 확인을 마친 시험용 회원을 만든다.")
    parser.add_argument("email")
    parser.add_argument("--nickname", required=True)
    args = parser.parse_args()
    url = settings.required("APP_DATABASE_URL")
    if not is_local(url):
        print("내 컴퓨터의 DB가 아니라서 만들지 않는다.", file=sys.stderr)
        return 1
    password = getpass.getpass("비밀번호: ") if sys.stdin.isatty() else sys.stdin.readline().rstrip("\n")
    try:
        user = asyncio.run(create(url, args.email, password, args.nickname))
    except Refused as refused:
        print(refused.message, file=sys.stderr)
        return 1
    print(f"만들었다. 번호 {user['id']}, 별명 {user['nickname']}")
    return 0


def is_local(url: str) -> bool:
    """정말 이 컴퓨터의 DB로 붙는 주소인지. 주소의 앞부분만 보면 뒤에 붙인 ?host=나 PGHOSTADDR이 다른 서버를 가리켜도 모른다."""
    from_environment = {option.keyword.decode(): option.val.decode() for option in pq.Conninfo.get_defaults() if option.val}
    target = from_environment | conninfo_to_dict(url)
    hosts = [host for name in ("host", "hostaddr") for host in str(target.get(name) or "").split(",") if host]
    return bool(hosts) and set(hosts) <= _LOCAL_HOSTS and "service" not in target


async def create(url: str, email: str, password: str, nickname: str, *, schema: str = "public") -> db.Row:
    await db.apply_sql(url, schema=schema)
    database = db.Database(url, schema=schema, size=1)
    await database.open()
    try:
        people = members.Members(database, Mailer(), secret=settings.required("SESSION_SECRET"), public_url="")
        return await people.create_confirmed(email, password, nickname)
    finally:
        await database.close()


if __name__ == "__main__":
    sys.exit(main())
