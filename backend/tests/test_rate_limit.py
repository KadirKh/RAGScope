from __future__ import annotations

from app.core.rate_limit import InMemoryRateLimiter


def test_rate_limiter_enforces_limit_and_resets() -> None:
    limiter = InMemoryRateLimiter(limit=2, window_seconds=60)

    assert limiter.allow("client") is True
    assert limiter.allow("client") is True
    assert limiter.allow("client") is False

    limiter.clear()

    assert limiter.allow("client") is True
