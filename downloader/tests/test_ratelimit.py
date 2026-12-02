import pytest

from auction_forever.config import Config
from auction_forever.downloader import Downloader
from auction_forever.ratelimit import BudgetExceeded, RateLimiter
from test_downloader import FakeClient


class FakeClock:
    def __init__(self):
        self.now = 1_000_000.0
        self.slept = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds
        self.slept += seconds


def test_per_second_limit_waits():
    clock = FakeClock()
    limiter = RateLimiter(per_second=10, per_hour=1000, optional_per_hour=500,
                          clock=clock, sleep=clock.sleep)
    for _ in range(25):
        limiter.acquire()
    assert clock.slept >= 2  # 25 requests at 10/s need at least 2 extra seconds
    assert len(limiter.take_unsaved()) == 25
    assert limiter.take_unsaved() == []


def test_hourly_limits():
    clock = FakeClock()
    limiter = RateLimiter(per_second=1000, per_hour=20, optional_per_hour=10,
                          clock=clock, sleep=clock.sleep)
    for _ in range(10):
        limiter.acquire(optional=True)
    with pytest.raises(BudgetExceeded):
        limiter.acquire(optional=True)
    for _ in range(10):
        limiter.acquire()  # auctions still allowed
    limiter.acquire()  # the 21st waits until the first request is an hour old
    assert clock.slept >= 3599


def test_preload_counts_requests_from_before_a_restart():
    clock = FakeClock()
    limiter = RateLimiter(per_second=1000, per_hour=100, optional_per_hour=5,
                          clock=clock, sleep=clock.sleep)
    limiter.preload([clock.now - 10] * 5 + [clock.now - 4000] * 50)
    assert limiter.used_last_hour() == 5
    with pytest.raises(BudgetExceeded):
        limiter.acquire(optional=True)


class CountingClient(FakeClient):
    def __init__(self):
        super().__init__()
        self.limiter = RateLimiter()

    def get(self, path, namespace=None, if_modified_since=None, optional=False):
        self.limiter.acquire(optional=optional)
        return super().get(path, namespace, if_modified_since, optional)


def test_requests_are_counted_and_saved(tmp_path):
    cfg = Config(client_id="a", client_secret="b", data_dir=str(tmp_path))
    client = CountingClient()
    result = Downloader(cfg, client=client).run_once()
    assert result.requests == len(client.calls)
    from auction_forever.dashboard_data import DashboardData
    usage = DashboardData(tmp_path / "history.db").api_usage()
    assert usage.last_run == result.requests
    assert usage.last_hour == usage.last_day == result.requests
