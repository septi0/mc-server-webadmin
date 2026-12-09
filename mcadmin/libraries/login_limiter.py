import time
from collections import OrderedDict

__all__ = ["LoginLimiter"]


class LoginLimiter:
    def __init__(self, *, max_attempts: int = 5, window: int = 15 * 60, max_tracked: int = 10_000) -> None:
        self._max_attempts = max_attempts
        self._window = window
        self._max_tracked = max_tracked
        # ip -> (attempts, expires_at)
        self._attempts: OrderedDict[str, tuple[int, float]] = OrderedDict()

    def reserve(self, ip: str) -> bool:
        """Count one attempt for ip. False when ip has used up its attempts in the window"""
        now = time.monotonic()
        count, expires_at = self._attempts.get(ip, (0, 0.0))

        if expires_at <= now:
            count = 0

        if count >= self._max_attempts:
            return False

        self._attempts[ip] = (count + 1, now + self._window)
        self._attempts.move_to_end(ip)

        while len(self._attempts) > self._max_tracked:
            self._attempts.popitem(last=False)

        return True

    def clear(self, ip: str) -> None:
        self._attempts.pop(ip, None)
