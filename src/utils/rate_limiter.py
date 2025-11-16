"""In-memory rate limiting implementation."""

import time
from collections import defaultdict
from typing import Dict, List, Tuple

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
    """In-memory rate limiter tracking weighted consumption per IP address."""

    def __init__(self, requests_per_minute: int = REQUESTS_PER_MINUTE):
        """
        Initialize rate limiter.

        Args:
            requests_per_minute: Maximum number of requests allowed per minute
                (kept for backward compatibility, but weighted budget takes precedence)
        """
        self.requests_per_minute = requests_per_minute
        # Store (timestamp, weight) tuples for weighted tracking
        self._request_history: Dict[str, List[Tuple[float, float]]] = defaultdict(list)

    def is_allowed(self, ip_address: str, model: str = "sonet") -> bool:
        """
        Check if request from IP address is allowed under weighted rate limit.

        Args:
            ip_address: Client IP address
            model: Model identifier ("haiku" or "sonet"). Defaults to "sonet" for backward compatibility.

        Returns:
            True if request is allowed, False if rate limit exceeded
        """
        now = time.time()
        cutoff_time = now - WINDOW_SECONDS

        # Get weight for the model
        weight = self.get_model_weight(model)

        # Clean up old requests outside the window
        history = self._request_history[ip_address]
        self._request_history[ip_address] = [(ts, w) for ts, w in history if ts > cutoff_time]

        # Calculate current weighted consumption
        current_consumption = sum(w for _, w in self._request_history[ip_address])

        # Check if adding this request would exceed budget
        if current_consumption + weight > RATE_LIMIT_BUDGET:
            logger.warning(
                "Rate limit exceeded",
                extra={
                    "ip_address": ip_address,
                    "model": model,
                    "weight": weight,
                    "current_consumption": current_consumption,
                    "budget": RATE_LIMIT_BUDGET,
                },
            )
            return False

        # Record this request with its weight
        self._request_history[ip_address].append((now, weight))
        logger.debug(
            "Request allowed",
            extra={
                "ip_address": ip_address,
                "model": model,
                "weight": weight,
                "new_consumption": current_consumption + weight,
                "budget": RATE_LIMIT_BUDGET,
            },
        )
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

    def get_remaining_budget(self, ip_address: str) -> float:
        """
        Get remaining budget (in points) for IP address in current window.

        Args:
            ip_address: Client IP address

        Returns:
            Remaining budget in points
        """
        now = time.time()
        cutoff_time = now - WINDOW_SECONDS

        # Clean up old requests
        history = self._request_history[ip_address]
        self._request_history[ip_address] = [(ts, w) for ts, w in history if ts > cutoff_time]

        current_consumption = sum(w for _, w in self._request_history[ip_address])
        return max(0.0, RATE_LIMIT_BUDGET - current_consumption)

    def get_remaining_requests(self, ip_address: str) -> int:
        """
        Get number of remaining requests for IP address in current window.
        Kept for backward compatibility, but uses weighted budget calculation.

        Args:
            ip_address: Client IP address

        Returns:
            Estimated number of remaining requests (assuming sonet weight)
        """
        remaining_budget = self.get_remaining_budget(ip_address)
        # Estimate based on sonet weight (most conservative)
        return int(remaining_budget / MODEL_WEIGHTS["sonet"])

    def reset(self):
        """
        Reset rate limiter state (clear all request history).
        Useful for testing.
        """
        self._request_history.clear()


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
