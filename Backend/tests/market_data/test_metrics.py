"""바쁜 정도를 재는 숫자(명세 9번). 서버를 늘릴 때를 이것으로 정한다."""

from __future__ import annotations

import logging
import time

import pytest

from market_data.metrics import Meter, Usage


def test_usage_measures_this_program() -> None:
    usage = Usage()
    end = time.process_time() + 0.1
    while time.process_time() < end:
        pass
    busy, memory = usage.read()
    time.sleep(0.2)
    idle, _ = usage.read()
    assert busy > 40 > idle and 10 < memory < 10_000


@pytest.mark.parametrize(("delays", "level"), [([0.1] * 95 + [2.0] * 5, logging.INFO), ([0.1] * 90 + [0.7] * 10, logging.WARNING), ([], logging.INFO)])
def test_late_screens_are_a_warning(caplog: pytest.LogCaptureFixture, delays: list[float], level: int) -> None:
    meter = Meter()
    meter.delays.extend(delays)
    time.sleep(0.05)
    with caplog.at_level(logging.INFO):
        text = meter.report(3)
    assert "3 connections" in text and [record.levelno for record in caplog.records] == [level]
    assert not meter.delays  # 다음 1분은 처음부터 다시 잰다
