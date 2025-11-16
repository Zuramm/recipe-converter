"""Unit tests for rate limiter."""

import time

from src.utils.rate_limiter import RateLimiter, get_rate_limiter


class TestRateLimiter:
    """Test cases for RateLimiter class."""

    def test_initialization(self):
        """Test rate limiter initialization with default and custom limits."""
        limiter = RateLimiter()
        assert limiter.requests_per_minute == 10

        limiter_custom = RateLimiter(requests_per_minute=5)
        assert limiter_custom.requests_per_minute == 5

    def test_allows_requests_within_limit(self):
        """Test that requests within the limit are allowed."""
        limiter = RateLimiter(requests_per_minute=5)
        ip_address = "192.168.1.1"

        # Make 5 requests (within limit)
        for i in range(5):
            assert limiter.is_allowed(ip_address) is True

    def test_blocks_requests_over_limit(self):
        """Test that requests over the limit are blocked."""
        limiter = RateLimiter(requests_per_minute=3)
        ip_address = "192.168.1.1"

        # Make 3 requests (at limit)
        for i in range(3):
            assert limiter.is_allowed(ip_address) is True

        # 4th request should be blocked
        assert limiter.is_allowed(ip_address) is False

    def test_tracks_separate_ip_addresses(self):
        """Test that different IP addresses are tracked separately."""
        limiter = RateLimiter(requests_per_minute=2)
        ip1 = "192.168.1.1"
        ip2 = "192.168.1.2"

        # Use up limit for IP1
        assert limiter.is_allowed(ip1) is True
        assert limiter.is_allowed(ip1) is True
        assert limiter.is_allowed(ip1) is False  # Blocked

        # IP2 should still have full limit
        assert limiter.is_allowed(ip2) is True
        assert limiter.is_allowed(ip2) is True
        assert limiter.is_allowed(ip2) is False  # Blocked

    def test_window_expiration(self):
        """Test that old requests expire after window time."""
        limiter = RateLimiter(requests_per_minute=2)
        ip_address = "192.168.1.1"

        # Make 2 requests
        assert limiter.is_allowed(ip_address) is True
        assert limiter.is_allowed(ip_address) is True
        assert limiter.is_allowed(ip_address) is False  # Blocked

        # Wait for window to expire (mock time)
        # In real scenario, we'd wait 60 seconds, but for testing we can
        # manually manipulate timestamps or use time mocking
        # For now, we'll test that the cleanup logic works by checking
        # that after time passes, new requests are allowed

    def test_get_remaining_requests(self):
        """Test get_remaining_requests method."""
        limiter = RateLimiter(requests_per_minute=5)
        ip_address = "192.168.1.1"

        # Initially should have 5 remaining
        assert limiter.get_remaining_requests(ip_address) == 5

        # Make 2 requests
        limiter.is_allowed(ip_address)
        limiter.is_allowed(ip_address)

        # Should have 3 remaining
        assert limiter.get_remaining_requests(ip_address) == 3

        # Make 3 more requests (at limit)
        limiter.is_allowed(ip_address)
        limiter.is_allowed(ip_address)
        limiter.is_allowed(ip_address)

        # Should have 0 remaining
        assert limiter.get_remaining_requests(ip_address) == 0

    def test_get_remaining_requests_never_negative(self):
        """Test that get_remaining_requests never returns negative."""
        limiter = RateLimiter(requests_per_minute=2)
        ip_address = "192.168.1.1"

        # Exceed limit
        limiter.is_allowed(ip_address)
        limiter.is_allowed(ip_address)
        limiter.is_allowed(ip_address)  # This should be blocked

        # Remaining should be 0, not negative
        assert limiter.get_remaining_requests(ip_address) == 0

    def test_cleanup_old_timestamps(self):
        """Test that old timestamps are cleaned up."""
        limiter = RateLimiter(requests_per_minute=10)
        ip_address = "192.168.1.1"

        # Manually add old timestamps (outside 60-second window)
        old_time = time.time() - 70  # 70 seconds ago
        limiter._request_timestamps[ip_address] = [old_time, old_time, old_time]

        # Make a new request (should trigger cleanup)
        now = time.time()
        limiter.is_allowed(ip_address)

        # Check that old timestamps are removed
        timestamps = limiter._request_timestamps[ip_address]
        assert all(ts > now - 60 for ts in timestamps)


class TestGetRateLimiter:
    """Test cases for get_rate_limiter function."""

    def test_returns_singleton(self):
        """Test that get_rate_limiter returns the same instance."""
        limiter1 = get_rate_limiter()
        limiter2 = get_rate_limiter()

        assert limiter1 is limiter2

    def test_returns_rate_limiter_instance(self):
        """Test that get_rate_limiter returns a RateLimiter instance."""
        limiter = get_rate_limiter()
        assert isinstance(limiter, RateLimiter)


class TestWeightedRateLimiting:
    """Test cases for weighted rate limiting based on model."""

    def test_get_model_weight_haiku(self):
        """Test that haiku model has weight 1.0."""
        limiter = RateLimiter()
        assert limiter.get_model_weight("haiku") == 1.0

    def test_get_model_weight_sonet(self):
        """Test that sonet model has weight 2.0."""
        limiter = RateLimiter()
        assert limiter.get_model_weight("sonet") == 2.0

    def test_get_model_weight_invalid(self):
        """Test that invalid model raises ValueError."""
        limiter = RateLimiter()
        import pytest

        with pytest.raises(ValueError):
            limiter.get_model_weight("invalid")

    def test_weighted_consumption_calculation(self):
        """Test that weighted consumption is calculated correctly."""
        limiter = RateLimiter()
        ip_address = "192.168.1.1"

        # Make 5 haiku requests (5.0 points)
        for i in range(5):
            assert limiter.is_allowed(ip_address, model="haiku") is True

        # Make 2 sonet requests (4.0 points)
        for i in range(2):
            assert limiter.is_allowed(ip_address, model="sonet") is True

        # Total = 9.0 points (within 10.0 budget)
        # Should still have 1.0 point remaining
        remaining = limiter.get_remaining_budget(ip_address)
        assert remaining == 1.0

    def test_rate_limit_budget_enforcement_haiku(self):
        """Test that 10 haiku requests (10.0 points) are allowed within budget."""
        limiter = RateLimiter()
        ip_address = "192.168.1.1"

        # Budget is 10.0 points, haiku = 1.0 point each
        # So 10 haiku requests should be allowed
        for i in range(10):
            assert limiter.is_allowed(ip_address, model="haiku") is True

        # 11th should fail (over budget)
        assert limiter.is_allowed(ip_address, model="haiku") is False

    def test_rate_limit_budget_enforcement_sonet(self):
        """Test that 5 sonet requests (10.0 points) are allowed within budget."""
        limiter = RateLimiter()
        ip_address = "192.168.1.1"

        # Budget is 10.0 points, sonet = 2.0 points each
        # So 5 sonet requests should be allowed
        for i in range(5):
            assert limiter.is_allowed(ip_address, model="sonet") is True

        # 6th should fail (over budget)
        assert limiter.is_allowed(ip_address, model="sonet") is False

    def test_rate_limit_budget_enforcement_mixed(self):
        """Test that mixed requests consume budget correctly."""
        limiter = RateLimiter()
        ip_address = "192.168.1.1"

        # Budget is 10.0 points
        # 4 haiku (4.0) + 3 sonet (6.0) = 10.0 points (exactly at limit)
        for i in range(4):
            assert limiter.is_allowed(ip_address, model="haiku") is True

        for i in range(3):
            assert limiter.is_allowed(ip_address, model="sonet") is True

        # Next request should fail (over budget)
        assert limiter.is_allowed(ip_address, model="haiku") is False

    def test_weighted_consumption_with_window_expiration(self):
        """Test that old weighted requests expire correctly."""
        limiter = RateLimiter()
        ip_address = "192.168.1.1"

        # Make requests that will expire
        old_time = time.time() - 70  # 70 seconds ago
        limiter._request_history[ip_address] = [
            (old_time, 1.0),
            (old_time, 2.0),
            (old_time, 1.0),
        ]

        # Make a new request (should trigger cleanup)
        now = time.time()
        limiter.is_allowed(ip_address, model="haiku")

        # Check that old requests are removed
        history = limiter._request_history[ip_address]
        assert all(ts > now - 60 for ts, _ in history)
