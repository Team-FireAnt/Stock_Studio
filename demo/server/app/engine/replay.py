"""재생. 지난 하루를 원하는 빠르기로 다시 본다. 실행마다 새 계좌를 쓰고, 백테스트와 같은 세션이라 사고판 기록도 같다."""
from __future__ import annotations

import logging
import threading
import time

from ..hub import Hub
from ..market import rules
from .lab import Lab, Plan, close_of, why_stopped
from .runs import Run, RunShelf
from .session import Session
from .tape import US
from .trader import Trader

log = logging.getLogger("stock-studio.engine")

SPEEDS = (1, 10, 30, 60, 300)
MAX_ACTIVE = 3  # 화면을 닫은 재생이 계속 돌지 않게 한다
MAX_KEPT = 6  # 끝난 재생도 이만큼은 되감을 수 있게 들고 있는다
LONGEST_STEP_S = 1.0  # 서버가 잠깐 멈췄다 돌아와도 시계가 이보다 많이 뛰지 않는다


class Replay:
    """재생 하나. 0.2초마다 도는 스레드와 화면의 요청이 함께 만지므로 언제나 lock 을 쥐고 쓴다."""

    def __init__(self, lab: Lab, plan: Plan, run_id: int, strategy_id: int, name: str, start: int, speed: int):
        self.lock = threading.RLock()
        self.day = plan.days[0]
        self._lab = lab
        self._plan = plan
        self._name = name
        self._tape = lab.tape()  # 되감을 때 시세를 다시 읽지 않는다
        self._horizon = min(close_of(self.day), plan.until)
        self._tape.day(self.day).prepare(plan.program.symbols, self._horizon)  # lock 을 쥐고 DB 를 기다리지 않게 미리 읽는다
        session, trader = self._open(run_id)
        self.run = Run(run_id, strategy_id, "replay", session, trader, lambda _run: name, f"{rules.kst(start):%H:%M}")
        self.run.speed = speed
        self._moved = time.monotonic()

    def _open(self, run_id: int) -> tuple[Session, Trader]:
        return self._lab.open(self._plan, run_id=run_id, name=self._name, trace=True, tape=self._tape)

    @property
    def active(self) -> bool:
        return not self.run.ended

    def tick(self) -> None:
        """지난번에 부른 뒤 흐른 시간에 배속을 곱한 만큼 시계를 옮긴다."""
        now = time.monotonic()
        elapsed, self._moved = min(now - self._moved, LONGEST_STEP_S), now
        if not self.run.paused:
            self._advance(self.run.session.clock + round(elapsed * self.run.speed * US))

    def _advance(self, until: int) -> None:
        try:
            self.run.session.advance(min(until, self._horizon))
        except Exception as e:  # 도중에 멈춘 세션은 이어서 돌릴 수 없다. 같은 봉을 지표에 두 번 넣게 된다
            log.exception("재생 %d번에서 오류가 나서 멈춥니다", self.run.id)
            self.run.end("stopped", why_stopped(e))
            return
        if self.run.session.clock >= self._horizon:
            whole = self._horizon == close_of(self.day)
            self.run.end("finished", "장이 끝날 때까지 재생했어요." if whole else "저장된 시세가 있는 데까지 재생했어요.")

    def seek(self, t: int, hub: Hub) -> None:
        """시각(초)으로 옮긴다. 되감을 때는 그날 처음부터 다시 돌린다. 보유 종목과 지표를 거꾸로 되돌릴 수는 없다."""
        with self.lock:
            run = self.run
            target = max(t, rules.at(self.day, rules.REGULAR_OPEN)) * US
            run.ended = ""
            if target < run.session.clock:
                run.session, run.trader = self._open(run.id)
            self._advance(target)
            self._moved = time.monotonic()
            run.rewound(hub)


class Replays:
    def __init__(self, lab: Lab, shelf: RunShelf, hub: Hub):
        self._lab = lab
        self._shelf = shelf
        self._hub = hub
        self._all: dict[int, Replay] = {}
        self._lock = threading.Lock()

    def start(self, strategy_id: int, name: str, plan: Plan, start: int, speed: int) -> Run:
        """그날 처음부터 start(초)까지는 바로 돌리고, 거기서부터 재생한다."""
        replay = Replay(self._lab, plan, self._shelf.new(strategy_id, "replay"), strategy_id, name, start, speed)
        replay.seek(start, self._hub)
        self._shelf.save(replay.run)
        with self._lock:
            active = [r for r in self._all.values() if r.active]
            for old in active[: len(active) - MAX_ACTIVE + 1]:
                self.stop(old, "다른 재생을 시작해서 끝냈어요.")
            self._all[replay.run.id] = replay
            for gone in [n for n, r in self._all.items() if not r.active][:-MAX_KEPT]:
                del self._all[gone]
        return replay.run

    def get(self, run_id: int) -> Replay | None:
        return self._all.get(run_id)

    def stop(self, replay: Replay, note: str = "재생을 끝냈어요.") -> None:
        with replay.lock:
            replay.run.end("stopped", note)
            replay.run.publish(self._hub)

    def tick(self) -> None:
        """0.2초마다 부른다. 저장은 모두 여기서 한다. 디스크가 가득 차서 저장하지 못해도 재생은 가고, 멈출 수도 있다."""
        replays = list(self._all.values())
        for replay in replays:
            with replay.lock:
                if replay.active:
                    replay.tick()
                    replay.run.publish(self._hub)
        for replay in replays:
            with replay.lock:
                self._shelf.save_if_changed(replay.run)

    def close(self) -> None:
        for replay in list(self._all.values()):
            with replay.lock:
                self._shelf.save(replay.run)
