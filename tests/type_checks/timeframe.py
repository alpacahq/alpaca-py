"""Static type-check fixture for the ``TimeFrame`` presets and ``TimeFrameUnit`` members (issue #946).

Checked by mypy (``make typecheck`` and CI), never imported or collected by pytest. The documented usage below
must type-check: a preset such as ``TimeFrame.Day`` is a ``TimeFrame``, and ``TimeFrameUnit.Day`` is a
``TimeFrameUnit``, not a ``str``.
"""

from datetime import datetime

from typing_extensions import assert_type

from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame, TimeFrameUnit


def preset_is_a_timeframe() -> None:
    assert_type(TimeFrame.Minute, TimeFrame)
    assert_type(TimeFrame.Hour, TimeFrame)
    assert_type(TimeFrame.Day, TimeFrame)
    assert_type(TimeFrame.Week, TimeFrame)
    assert_type(TimeFrame.Month, TimeFrame)


def preset_passes_as_the_timeframe() -> None:
    StockBarsRequest(
        symbol_or_symbols="AAPL",
        timeframe=TimeFrame.Day,
        start=datetime(2026, 1, 2),
        end=datetime(2026, 1, 9),
    )


def unit_member_is_a_timeframe_unit() -> None:
    unit: TimeFrameUnit = TimeFrameUnit.Day
    TimeFrame(1, TimeFrameUnit.Day)
    TimeFrame(5, unit)
