"""메일을 보낸다. MAIL_MODE가 outbox면 보내지 않고 Backend/var/outbox에 파일로 둔다(시험용)."""

from __future__ import annotations

import asyncio
import logging
import os
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import unquote, urlsplit

from shared import clock, settings

log = logging.getLogger(__name__)

_SMTP_SECONDS = 20


@dataclass(frozen=True)
class Mail:
    to: str
    subject: str
    body: str


class Mailer:
    """답을 돌려준 뒤에 보낸다. 보내는 시간의 차이로 가입한 주소인지 짐작하지 못하게 한다."""

    def __init__(self) -> None:
        self._sending: set[asyncio.Task[None]] = set()

    def send(self, mail: Mail) -> None:
        task = asyncio.create_task(self._send(mail))
        self._sending.add(task)
        task.add_done_callback(self._sending.discard)

    async def flush(self) -> None:
        """보내던 것을 마저 보낸다. 프로그램을 끌 때와 시험에서 쓴다."""
        while self._sending:
            await asyncio.gather(*self._sending)

    async def _send(self, mail: Mail) -> None:
        try:
            await asyncio.to_thread(self.deliver, mail)
        except (OSError, smtplib.SMTPException) as error:
            # 주소와 본문(토큰이 들어 있다)은 로그에 남기지 않는다.
            log.error("mail was not sent: %s", type(error).__name__)

    def deliver(self, mail: Mail) -> None:
        raise NotImplementedError


class OutboxMailer(Mailer):
    def __init__(self, folder: Path) -> None:
        super().__init__()
        self._folder = folder
        self._count = 0
        self._writing = asyncio.Lock()

    async def _send(self, mail: Mail) -> None:
        async with self._writing:  # 한꺼번에 쓰면 번호가 겹치거나 보낸 차례와 어긋난다
            await super()._send(mail)

    def deliver(self, mail: Mail) -> None:
        self._folder.mkdir(parents=True, exist_ok=True)
        self._count += 1
        name = f"{clock.now_kst():%Y%m%d-%H%M%S}-{os.getpid()}-{self._count:04}.txt"
        # 로그인 토큰이 든 파일이라 만든 사람만 읽게 한다.
        with open(os.open(self._folder / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
            file.write(f"받는 사람: {mail.to}\n제목: {mail.subject}\n\n{mail.body}\n")


class SmtpMailer(Mailer):
    def __init__(self, url: str, sender: str) -> None:
        super().__init__()
        self._url = urlsplit(url)
        self._sender = sender

    def deliver(self, mail: Mail) -> None:
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = self._sender, mail.to, mail.subject
        message.set_content(mail.body)
        url, context = self._url, ssl.create_default_context()
        host = url.hostname or ""
        if url.scheme == "smtps":
            server: smtplib.SMTP = smtplib.SMTP_SSL(host, url.port or 465, timeout=_SMTP_SECONDS, context=context)
        else:
            server = smtplib.SMTP(host, url.port or 587, timeout=_SMTP_SECONDS)
        with server:
            if url.scheme != "smtps":
                server.starttls(context=context)  # 암호 없이 비밀번호를 보내지 않는다
            if url.username and url.password:
                server.login(unquote(url.username), unquote(url.password))
            server.send_message(message)


def from_settings() -> Mailer:
    mode = settings.optional("MAIL_MODE", "outbox")
    if mode == "outbox":
        return OutboxMailer(settings.VAR / "outbox")
    if mode == "smtp":
        return SmtpMailer(settings.required("SMTP_URL"), settings.required("MAIL_FROM"))
    raise RuntimeError(f"expected MAIL_MODE to be outbox or smtp but got {mode}")
