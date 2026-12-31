"""가입, 로그인, 비밀번호 다시 정하기(FE-ACCT-01, 11).

지키는 것: 비밀번호와 토큰은 해시만 둔다. 가입한 주소인지 알려 주지 않는다. 시도 횟수를 센다.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass

import psycopg

from app import accounts, config, db
from app.errors import Refused, bad_input
from app.mailer import Mail, Mailer
from shared import clock

_EMAIL = re.compile(r"[^@\s]{1,64}@[^@\s.]+(\.[^@\s.]+)+")
_SCRYPT = {"n": 2**15, "r": 8, "p": 1}
_HASHES_AT_ONCE = 4  # 해시 하나에 32MB를 쓴다


# ---------------------------------------------------------------------------
# 공개
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Login:
    user: db.Row
    session: str  # 쿠키에 담을 값. 이때만 볼 수 있다


class Members:
    def __init__(self, database: db.Database, mailer: Mailer, *, secret: str, public_url: str, scrypt_n: int = _SCRYPT["n"]) -> None:
        self._db = database
        self._mailer = mailer
        self._secret = secret.encode()
        self._public_url = public_url.rstrip("/")
        self._scrypt = _SCRYPT | {"n": scrypt_n}
        self._hashing = asyncio.Semaphore(_HASHES_AT_ONCE)
        self._decoy = ""  # 없는 회원의 로그인도 같은 시간이 걸리게 견줄 해시

    # --- 가입 ---

    async def signup(self, email: str, password: str, nickname: str, ip: str) -> None:
        """가입을 적어 두고 확인 메일을 보낸다. 이미 가입한 주소여도 같은 답을 한다."""
        email, nickname = _clean_email(email), _clean_nickname(nickname)
        _check_password(password)
        await self._count(f"signup-ip:{ip}", config.SIGNUPS_PER_IP_HOUR, 3600)
        hashed = await self._hash(password)
        async with self._db.begin() as conn:
            if await db.one(conn, "SELECT 1 FROM users WHERE lower(nickname) = lower(%s)", (nickname,)):
                raise Refused(409, "nickname_taken", "다른 사람이 쓰는 별명이니 다른 별명을 적어 주세요.")
            if await db.one(conn, "SELECT 1 FROM users WHERE email = %s", (email,)):
                token = None
            else:
                signup_id = await db.value(
                    conn,
                    "INSERT INTO signups (email, nickname, password_hash, created) VALUES (%s, %s, %s, %s) RETURNING id",
                    (email, nickname, hashed, clock.now()),
                )
                token = await self._new_mail_token(conn, "verify", config.VERIFY_HOURS, signup_id=signup_id)
        await self._mail(_already_joined(email, self._public_url) if token is None else self._verify_mail(email, nickname, token))

    async def verify(self, token: str) -> Login:
        """메일의 링크를 눌렀다. 회원과 모의 계좌를 만들고 로그인한다."""
        async with self._db.begin() as conn:
            found = await self._take_mail_token(conn, "verify", token)
            signup = await db.one(conn, "SELECT * FROM signups WHERE id = %s", (found["signup_id"],)) if found else None
            if signup is None:
                raise Refused(422, "bad_token", "확인 링크가 오래됐거나 이미 썼으니 로그인하거나 다시 가입해 주세요.")
            user = await create_user(conn, signup["email"], signup["password_hash"], signup["nickname"])
            await conn.execute("DELETE FROM signups WHERE email = %s", (signup["email"],))
            return await self._start_session(conn, user)

    async def resend(self, email: str) -> None:
        """확인 메일을 다시 보낸다.

        같은 주소로 가입이 여럿 기다리면 어느 것이 메일 주인의 것인지 알 수 없다. 남이 정한 비밀번호로 가입되지 않게
        링크 대신 다시 가입하라고 알린다.
        """
        email = _clean_email(email)
        async with self._db.begin() as conn:
            waiting = await db.many(
                conn, "SELECT * FROM signups WHERE email = %s AND created > %s", (email, clock.now() - config.VERIFY_HOURS * 3600)
            )
            token = None
            if len(waiting) == 1:
                token = await self._new_mail_token(conn, "verify", config.VERIFY_HOURS, signup_id=waiting[0]["id"])
        if token is not None:
            await self._mail(self._verify_mail(email, waiting[0]["nickname"], token))
        elif waiting:
            await self._mail(_join_again(email, self._public_url))

    # --- 로그인 ---

    async def login(self, email: str, password: str, ip: str) -> Login:
        email = _clean_email(email)
        own_key = f"login:{email}:{ip}"
        limits = {own_key: config.LOGIN_FAILURES, f"login:{email}": config.LOGIN_FAILURES * 6, f"login-ip:{ip}": config.LOGIN_FAILURES_PER_IP}
        # 비밀번호를 견주기 전에 센다. 뒤에 세면 한꺼번에 보낸 시도가 모두 지나간다.
        tried_at = clock.now()
        async with self._db.begin() as conn:
            for key, limit in limits.items():
                await self._refuse_if_many(conn, key, limit, config.LOGIN_WINDOW_SECONDS)
            for key in limits:
                await self._note_attempt(conn, key, tried_at)
            user = await db.one(conn, "SELECT * FROM users WHERE email = %s", (email,))
            waiting = [] if user else await db.many(conn, "SELECT password_hash FROM signups WHERE email = %s", (email,))
        if await self._matches(password, user["password_hash"] if user else await self._decoy_hash()) and user:
            async with self._db.begin() as conn:
                await self._forget_attempts(conn, own_key)
                await conn.execute(
                    "DELETE FROM attempts WHERE key = ANY(%s) AND t = %s", ([self._attempt_key(key) for key in limits], tried_at)
                )
                return await self._start_session(conn, user)
        for signup in waiting[:3]:
            if await self._matches(password, signup["password_hash"]):
                raise Refused(403, "not_verified", "아직 메일 확인을 하지 않았으니 받은 메일의 링크를 눌러 주세요.")
        raise Refused(401, "bad_credentials", "이메일이나 비밀번호가 맞지 않으니 다시 확인해 주세요.")

    async def logout(self, session: str) -> None:
        async with self._db.begin() as conn:
            await conn.execute("DELETE FROM sessions WHERE token_hash = %s", (self._token_hash(session),))

    async def user_of(self, session: str | None) -> db.Row | None:
        """세션 쿠키의 주인. 없거나 끝났으면 None."""
        if not session:
            return None
        async with self._db.begin() as conn:
            return await db.one(
                conn,
                "SELECT users.* FROM sessions JOIN users ON users.id = sessions.user_id WHERE token_hash = %s AND expires > %s",
                (self._token_hash(session), clock.now()),
            )

    # --- 비밀번호 다시 정하기 ---

    async def forgot(self, email: str) -> None:
        email = _clean_email(email)
        async with self._db.begin() as conn:
            user = await db.one(conn, "SELECT * FROM users WHERE email = %s", (email,))
            token = await self._new_mail_token(conn, "reset", config.RESET_HOURS, user_id=user["id"]) if user else None
            waiting = await db.value(conn, "SELECT count(*) FROM signups WHERE email = %s", (email,))
        if token is not None:
            await self._mail(self._reset_mail(email, token))
        elif waiting:
            await self._mail(_join_again(email, self._public_url))

    async def reset(self, token: str, password: str, ip: str) -> Login:
        """비밀번호를 바꾸고 로그인한다. 다른 곳의 로그인은 모두 끊는다."""
        _check_password(password)
        hashed = await self._hash(password)
        async with self._db.begin() as conn:
            found = await self._take_mail_token(conn, "reset", token)
            if found is None:
                raise Refused(422, "bad_token", "링크가 오래됐거나 이미 썼으니 비밀번호 찾기를 다시 해 주세요.")
            user = await db.one(conn, "UPDATE users SET password_hash = %s WHERE id = %s RETURNING *", (hashed, found["user_id"]))
            assert user is not None
            await conn.execute("DELETE FROM sessions WHERE user_id = %s", (user["id"],))
            await conn.execute("DELETE FROM mail_tokens WHERE user_id = %s", (user["id"],))
            await self._forget_attempts(conn, f"login:{user['email']}", f"login:{user['email']}:{ip}")
            return await self._start_session(conn, user)

    async def create_confirmed(self, email: str, password: str, nickname: str) -> db.Row:
        """메일 확인 없이 회원을 만든다. 시험용 명령만 쓴다."""
        email, nickname = _clean_email(email), _clean_nickname(nickname)
        _check_password(password)
        hashed = await self._hash(password)
        async with self._db.begin() as conn:
            return await create_user(conn, email, hashed, nickname)

    async def clean_up(self) -> None:
        """기한이 지난 것을 지운다."""
        now = clock.now()
        async with self._db.begin() as conn:
            await conn.execute("DELETE FROM sessions WHERE expires <= %s", (now,))
            await conn.execute("DELETE FROM mail_tokens WHERE expires <= %s", (now,))
            await conn.execute("DELETE FROM signups WHERE created <= %s", (now - config.VERIFY_HOURS * 3600,))
            await conn.execute("DELETE FROM attempts WHERE t <= %s", (now - 24 * 3600,))

    # -----------------------------------------------------------------------
    # 도우미
    # -----------------------------------------------------------------------

    async def _start_session(self, conn: db.Connection, user: db.Row) -> Login:
        session = secrets.token_urlsafe(32)
        now = clock.now()
        await conn.execute(
            "INSERT INTO sessions (token_hash, user_id, created, expires) VALUES (%s, %s, %s, %s)",
            (self._token_hash(session), user["id"], now, now + config.SESSION_DAYS * 86_400),
        )
        return Login(user, session)

    # --- 메일의 토큰 ---

    async def _new_mail_token(
        self, conn: db.Connection, kind: str, hours: int, *, signup_id: int | None = None, user_id: int | None = None
    ) -> str:
        token = secrets.token_urlsafe(32)
        await conn.execute(
            "INSERT INTO mail_tokens (token_hash, kind, signup_id, user_id, expires) VALUES (%s, %s, %s, %s, %s)",
            (self._token_hash(token), kind, signup_id, user_id, clock.now() + hours * 3600),
        )
        return token

    async def _take_mail_token(self, conn: db.Connection, kind: str, token: str) -> db.Row | None:
        """토큰은 한 번만 쓴다. 지우면서 읽어 둘이 함께 눌러도 하나만 된다."""
        return await db.one(
            conn,
            "DELETE FROM mail_tokens WHERE token_hash = %s AND kind = %s AND expires > %s RETURNING *",
            (self._token_hash(token), kind, clock.now()),
        )

    def _token_hash(self, token: str) -> bytes:
        return hmac.digest(self._secret, token.encode(), "sha256")

    async def _mail(self, mail: Mail) -> None:
        """한 주소로 너무 많이 보내지 않는다. 넘치면 보내지 않고, 부른 쪽에는 알리지 않는다."""
        try:
            await self._count(f"mail:{mail.to}", config.MAILS_PER_HOUR, 3600)
        except Refused:
            return
        self._mailer.send(mail)

    def _verify_mail(self, email: str, nickname: str, token: str) -> Mail:
        return Mail(
            email,
            "[Stock Studio] 메일 주소를 확인해 주세요",
            f"{nickname}님, 아래 링크를 누르면 가입이 끝나요. {config.VERIFY_HOURS}시간 안에 눌러 주세요.\n\n"
            f"{self._public_url}/login?verify={token}\n\n"
            "가입한 적이 없으면 링크를 누르지 말고 이 메일을 지워 주세요.",
        )

    def _reset_mail(self, email: str, token: str) -> Mail:
        return Mail(
            email,
            "[Stock Studio] 비밀번호를 다시 정해 주세요",
            f"아래 링크에서 새 비밀번호를 정할 수 있어요. {config.RESET_HOURS}시간 안에 눌러 주세요.\n\n"
            f"{self._public_url}/login?reset={token}\n\n"
            "비밀번호 찾기를 누른 적이 없으면 이 메일을 지워 주세요. 비밀번호는 바뀌지 않아요.",
        )

    # --- 비밀번호 ---

    async def _hash(self, password: str) -> str:
        salt = secrets.token_bytes(16)
        n, r, p = self._scrypt["n"], self._scrypt["r"], self._scrypt["p"]
        digest = await self._scrypt_digest(password, salt, n, r, p)
        return "$".join(["scrypt", str(n), str(r), str(p), base64.b64encode(salt).decode(), base64.b64encode(digest).decode()])

    async def _matches(self, password: str, hashed: str) -> bool:
        _, n, r, p, salt, digest = hashed.split("$")
        found = await self._scrypt_digest(password, base64.b64decode(salt), int(n), int(r), int(p))
        return hmac.compare_digest(found, base64.b64decode(digest))

    async def _scrypt_digest(self, password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
        async with self._hashing:
            return await asyncio.to_thread(
                hashlib.scrypt, password[: config.PASSWORD_MAX].encode(), salt=salt, n=n, r=r, p=p, maxmem=256 * n * r, dklen=32
            )

    async def _decoy_hash(self) -> str:
        if not self._decoy:
            self._decoy = await self._hash(secrets.token_urlsafe(16))
        return self._decoy

    # --- 시도 횟수 ---

    def _attempt_key(self, key: str) -> str:
        return self._token_hash(key).hex()

    async def _count(self, key: str, limit: int, window: float) -> None:
        async with self._db.begin() as conn:
            await self._refuse_if_many(conn, key, limit, window)
            await self._note_attempt(conn, key, clock.now())

    async def _note_attempt(self, conn: db.Connection, key: str, t: float) -> None:
        await conn.execute("INSERT INTO attempts (key, t) VALUES (%s, %s)", (self._attempt_key(key), t))

    async def _forget_attempts(self, conn: db.Connection, *keys: str) -> None:
        await conn.execute("DELETE FROM attempts WHERE key = ANY(%s)", ([self._attempt_key(key) for key in keys],))

    async def _refuse_if_many(self, conn: db.Connection, key: str, limit: int, window: float) -> None:
        now = clock.now()
        row = await db.one(
            conn, "SELECT count(*) AS count, min(t) AS first FROM attempts WHERE key = %s AND t > %s", (self._attempt_key(key), now - window)
        )
        assert row is not None
        if row["count"] >= limit:
            minutes = max(1, round((row["first"] + window - now) / 60))
            raise Refused(429, "too_many", f"너무 여러 번 시도해서 잠시 막았으니 {minutes}분 뒤에 다시 해 주세요.")


async def create_user(conn: db.Connection, email: str, password_hash: str, nickname: str) -> db.Row:
    """회원과 모의 계좌를 함께 만든다. 가입을 기다리는 사이 별명이 쓰였으면 뒤에 수를 붙인다."""
    for name in (nickname, f"{nickname[: config.NICKNAME_MAX - 4]}{secrets.randbelow(9000) + 1000}"):
        try:
            async with conn.transaction():
                user = await db.one(
                    conn,
                    "INSERT INTO users (email, nickname, password_hash, created) VALUES (%s, %s, %s, %s) RETURNING *",
                    (email, name, password_hash, clock.now()),
                )
        except psycopg.errors.UniqueViolation as error:
            if error.diag.constraint_name == "users_nickname":
                continue
            raise Refused(409, "already_joined", "이미 가입이 끝난 주소이니 로그인해 주세요.") from error
        assert user is not None
        await accounts.open_mock(conn, user["id"])
        return user
    raise Refused(409, "nickname_taken", "다른 사람이 쓰는 별명이니 다른 별명으로 다시 가입해 주세요.")


# ---------------------------------------------------------------------------
# 도우미
# ---------------------------------------------------------------------------


def _clean_email(email: str) -> str:
    email = email.strip().lower()
    if len(email) > 254 or not _EMAIL.fullmatch(email):
        raise bad_input("이메일 주소의 모양이 맞지 않으니 다시 확인해 주세요.")
    return email


def _clean_nickname(nickname: str) -> str:
    nickname = " ".join(nickname.split())
    if not 1 <= len(nickname) <= config.NICKNAME_MAX or not nickname.isprintable():
        raise bad_input(f"별명은 1자부터 {config.NICKNAME_MAX}자까지 적어 주세요.")
    return nickname


def _check_password(password: str) -> None:
    if not config.PASSWORD_MIN <= len(password) <= config.PASSWORD_MAX:
        raise bad_input(f"비밀번호는 {config.PASSWORD_MIN}자부터 {config.PASSWORD_MAX}자까지 적어 주세요.")


def _already_joined(email: str, public_url: str) -> Mail:
    return Mail(
        email,
        "[Stock Studio] 이미 가입한 주소예요",
        f"이 주소로 가입하려는 요청이 있었지만 이미 가입되어 있어요. 아래에서 로그인해 주세요.\n\n{public_url}/login\n\n"
        "비밀번호가 기억나지 않으면 로그인 화면의 비밀번호 찾기를 눌러 주세요. 직접 요청하지 않았으면 이 메일을 지워 주세요.",
    )


def _join_again(email: str, public_url: str) -> Mail:
    return Mail(
        email,
        "[Stock Studio] 가입을 다시 해 주세요",
        f"이 주소는 아직 가입이 끝나지 않았어요. 아래에서 다시 가입하면 새 확인 메일을 보내 드려요.\n\n{public_url}/signup\n\n"
        "가입한 적이 없으면 이 메일을 지워 주세요.",
    )
