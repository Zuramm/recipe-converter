"""In-memory rate limiting implementation."""

import time
from collections import defaultdict
from typing import Dict, List

from src.utils.logging import get_logger

logger = get_logger(__name__)

# Rate limit configuration
REQUESTS_PER_MINUTE = 10
WINDOW_SECONDS = 60

# Model weight configuration for weighted rate limiting
# Each model consumes different amounts of the rate limit budget
MODEL_WEIGHTS = {
    "haiku": 1.0,
    "sonet": 2.0,
}

# Rate limit budget in points per minute
RATE_LIMIT_BUDGET = 10.0


class RateLimiter:
    """In-memory rate limiter tracking requests per IP address."""

    def __init__(self, requests_per_minute: int = REQUESTS_PER_MINUTE):
        """
        Initialize rate limiter.

        Args:
            requests_per_minute: Maximum number of requests allowed per minute
        """
        self.requests_per_minute = requests_per_minute
        self._request_timestamps: Dict[str, List[float]] = defaultdict(list)

    def is_allowed(self, ip_address: str) -> bool:
        """
        Check if request from IP address is allowed under rate limit.

        Args:
            ip_address: Client IP address

        Returns:
            True if request is allowed, False if rate limit exceeded
        """
        now = time.time()
        cutoff_time = now - WINDOW_SECONDS

        # Clean up old timestamps outside the window
        timestamps = self._request_timestamps[ip_address]
        self._request_timestamps[ip_address] = [ts for ts in timestamps if ts > cutoff_time]

        # Check if limit exceeded
        current_count = len(self._request_timestamps[ip_address])
        if current_count >= self.requests_per_minute:
            logger.warning(
                "Rate limit exceeded",
                extra={
                    "ip_address": ip_address,
                    "count": current_count,
                    "limit": self.requests_per_minute,
                },
            )
            return False

        # Record this request
        self._request_timestamps[ip_address].append(now)
        return True

    def get_model_weight(self, model: str) -> float:
        """
        Get rate limit weight for a model.

        Args:
            model: Model identifier ("haiku" or "sonet")

        Returns:
            Weight value for the model

        Raises:
            ValueError: If model is not recognized
        """
        if model not in MODEL_WEIGHTS:
            raise ValueError(f"Invalid model '{model}'. Valid models: {list(MODEL_WEIGHTS.keys())}")
        return MODEL_WEIGHTS[model]

    def get_remaining_requests(self, ip_address: str) -> int:
        """
        Get number of remaining requests for IP address in current window.

        Args:
            ip_address: Client IP address

        Returns:
            Number of remaining requests
        """
        now = time.time()
        cutoff_time = now - WINDOW_SECONDS

        # Clean up old timestamps
        timestamps = self._request_timestamps[ip_address]
        self._request_timestamps[ip_address] = [ts for ts in timestamps if ts > cutoff_time]

        current_count = len(self._request_timestamps[ip_address])
        return max(0, self.requests_per_minute - current_count)


# Global rate limiter instance
_rate_limiter: RateLimiter = None


def get_rate_limiter() -> RateLimiter:
    """
    Get or create global rate limiter instance.

    Returns:
        RateLimiter instance
    """
    global _rate_limiter
    if _rate_limiter is None:
        _rate_limiter = RateLimiter()
    return _rate_limiter
