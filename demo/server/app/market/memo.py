"""계산한 값을 몇 개 기억해 두는 상자."""
from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Hashable
from typing import Any


class _Slot:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.value: Any = None
        self.expires = -math.inf


class Memo:
    """여러 요청이 같은 것을 동시에 찾으면 한 번만 계산하고 나머지는 그 결과를 기다린다.

    size 개가 넘으면 오래 안 쓴 것부터 버리고, seconds 가 지나면 다시 계산한다. 계산이 오래 걸리는 것은 걸린 시간의 10배까지
    기억해서, 화면을 계속 열어 두어도 DB 가 그 계산에만 매달리지 않게 한다.
    """

    def __init__(self, size: int, seconds: float = math.inf):
        self._size = size
        self._seconds = seconds
        self._slots: OrderedDict[Hashable, _Slot] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: Hashable, make: Callable[[], Any]) -> Any:
        with self._lock:
            slot = self._slots.setdefault(key, _Slot())
            self._slots.move_to_end(key)
            while len(self._slots) > self._size:
                self._slots.popitem(last=False)
        with slot.lock:
            began = time.monotonic()
            if began >= slot.expires:
                slot.value = make()
                done = time.monotonic()
                slot.expires = done + max(self._seconds, 10 * (done - began))
            return slot.value
