"""Small in-memory limiters: per-IP token bucket and per-thread daily cost cap."""

from __future__ import annotations

import threading
import time
from collections import defaultdict
from datetime import date


class TokenBucket:
    """Per-key token bucket. `rate_per_min` tokens refill per minute, burst = rate."""

    def __init__(self, rate_per_min: int = 30, clock=time.monotonic) -> None:
        self.capacity = float(rate_per_min)
        self.refill_per_sec = rate_per_min / 60.0
        self._clock = clock
        self._state: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = self._clock()
        with self._lock:
            tokens, last = self._state.get(key, (self.capacity, now))
            tokens = min(self.capacity, tokens + (now - last) * self.refill_per_sec)
            if tokens < 1.0:
                self._state[key] = (tokens, now)
                return False
            self._state[key] = (tokens - 1.0, now)
            return True


class CostLedger:
    """Tracks USD spent per thread per UTC day."""

    def __init__(self, cap_usd: float) -> None:
        self.cap_usd = cap_usd
        self._spent: dict[tuple[str, date], float] = defaultdict(float)
        self._lock = threading.Lock()

    @staticmethod
    def _today() -> date:
        return date.today()

    def spent(self, thread_id: str) -> float:
        with self._lock:
            return self._spent[(thread_id, self._today())]

    def add(self, thread_id: str, usd: float) -> None:
        with self._lock:
            self._spent[(thread_id, self._today())] += usd

    def exceeded(self, thread_id: str) -> bool:
        return self.spent(thread_id) >= self.cap_usd
