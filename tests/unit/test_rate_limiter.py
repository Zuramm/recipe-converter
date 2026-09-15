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

        # Make 5 haiku requests (5.0 points, within 10.0 budget)
        for i in range(5):
            assert limiter.is_allowed(ip_address, model="haiku") is True

    def test_blocks_requests_over_limit(self):
        """Test that requests over the limit are blocked."""
        limiter = RateLimiter(requests_per_minute=3)
        ip_address = "192.168.1.1"

        # Make 3 requests with haiku (weight 1.0 each = 3.0 points)
        for i in range(3):
            assert limiter.is_allowed(ip_address, model="haiku") is True

        # 4th request should be blocked (would exceed budget if allowed)
        # But wait - budget is 10.0, so 4 haiku requests (4.0 points) should still be allowed
        # Let's test with a smaller budget scenario: make 10 haiku requests to use up budget
        limiter2 = RateLimiter()
        ip_address2 = "192.168.1.2"
        # Make 10 haiku requests (10.0 points = full budget)
        for i in range(10):
            assert limiter2.is_allowed(ip_address2, model="haiku") is True

        # 11th request should be blocked
        assert limiter2.is_allowed(ip_address2, model="haiku") is False

    def test_tracks_separate_ip_addresses(self):
        """Test that different IP addresses are tracked separately."""
        limiter = RateLimiter(requests_per_minute=2)
        ip1 = "192.168.1.1"
        ip2 = "192.168.1.2"

        # Use up budget for IP1 (10 haiku requests = 10.0 points)
        for i in range(10):
            assert limiter.is_allowed(ip1, model="haiku") is True
        assert limiter.is_allowed(ip1, model="haiku") is False  # Blocked

        # IP2 should still have full budget
        for i in range(10):
            assert limiter.is_allowed(ip2, model="haiku") is True
        assert limiter.is_allowed(ip2, model="haiku") is False  # Blocked

    def test_window_expiration(self):
        """Test that old requests expire after window time."""
        limiter = RateLimiter(requests_per_minute=2)
        ip_address = "192.168.1.1"

        # Make 10 haiku requests to use up budget (10.0 points)
        for i in range(10):
            assert limiter.is_allowed(ip_address, model="haiku") is True
        assert limiter.is_allowed(ip_address, model="haiku") is False  # Blocked

        # Manually add old timestamps (outside 60-second window)
        old_time = time.time() - 70  # 70 seconds ago
        limiter._request_history[ip_address] = [(old_time, 1.0) for _ in range(10)]

        # Make a new request (should trigger cleanup and allow it)
        assert limiter.is_allowed(ip_address, model="haiku") is True

    def test_get_remaining_requests(self):
        """Test get_remaining_requests method."""
        limiter = RateLimiter(requests_per_minute=5)
        ip_address = "192.168.1.1"

        # Initially should have 5 remaining (budget 10.0 / sonet weight 2.0 = 5)
        assert limiter.get_remaining_requests(ip_address) == 5

        # Make 2 sonet requests (4.0 points)
        limiter.is_allowed(ip_address, model="sonet")
        limiter.is_allowed(ip_address, model="sonet")

        # Should have 3 remaining (6.0 points remaining / 2.0 = 3)
        assert limiter.get_remaining_requests(ip_address) == 3

        # Make 3 more sonet requests (6.0 points, total 10.0 = at limit)
        limiter.is_allowed(ip_address, model="sonet")
        limiter.is_allowed(ip_address, model="sonet")
        limiter.is_allowed(ip_address, model="sonet")

        # Should have 0 remaining
        assert limiter.get_remaining_requests(ip_address) == 0

    def test_get_remaining_requests_never_negative(self):
        """Test that get_remaining_requests never returns negative."""
        limiter = RateLimiter(requests_per_minute=2)
        ip_address = "192.168.1.1"

        # Use up budget (10 sonet requests = 20.0 points, but budget is 10.0)
        # Make 5 sonet requests to use up full budget (10.0 points)
        for i in range(5):
            limiter.is_allowed(ip_address, model="sonet")
        limiter.is_allowed(ip_address, model="sonet")  # This should be blocked

        # Remaining should be 0, not negative
        assert limiter.get_remaining_requests(ip_address) == 0

    def test_cleanup_old_timestamps(self):
        """Test that old timestamps are cleaned up."""
        limiter = RateLimiter(requests_per_minute=10)
        ip_address = "192.168.1.1"

        # Manually add old timestamps (outside 60-second window)
        old_time = time.time() - 70  # 70 seconds ago
        limiter._request_history[ip_address] = [
            (old_time, 1.0),
            (old_time, 1.0),
            (old_time, 1.0),
        ]

        # Make a new request (should trigger cleanup)
        now = time.time()
        limiter.is_allowed(ip_address, model="haiku")

        # Check that old timestamps are removed
        history = limiter._request_history[ip_address]
        assert all(ts > now - 60 for ts, _ in history)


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

    def test_get_model_weight_nova_and_opus(self):
        limiter = RateLimiter()
        assert limiter.get_model_weight("nova-lite") == 1.0
        assert limiter.get_model_weight("nova-pro") == 2.0
        assert limiter.get_model_weight("opus") == 4.0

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
