from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from alpaca.data.models.bars import Bar
from alpaca.data.models.quotes import Quote
from alpaca.data.models.snapshots import OptionsSnapshot, Snapshot
from alpaca.data.models.trades import (
    Trade,
    TradeCancel,
    TradeCorrection,
    TradingStatus,
)


def test_snapshot_none_raw_data_returns_empty_snapshot():
    snapshot = Snapshot("AAPL", None)  # type: ignore[arg-type]

    assert snapshot.symbol == "AAPL"
    assert snapshot.latest_trade is None
    assert snapshot.latest_quote is None
    assert snapshot.minute_bar is None
    assert snapshot.daily_bar is None
    assert snapshot.previous_daily_bar is None
    assert snapshot == Snapshot("AAPL", {})


def test_options_snapshot_none_raw_data_returns_empty_snapshot():
    symbol = "AAPL240119C00150000"
    snapshot = OptionsSnapshot(symbol, None)  # type: ignore[arg-type]

    assert snapshot.symbol == symbol
    assert snapshot.latest_trade is None
    assert snapshot.latest_quote is None
    assert snapshot.implied_volatility is None
    assert snapshot.greeks is None
    assert snapshot == OptionsSnapshot(symbol, {})


@pytest.mark.parametrize(
    "model_cls,required_fields",
    [
        (Bar, {"timestamp", "open", "high", "low", "close", "volume"}),
        (Quote, {"timestamp", "bid_price", "bid_size", "ask_price", "ask_size"}),
        (Trade, {"timestamp", "price", "size"}),
        (
            TradingStatus,
            {
                "timestamp",
                "status_code",
                "status_message",
                "reason_code",
                "reason_message",
            },
        ),
        (TradeCancel, {"timestamp", "exchange", "price", "size"}),
        (
            TradeCorrection,
            {
                "timestamp",
                "exchange",
                "original_price",
                "original_size",
                "original_conditions",
                "corrected_price",
                "corrected_size",
                "corrected_conditions",
            },
        ),
    ],
)
def test_models_none_raw_data_raises_validation_error(model_cls, required_fields):
    with pytest.raises(ValidationError) as exc_info:
        model_cls("AAPL", None)

    missing_fields = {err["loc"][0] for err in exc_info.value.errors()}
    assert required_fields.issubset(missing_fields)


def test_snapshot_and_trade_quote_models_still_parse_valid_raw_data():
    ts = datetime(2024, 1, 2, 15, 0, 0, tzinfo=timezone.utc)
    raw_trade = {"t": ts, "p": 185.5, "s": 100.0, "x": "V"}
    raw_quote = {"t": ts, "bp": 185.4, "bs": 2.0, "ap": 185.6, "as": 3.0}

    trade = Trade("AAPL", raw_trade)
    quote = Quote("AAPL", raw_quote)
    snapshot = Snapshot("AAPL", {"latestTrade": raw_trade, "latestQuote": raw_quote})
    opt_snapshot = OptionsSnapshot(
        "AAPL240119C00150000",
        {"latestTrade": raw_trade, "impliedVolatility": 0.25},
    )

    assert trade.price == 185.5
    assert quote.bid_price == 185.4
    assert snapshot.latest_trade == trade
    assert snapshot.latest_quote == quote
    assert opt_snapshot.implied_volatility == 0.25
    assert opt_snapshot.latest_trade is not None
    assert opt_snapshot.latest_trade.price == 185.5
