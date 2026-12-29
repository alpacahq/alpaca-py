import pytest

from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

PRESET_EQUIVALENTS = [
    (TimeFrame.Minute, 1, TimeFrameUnit.Minute, "1Min"),
    (TimeFrame.Hour, 1, TimeFrameUnit.Hour, "1Hour"),
    (TimeFrame.Day, 1, TimeFrameUnit.Day, "1Day"),
    (TimeFrame.Week, 1, TimeFrameUnit.Week, "1Week"),
    (TimeFrame.Month, 1, TimeFrameUnit.Month, "1Month"),
]


def test_timeframe_preset_equals_itself():
    assert TimeFrame.Minute == TimeFrame.Minute
    assert TimeFrame.Hour == TimeFrame.Hour
    assert TimeFrame.Day == TimeFrame.Day
    assert TimeFrame.Week == TimeFrame.Week
    assert TimeFrame.Month == TimeFrame.Month


@pytest.mark.parametrize(("preset", "amount", "unit", "api_value"), PRESET_EQUIVALENTS)
def test_timeframe_preset_equals_constructed(preset, amount, unit, api_value):
    constructed = TimeFrame(amount, unit)
    assert preset == constructed
    assert constructed == preset
    assert not (preset != constructed)
    assert hash(preset) == hash(constructed)
    assert str(preset) == api_value
    assert str(constructed) == api_value


def test_timeframe_constructed_equality():
    tf1 = TimeFrame(5, TimeFrameUnit.Minute)
    tf2 = TimeFrame(5, TimeFrameUnit.Minute)
    tf_diff_amount = TimeFrame(15, TimeFrameUnit.Minute)
    tf_diff_unit = TimeFrame(5, TimeFrameUnit.Hour)

    assert tf1 == tf2
    assert not (tf1 != tf2)
    assert tf1 != tf_diff_amount
    assert tf1 != tf_diff_unit
    assert TimeFrame.Day != TimeFrame.Hour


@pytest.mark.parametrize(
    "other",
    [
        "1Day",
        "1Min",
        1,
        None,
        TimeFrameUnit.Day,
        (1, TimeFrameUnit.Day),
    ],
)
def test_timeframe_equality_with_non_timeframe_returns_not_implemented(other):
    tf = TimeFrame.Day
    assert tf.__eq__(other) is NotImplemented
    assert tf != other
    assert not (tf == other)


def test_timeframe_hashable_in_sets_and_dicts():
    tf_set = {
        TimeFrame.Day,
        TimeFrame.Day,
        TimeFrame(1, TimeFrameUnit.Day),
        TimeFrame(5, TimeFrameUnit.Minute),
        TimeFrame(5, TimeFrameUnit.Minute),
    }
    assert len(tf_set) == 2
    assert TimeFrame.Day in tf_set
    assert TimeFrame(1, TimeFrameUnit.Day) in tf_set
    assert TimeFrame(5, TimeFrameUnit.Minute) in tf_set
    assert TimeFrame(15, TimeFrameUnit.Minute) not in tf_set

    mapping = {
        TimeFrame.Day: "daily",
        TimeFrame(5, TimeFrameUnit.Minute): "5m",
    }
    assert mapping[TimeFrame.Day] == "daily"
    assert mapping[TimeFrame(1, TimeFrameUnit.Day)] == "daily"
    assert mapping[TimeFrame(5, TimeFrameUnit.Minute)] == "5m"


@pytest.mark.parametrize(
    ("tf", "expected_repr", "expected_str"),
    [
        (TimeFrame.Minute, "TimeFrame(amount=1, unit=TimeFrameUnit.Minute)", "1Min"),
        (TimeFrame.Hour, "TimeFrame(amount=1, unit=TimeFrameUnit.Hour)", "1Hour"),
        (TimeFrame.Day, "TimeFrame(amount=1, unit=TimeFrameUnit.Day)", "1Day"),
        (TimeFrame.Week, "TimeFrame(amount=1, unit=TimeFrameUnit.Week)", "1Week"),
        (TimeFrame.Month, "TimeFrame(amount=1, unit=TimeFrameUnit.Month)", "1Month"),
        (
            TimeFrame(5, TimeFrameUnit.Minute),
            "TimeFrame(amount=5, unit=TimeFrameUnit.Minute)",
            "5Min",
        ),
        (
            TimeFrame(6, TimeFrameUnit.Month),
            "TimeFrame(amount=6, unit=TimeFrameUnit.Month)",
            "6Month",
        ),
    ],
)
def test_timeframe_repr_and_str(tf, expected_repr, expected_str):
    assert repr(tf) == expected_repr
    assert str(tf) == expected_str
    recreated = eval(repr(tf), {"TimeFrame": TimeFrame, "TimeFrameUnit": TimeFrameUnit})
    assert recreated == tf


def test_timeframe_properties_are_read_only():
    tf = TimeFrame(5, TimeFrameUnit.Minute)
    with pytest.raises(AttributeError):
        tf.amount = 10  # type: ignore[misc]
    with pytest.raises(AttributeError):
        tf.unit = TimeFrameUnit.Hour  # type: ignore[misc]


def test_request_model_equality_with_timeframe():
    req1 = StockBarsRequest(symbol_or_symbols="AAPL", timeframe=TimeFrame.Day)
    req2 = StockBarsRequest(
        symbol_or_symbols="AAPL", timeframe=TimeFrame(1, TimeFrameUnit.Day)
    )
    req3 = StockBarsRequest(symbol_or_symbols="AAPL", timeframe=TimeFrame.Hour)

    assert req1 == req2
    assert req1 != req3
