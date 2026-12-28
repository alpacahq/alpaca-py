from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from alpaca.data.historical.crypto import CryptoHistoricalDataClient
from alpaca.data.models.orderbooks import Orderbook, OrderbookQuote
from alpaca.data.requests import CryptoLatestOrderbookRequest


def test_orderbook_missing_bids():
    ob = Orderbook(
        "BTC/USD",
        {
            "t": "2024-01-01T00:00:00Z",
            "a": [{"p": 65128.5, "s": 1.25}],
        },
    )
    assert ob.symbol == "BTC/USD"
    assert ob.timestamp == datetime(2024, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
    assert ob.bids == []
    assert ob.asks == [OrderbookQuote(price=65128.5, size=1.25)]
    assert ob.reset is False


def test_orderbook_missing_asks():
    ob = Orderbook(
        "BTC/USD",
        {
            "t": "2024-01-01T00:00:00Z",
            "b": [{"p": 65127.0, "s": 2.5}],
        },
    )
    assert ob.bids == [OrderbookQuote(price=65127.0, size=2.5)]
    assert ob.asks == []
    assert ob.reset is False


@pytest.mark.parametrize(
    "raw_data",
    [
        {"t": "2024-01-01T00:00:00Z"},
        {"t": "2024-01-01T00:00:00Z", "b": None, "a": None},
        {"t": "2024-01-01T00:00:00Z", "b": [], "a": None, "r": True},
    ],
)
def test_orderbook_missing_or_null_sides(raw_data):
    ob = Orderbook("ETH/USD", raw_data)
    assert ob.bids == []
    assert ob.asks == []
    assert ob.reset is raw_data.get("r", False)


def test_orderbook_quote_populate_by_name_and_roundtrip():
    by_alias = OrderbookQuote(p=100.0, s=1.5)
    by_name = OrderbookQuote(price=100.0, size=1.5)

    assert by_name == by_alias
    assert by_name.price == 100.0
    assert by_name.size == 1.5

    assert OrderbookQuote(**by_alias.model_dump()) == by_alias
    assert OrderbookQuote(**by_alias.model_dump(by_alias=True)) == by_alias

    with pytest.raises(ValidationError):
        by_name.price = "not-a-float"  # type: ignore[assignment]


def test_get_crypto_latest_orderbook_one_sided(
    reqmock, crypto_client: CryptoHistoricalDataClient
):
    reqmock.get(
        "https://data.alpaca.markets/v1beta3/crypto/us/latest/orderbooks?symbols=BTC%2FUSD",
        text="""
        {
            "orderbooks": {
                "BTC/USD": {
                    "t": "2024-01-01T00:00:00Z",
                    "b": [{"p": 42000.0, "s": 0.5}]
                }
            }
        }
        """,
    )

    books = crypto_client.get_crypto_latest_orderbook(
        CryptoLatestOrderbookRequest(symbol_or_symbols="BTC/USD")
    )

    assert "BTC/USD" in books
    assert books["BTC/USD"].bids == [OrderbookQuote(price=42000.0, size=0.5)]
    assert books["BTC/USD"].asks == []
