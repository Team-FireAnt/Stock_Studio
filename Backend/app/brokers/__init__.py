"""증권사마다 다른 것을 감추는 곳(FE-ACCT-02, 14).

실제 주문은 아직 만들지 않았다. 증권사 API가 어떻게 답하는지 확인하기 전에는 짐작해 만들지 않는다.
실제 주문을 붙일 때는 여기에 주문, 정정, 취소, 잔고, 체결 통보를 더하고, orders.py가 계좌의 종류에 따라 부르게 한다.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from app.errors import Refused, bad_input
from shared import settings


@dataclass(frozen=True)
class Field:
    """연결할 때 받을 칸."""

    key: str
    label: str
    secret: bool


@dataclass(frozen=True)
class OpeningHolding:
    code: str
    shares: int
    cost: int  # 산 값의 합


@dataclass(frozen=True)
class Opening:
    """연결했을 때의 잔고."""

    cash: int
    holdings: tuple[OpeningHolding, ...]


class Broker(Protocol):
    id: str
    name: str
    fields: tuple[Field, ...]
    available: bool
    note: str | None

    async def open(self, values: Mapping[str, str]) -> Opening:
        """키가 맞는지 확인하고 잔고를 읽는다. 맞지 않으면 Refused를 던진다."""
        ...


class UnavailableBroker:
    """아직 연결할 수 없는 증권사. 양식만 보여 주고, 넣은 값은 읽지도 두지도 않는다."""

    available = False
    note = "아직 연결할 수 없어요. 준비되면 여기에서 연결할 수 있어요."

    def __init__(self, id: str, name: str, fields: tuple[Field, ...]) -> None:
        self.id = id
        self.name = name
        self.fields = fields

    async def open(self, values: Mapping[str, str]) -> Opening:
        raise Refused(409, "not_available", f"{self.name} 연결은 아직 준비하고 있으니 지금은 모의 계좌를 써 주세요. 넣은 값은 저장하지 않았어요.")


def available_brokers() -> dict[str, Broker]:
    """고를 수 있는 증권사. 시험 자료를 쓰는 동안에만 지어낸 증권사를 더한다."""
    from app.brokers.sample import SampleBroker

    key, secret, account = Field("app_key", "앱 키", True), Field("app_secret", "앱 비밀 키", True), Field("account_no", "계좌번호", False)
    # 칸의 이름은 임시다. 연결을 만들 때 증권사마다 공식 문서로 확인한다(결정-기록.md).
    brokers: list[Broker] = [
        UnavailableBroker("korea_investment", "한국투자증권", (key, secret, account)),
        UnavailableBroker("kiwoom", "키움증권", (key, secret, account)),
        UnavailableBroker("toss", "토스증권", (key, secret, account)),
        UnavailableBroker("ls", "LS증권", (key, secret, account)),
    ]
    if settings.optional("MARKET_SOURCE") == "sample":
        brokers.append(SampleBroker())
    return {broker.id: broker for broker in brokers}


def read_values(broker: Broker, values: Mapping[str, str]) -> dict[str, str]:
    """양식에 있는 칸만 꺼낸다. 빈 칸이 있으면 알린다."""
    found = {}
    for field in broker.fields:
        value = values.get(field.key)
        if not isinstance(value, str) or not value.strip() or len(value) > 500:
            raise bad_input(f"{field.label} 칸을 채워 주세요.")
        found[field.key] = value.strip()
    return found
