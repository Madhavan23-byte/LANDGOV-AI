"""
LandGov AI — In-Memory Configurable Login Rate Limiter.

Provides brute-force attack mitigation for institutional operator login endpoints.
Tracks failed authentication attempts per client IP and username.
"""

import asyncio
from dataclasses import dataclass, field
import logging
import time
from typing import Dict, List, Optional, Tuple

from app.core.config import get_settings

logger = logging.getLogger(__name__)


@dataclass
class AttemptRecord:
    timestamps: List[float] = field(default_factory=list)
    lockout_until: float = 0.0


class LoginRateLimiter:
    """Thread-safe rate limiter tracking failed authentication attempts."""

    def __init__(self) -> None:
        self._records: Dict[str, AttemptRecord] = {}
        self._lock = asyncio.Lock()

    async def is_rate_limited(self, key: str) -> Tuple[bool, int]:
        """Check if an IP or username key is currently rate-limited or locked out.

        Returns:
            Tuple[bool, int]: (is_limited, remaining_lockout_seconds)
        """
        settings = get_settings()
        if not settings.LOGIN_RATE_LIMIT_ENABLED:
            return False, 0

        now = time.monotonic()
        async with self._lock:
            record = self._records.get(key)
            if not record:
                return False, 0

            # Check if currently locked out
            if record.lockout_until > now:
                remaining = int(record.lockout_until - now) + 1
                return True, remaining

            # Evict timestamps outside the window
            cutoff = now - settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS
            record.timestamps = [t for t in record.timestamps if t >= cutoff]

            if len(record.timestamps) >= settings.LOGIN_RATE_LIMIT_MAX_ATTEMPTS:
                record.lockout_until = now + settings.LOGIN_RATE_LIMIT_LOCKOUT_SECONDS
                return True, settings.LOGIN_RATE_LIMIT_LOCKOUT_SECONDS

            return False, 0

    async def record_failure(self, key: str) -> Tuple[bool, int]:
        """Record a failed login attempt for the given key.

        Returns:
            Tuple[bool, int]: (is_now_locked_out, remaining_seconds)
        """
        settings = get_settings()
        if not settings.LOGIN_RATE_LIMIT_ENABLED:
            return False, 0

        now = time.monotonic()
        async with self._lock:
            if key not in self._records:
                self._records[key] = AttemptRecord()

            record = self._records[key]
            # Evict old timestamps
            cutoff = now - settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS
            record.timestamps = [t for t in record.timestamps if t >= cutoff]

            record.timestamps.append(now)

            if len(record.timestamps) >= settings.LOGIN_RATE_LIMIT_MAX_ATTEMPTS:
                record.lockout_until = now + settings.LOGIN_RATE_LIMIT_LOCKOUT_SECONDS
                logger.warning(
                    "Rate limit triggered for key '%s'. Lockout applied for %d seconds.",
                    key,
                    settings.LOGIN_RATE_LIMIT_LOCKOUT_SECONDS,
                )
                return True, settings.LOGIN_RATE_LIMIT_LOCKOUT_SECONDS

            return False, 0

    async def reset(self, key: str) -> None:
        """Clear failed attempts for a key upon successful authentication."""
        async with self._lock:
            if key in self._records:
                del self._records[key]

    async def clear_all(self) -> None:
        """Reset all rate limiter records (useful for test isolation)."""
        async with self._lock:
            self._records.clear()


# Global singleton rate limiter instance
_limiter_instance: Optional[LoginRateLimiter] = None


def get_login_rate_limiter() -> LoginRateLimiter:
    """Return the global login rate limiter singleton."""
    global _limiter_instance
    if _limiter_instance is None:
        _limiter_instance = LoginRateLimiter()
    return _limiter_instance
