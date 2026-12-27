"""파일에 담긴 마지막 날을 장중처럼 다시 볼 때(run.sh live) 시계가 가리킬 시각을 알려 준다.

    python -m app.live_clock           # 1798076520 12월 24일 10:42
    python -m app.live_clock 14:15     # 그날의 다른 시각부터
"""
from __future__ import annotations

import sys
from datetime import date, time

from . import config
from .market import rules, universe
from .market.candle_store import CandleStore, Unreadable

USUAL = time(10, 42)  # 12월 24일이면 5분 뒤인 10:47 에 예제 전략 둘이 한미반도체를 산다


def opening(day: date, text: str = "") -> int:
    """day 의 text("HH:MM") 가 가리키는 시각(epoch 초). 시세가 나오는 08:00 부터 20:00 사이여야 한다."""
    try:
        chosen = time.fromisoformat(text) if text else USUAL
        if chosen.tzinfo:  # 언제나 한국 시각이다
            raise ValueError(text)
    except ValueError:
        sys.exit(f"시각을 읽을 수 없습니다: {text}. 09:00 처럼 적어 주세요.")
    if not rules.NXT_OPEN <= chosen < rules.AFTER_CLOSE:
        sys.exit(f"시각은 08:00 부터 19:59 사이여야 합니다: {text}")
    return rules.at(day, chosen)


def main() -> None:
    settings = config.load()
    try:
        store = CandleStore(settings.sample_dir, universe.load_bundled(), now=lambda: float("inf"))
    except Unreadable as e:
        sys.exit(f"시세 파일을 읽지 못했습니다. {e}")
    if not store.days():
        sys.exit("시세 파일에 09:00 이후의 봉이 없어서 장중처럼 다시 볼 날이 없습니다. 정규장의 1분봉이 든 파일을 넣어 주세요.")
    at = opening(store.days()[-1], *sys.argv[1:2])
    print(at, f"{rules.kst(at):%-m월 %-d일 %H:%M}")


if __name__ == "__main__":
    main()
