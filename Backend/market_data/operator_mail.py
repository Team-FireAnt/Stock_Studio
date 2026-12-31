"""운영하는 사람에게 메일로 알린다(명세 6번). 알림은 모두 AWS SNS를 거친다.

ALERT_MODE가 outbox면 보내지 않고 Backend/var/alerts에 파일로 둔다(시험용). 받을 사람의 주소는 SNS에만 있고 여기서는 모른다.
회원에게 보내는 메일은 app/mailer.py가 보낸다.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from shared import clock, settings

Send = Callable[[str, str], None]
"""제목과 본문을 받아 보낸다. 보내지 못하면 예외를 낸다."""

SUBJECT_LIMIT = 99  # SNS는 줄바꿈이 없고 100자보다 짧은 제목만 받는다


def to_folder(folder: Path) -> Send:
    def send(subject: str, body: str) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / f"{clock.now_kst():%Y%m%d-%H%M%S}.txt").open("a", encoding="utf-8") as file:
            file.write(f"제목: {subject}\n\n{body}\n")

    return send


def to_sns(topic: str) -> Send:
    """topic은 SNS 주제의 이름표(arn:aws:sns:지역:계정:이름)다. 키는 적지 않고 서버에 준 권한을 쓴다."""
    import boto3  # 운영 서버에만 설치한다: pip install -e '.[aws]'

    client = boto3.client("sns", region_name=topic.split(":")[3])

    def send(subject: str, body: str) -> None:
        client.publish(TopicArn=topic, Subject=" ".join(subject.split())[:SUBJECT_LIMIT], Message=body)

    return send


def from_settings(var: Path = settings.VAR) -> Send:
    mode = settings.optional("ALERT_MODE", "outbox")
    if mode == "outbox":
        return to_folder(var / "alerts")
    if mode == "sns":
        return to_sns(settings.required("ALERT_TOPIC_ARN"))
    raise RuntimeError(f"expected ALERT_MODE to be outbox or sns but got {mode}")
