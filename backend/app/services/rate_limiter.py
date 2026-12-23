"""Process-wide pacing for calls to the upstream CNPJ API."""

from __future__ import annotations

import asyncio
import time


class RateLimiter:
    """Token bucket shared by every request handled by this process.

    Allows short bursts (so a single ownership tree stays fast) while keeping
    the sustained rate below the upstream limit.  ``pause`` stops all callers
    for a while when the upstream signals that the limit was hit anyway.
    """

    def __init__(self, interval: float, burst: int) -> None:
        self.interval = interval
        self.burst = burst
        self._tokens = float(burst)
        self._updated = time.monotonic()
        self._paused_until = 0.0

    def _reserve(self) -> float:
        """Take a token if available; otherwise return the seconds to wait."""
        now = time.monotonic()
        if now < self._paused_until:
            return self._paused_until - now

        self._tokens = min(
            float(self.burst),
            self._tokens + (now - self._updated) / self.interval,
        )
        self._updated = now
        if self._tokens >= 1:
            self._tokens -= 1
            return 0.0
        return (1 - self._tokens) * self.interval

    async def acquire(self, deadline: float) -> bool:
        """Wait for a turn.  Returns ``False`` if it would pass *deadline*."""
        while (wait := self._reserve()) > 0:
            if time.monotonic() + wait > deadline:
                return False
            await asyncio.sleep(wait)
        return True

    def pause(self, seconds: float) -> None:
        """Hold every caller for *seconds* and drop the remaining burst."""
        now = time.monotonic()
        self._paused_until = max(self._paused_until, now + seconds)
        self._tokens = min(self._tokens, 1.0)
        self._updated = max(self._updated, self._paused_until)
