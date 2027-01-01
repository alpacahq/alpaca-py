from datetime import datetime, timedelta, timezone, tzinfo

import pandas as pd
import pytest

from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame


class NoOffsetTimezone(tzinfo):
    def utcoffset(self, dt):
        return None


class NaiveDateTime(datetime):
    def astimezone(self, tz=None):
        raise AssertionError("Naive datetime must not be converted from local time")


@pytest.mark.parametrize(
    "start",
    [
        datetime(2026, 12, 1, 10),
        NaiveDateTime(2026, 12, 1, 10, tzinfo=NoOffsetTimezone()),
        datetime(2026, 12, 1, 12, tzinfo=timezone(timedelta(hours=2))),
    ],
    ids=["no-tzinfo", "no-utc-offset", "aware"],
)
def test_stock_bars_request_serializes_time_bounds_as_utc(start):
    request = StockBarsRequest(
        symbol_or_symbols="AAPL",
        timeframe=TimeFrame.Hour,
        start=start,
        end=start + timedelta(hours=2),
    )

    fields = request.to_request_fields()

    assert fields["start"] == "2026-12-01T10:00:00+00:00"
    assert fields["end"] == "2026-12-01T12:00:00+00:00"


@pytest.mark.parametrize("bound", ["start", "end"])
def test_stock_bars_request_accepts_nat_bounds(bound):
    request = StockBarsRequest(
        symbol_or_symbols="AAPL",
        timeframe=TimeFrame.Hour,
        **{bound: pd.NaT},
    )

    assert getattr(request, bound) is pd.NaT
