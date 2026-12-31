"""지금 돌고 있는 시스템과 견주는 것 (검증 18)."""

import pytest


@pytest.mark.skip(
    reason="지금 운영 중인 시스템과 그 자료가 여기에 없어 견줄 답이 없다. "
    "정정, 해지, 기간, 이름 잇기의 규칙은 지어낸 공시로 "
    "test_supply_contract.py와 test_company_names.py가 확인한다"
)
def test_v18_supply_relations_match_present_system() -> None:
    """같은 공시로 만든 공급 관계를 두 시스템에서 받아 줄마다 견준다."""
