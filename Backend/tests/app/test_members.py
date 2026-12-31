"""가입, 메일 확인, 로그인, 비밀번호 다시 정하기, 로그아웃"""

from __future__ import annotations

import re
import smtplib
from pathlib import Path
from typing import Any

import pytest

from app import create_user, db
from app.mailer import Mail, OutboxMailer, SmtpMailer
from tests.app.conftest import PASSWORD, FakeClock, Person, Site

WRONG = "wrong password"


def token_in(mail) -> str:
    return re.search(r"/login\?(?:verify|reset)=(\S+)", mail.body)[1]


async def sign_up(site: Site, email: str = "dawn@example.com", password: str = PASSWORD, nickname: str = "새벽") -> Person:
    person = site.visitor()
    await person.post("/api/auth/signup", {"email": email, "password": password, "nickname": nickname}, 202)
    await site.services.mailer.flush()
    return person


async def test_signup_verify_login_logout(site: Site, mails) -> None:
    person = await sign_up(site, "Dawn@Example.com ")
    assert await person.get("/api/me") == {"user": None}
    assert mails[-1].to == "dawn@example.com"

    await person.post("/api/auth/login", {"email": "dawn@example.com", "password": PASSWORD}, 403)
    signed_in = await person.post("/api/auth/verify", {"token": token_in(mails[-1])})
    assert signed_in["user"]["email"] == "dawn@example.com"
    assert signed_in["user"]["nickname"] == "새벽"
    assert await person.get("/api/me") == signed_in
    assert (await person.get("/api/account"))["cash"] == 10_000_000

    await person.post("/api/auth/logout", expect=204)
    assert await person.get("/api/me") == {"user": None}
    assert await person.post("/api/auth/login", {"email": "DAWN@example.com", "password": PASSWORD}) == signed_in


async def test_session_cookie_is_hidden_from_scripts_and_other_sites(site: Site, me: Person) -> None:
    answer = await site.visitor().http.post("/api/auth/login", json={"email": me.email, "password": PASSWORD})
    cookie = answer.headers["set-cookie"].lower()
    assert "ss_session=" in cookie and "httponly" in cookie and "samesite=lax" in cookie


async def test_a_link_works_once_and_expires(site: Site, mails, now: FakeClock) -> None:
    person = await sign_up(site)
    token = token_in(mails[-1])
    await person.post("/api/auth/verify", {"token": token})
    again = await site.visitor().post("/api/auth/verify", {"token": token}, 422)
    assert again["error"]["code"] == "bad_token"

    late = await sign_up(site, "late@example.com", nickname="늦은")
    now.move(24 * 3600 + 1)
    await late.post("/api/auth/verify", {"token": token_in(mails[-1])}, 422)


async def test_signup_does_not_reveal_a_member(site: Site, me: Person, mails) -> None:
    fresh = await site.visitor().http.post("/api/auth/signup", json={"email": "new@example.com", "password": PASSWORD, "nickname": "처음"})
    known = await site.visitor().http.post("/api/auth/signup", json={"email": me.email, "password": PASSWORD, "nickname": "두번째"})
    assert (fresh.status_code, fresh.json()) == (known.status_code, known.json()) == (202, {"sent": True})
    await site.services.mailer.flush()
    assert "이미 가입" in next(mail for mail in mails if mail.to == me.email).subject


async def test_someone_elses_signup_cannot_set_my_password(site: Site, mails) -> None:
    """남이 내 주소로 먼저 가입해 두어도, 내가 받은 링크로는 내가 정한 비밀번호가 들어간다."""
    await sign_up(site, password="attacker password", nickname="남")
    mine = await sign_up(site, password=PASSWORD, nickname="나")
    await mine.post("/api/auth/verify", {"token": token_in(mails[-1])})
    await site.visitor().post("/api/auth/login", {"email": "dawn@example.com", "password": "attacker password"}, 401)
    await site.visitor().post("/api/auth/login", {"email": "dawn@example.com", "password": PASSWORD})


async def test_resend_with_two_signups_asks_to_join_again(site: Site, mails) -> None:
    person = await sign_up(site)
    await person.post("/api/auth/resend", {"email": "dawn@example.com"}, 202)
    await site.services.mailer.flush()
    assert "verify=" in mails[-1].body
    await sign_up(site, password="another password", nickname="다른")
    await person.post("/api/auth/resend", {"email": "dawn@example.com"}, 202)
    await site.services.mailer.flush()
    assert "verify=" not in mails[-1].body and "/signup" in mails[-1].body


async def test_login_failures_look_the_same_and_are_limited(site: Site, me: Person, now: FakeClock) -> None:
    visitor = site.visitor()
    wrong = await visitor.post("/api/auth/login", {"email": me.email, "password": WRONG}, 401)
    unknown = await visitor.post("/api/auth/login", {"email": "nobody@example.com", "password": WRONG}, 401)
    assert wrong == unknown
    for _ in range(4):
        await visitor.post("/api/auth/login", {"email": me.email, "password": WRONG}, 401)
    blocked = await visitor.post("/api/auth/login", {"email": me.email, "password": PASSWORD}, 429)
    assert blocked["error"]["code"] == "too_many"
    now.move(15 * 60 + 1)
    await visitor.post("/api/auth/login", {"email": me.email, "password": PASSWORD})


async def test_reset_password_signs_out_everywhere(site: Site, me: Person, mails) -> None:
    visitor = site.visitor()
    for address in (me.email, "nobody@example.com"):
        assert await visitor.post("/api/auth/forgot", {"email": address}, 202) == {"sent": True}
    await site.services.mailer.flush()
    assert [mail.to for mail in mails] == [me.email]
    token = token_in(mails[-1])
    await visitor.post("/api/auth/reset", {"token": token, "password": "short"}, 422)
    await visitor.post("/api/auth/reset", {"token": token, "password": "brand new password"})
    assert (await visitor.get("/api/me"))["user"]["id"] == me.id
    assert await me.get("/api/me") == {"user": None}
    await me.post("/api/auth/login", {"email": me.email, "password": PASSWORD}, 401)
    await me.post("/api/auth/login", {"email": me.email, "password": "brand new password"})


async def test_only_hashes_are_stored(site: Site, database: db.Database, mails) -> None:
    person = await sign_up(site)
    token = token_in(mails[-1])
    await person.post("/api/auth/verify", {"token": token})
    session = person.http.cookies["ss_session"]
    async with database.begin() as conn:
        for table in ("users", "sessions", "mail_tokens", "signups", "attempts"):
            stored = str(await db.many(conn, f"SELECT * FROM {table}"))
            assert PASSWORD not in stored and token not in stored and session not in stored
        assert (await db.value(conn, "SELECT password_hash FROM users")).startswith("scrypt$")


async def test_nickname_is_unique(site: Site, me: Person) -> None:
    taken = await site.visitor().post("/api/auth/signup", {"email": "a@example.com", "password": PASSWORD, "nickname": "새벽"}, 409)
    assert taken["error"]["code"] == "nickname_taken"


@pytest.mark.parametrize("body", [
    {"email": "not an address", "password": PASSWORD, "nickname": "가"},
    {"email": "a@example.com", "password": "short", "nickname": "가"},
    {"email": "a@example.com", "password": PASSWORD, "nickname": " "},
    {"email": "a@example.com", "password": PASSWORD},
])
async def test_bad_signup_is_refused(site: Site, body: dict) -> None:
    answer = await site.visitor().post("/api/auth/signup", body, 422)
    assert answer["error"]["code"] == "bad_input" and answer["error"]["message"]


async def test_changes_need_our_header_and_login(site: Site, me: Person) -> None:
    from_elsewhere = await me.http.post("/api/strategies", json={"name": "가", "source": ""}, headers={"X-Requested-With": "other"})
    assert from_elsewhere.status_code == 403
    for path in ("/api/strategies", "/api/account", "/api/orders", "/api/alerts", "/api/backtests", "/api/live", "/api/constitution", "/api/watchlist"):
        assert (await site.visitor().get(path, 401))["error"]["code"] == "login_required"


def test_create_user_refuses_a_remote_database() -> None:
    assert create_user.is_local("postgresql://a:b@127.0.0.1:15432/x")
    assert not create_user.is_local("postgresql://a:b@db.example.com:5432/x")


@pytest.mark.parametrize("ending", [
    "?host=db.example.com", "?hostaddr=203.0.113.5", "?host=127.0.0.1,db.example.com", "?service=elsewhere",
])
def test_the_end_of_an_address_cannot_point_elsewhere(ending: str) -> None:
    assert not create_user.is_local(f"postgresql://a:b@127.0.0.1:15432/x{ending}")


def test_the_environment_cannot_point_elsewhere(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PGHOSTADDR", "203.0.113.5")
    assert not create_user.is_local("postgresql://a:b@127.0.0.1:15432/x")


async def test_created_user_can_log_in_at_once(site: Site, database_url: str, schema: str) -> None:
    await create_user.create(database_url, "tester@example.com", PASSWORD, "시험", schema=schema)
    person = site.visitor()
    await person.post("/api/auth/login", {"email": "tester@example.com", "password": PASSWORD})
    assert (await person.get("/api/me"))["user"]["nickname"] == "시험"


async def test_outbox_keeps_mails_for_the_owner_only(tmp_path: Path) -> None:
    mailer = OutboxMailer(tmp_path / "outbox")
    for number in range(20):
        mailer.send(Mail("a@example.com", f"제목 {number}", "본문"))
    await mailer.flush()
    files = sorted((tmp_path / "outbox").iterdir())
    assert [file.read_text(encoding="utf-8") for file in files] == [f"받는 사람: a@example.com\n제목: 제목 {number}\n\n본문\n" for number in range(20)]
    assert all(file.stat().st_mode & 0o077 == 0 for file in files)


async def test_smtp_signs_in_only_after_encrypting(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    done: list[Any] = []

    class Server:
        def __init__(self, host: str, port: int, **_: Any) -> None:
            done.append((host, port))

        def __enter__(self) -> Server:
            return self

        def __exit__(self, *_: object) -> None:
            pass

        def starttls(self, **_: Any) -> None:
            done.append("starttls")

        def login(self, name: str, password: str) -> None:
            done.append(("login", name, password))

        def send_message(self, message: Any) -> None:
            done.append(("send", message["To"], message.get_content().strip()))

    monkeypatch.setattr(smtplib, "SMTP", Server)
    mailer = SmtpMailer("smtp://me%40example.com:p%2Fw@mail.example.com:587", "Stock Studio <no-reply@example.com>")
    mailer.send(Mail("a@example.com", "제목", "본문"))
    await mailer.flush()
    assert done == [("mail.example.com", 587), "starttls", ("login", "me@example.com", "p/w"), ("send", "a@example.com", "본문")]

    def broken(*_: Any, **__: Any) -> None:
        raise ConnectionRefusedError("a@example.com")

    monkeypatch.setattr(smtplib, "SMTP", broken)
    mailer.send(Mail("a@example.com", "제목", "비밀 토큰"))
    await mailer.flush()  # 보내지 못해도 서버는 멈추지 않는다
    assert "mail was not sent" in caplog.text
    assert "a@example.com" not in caplog.text
    assert "비밀 토큰" not in caplog.text
