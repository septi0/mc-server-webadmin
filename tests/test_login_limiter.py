from mcadmin.libraries import login_limiter as module
from mcadmin.libraries.login_limiter import LoginLimiter


def test_blocks_after_max_attempts():
    limiter = LoginLimiter(max_attempts=5)

    assert all(limiter.reserve("10.0.0.1") for _ in range(5))
    assert not limiter.reserve("10.0.0.1")
    assert limiter.reserve("10.0.0.2")


def test_clear_resets_ip():
    limiter = LoginLimiter(max_attempts=2)
    limiter.reserve("10.0.0.1")
    limiter.reserve("10.0.0.1")
    limiter.clear("10.0.0.1")

    assert limiter.reserve("10.0.0.1")


def test_window_expires(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(module.time, "monotonic", lambda: now[0])
    limiter = LoginLimiter(max_attempts=1, window=60)

    assert limiter.reserve("10.0.0.1")
    assert not limiter.reserve("10.0.0.1")

    now[0] += 61
    assert limiter.reserve("10.0.0.1")


def test_tracked_ips_are_capped():
    limiter = LoginLimiter(max_attempts=1, max_tracked=3)

    for i in range(5):
        limiter.reserve(f"10.0.0.{i}")

    # the oldest entries were dropped, so their attempts are forgotten
    assert limiter.reserve("10.0.0.0")
    assert not limiter.reserve("10.0.0.4")
