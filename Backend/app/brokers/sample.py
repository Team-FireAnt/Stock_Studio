"""지어낸 "시험 증권사". 실제 계좌 화면과 흐름을 시험하려고 이 프로그램 안에서 계좌를 흉내 낸다.

주문은 모의 계좌와 같은 규칙으로 체결된다. 바깥으로는 아무것도 나가지 않는다.
"""

from __future__ import annotations

import json
from collections.abc import Mapping

from app.brokers import Field, Opening, OpeningHolding
from app.errors import Refused
from shared import settings

_KEY_PREFIX = "TEST-"
_CASH = 20_000_000
_HOLDINGS = ((0, 10), (3, 25))  # 시험 회사 목록에서의 자리와 수량


class SampleBroker:
    id = "sample"
    name = "시험 증권사"
    fields = (
        Field("app_key", "앱 키(TEST-로 시작하는 아무 글자)", True),
        Field("app_secret", "앱 비밀 키(아무 글자)", True),
        Field("account_no", "계좌번호(아무 숫자)", False),
    )
    available = True
    note = "화면을 시험하려고 지어낸 증권사예요. 진짜 키를 넣지 마세요. 실제 주문은 나가지 않아요."

    async def open(self, values: Mapping[str, str]) -> Opening:
        if not values["app_key"].startswith(_KEY_PREFIX):
            raise Refused(422, "bad_key", f"시험 증권사의 앱 키는 {_KEY_PREFIX}로 시작해야 하니 다시 적어 주세요.")
        companies = json.loads(settings.SAMPLE_COMPANIES.read_text(encoding="utf-8"))["companies"]
        holdings = tuple(
            OpeningHolding(companies[place]["code"], shares, companies[place]["base_price"] * shares) for place, shares in _HOLDINGS
        )
        return Opening(_CASH, holdings)
