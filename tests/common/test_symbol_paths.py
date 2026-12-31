from uuid import UUID

import pytest
import requests_mock

from alpaca.broker.client import BrokerClient
from alpaca.data.historical.logo import LogoClient
from alpaca.data.historical.option import OptionHistoricalDataClient
from alpaca.data.historical.stock import StockHistoricalDataClient
from alpaca.data.requests import (
    StockAuctionsForSymbolRequest,
    StockBarsForSymbolRequest,
    StockLatestBarForSymbolRequest,
    StockLatestQuoteForSymbolRequest,
    StockLatestTradeForSymbolRequest,
    StockQuotesForSymbolRequest,
    StockSnapshotForSymbolRequest,
    StockTradesForSymbolRequest,
)
from alpaca.data.timeframe import TimeFrame
from alpaca.trading.client import TradingClient

ID = "904837e3-3b76-47ec-b432-046db621571b"

TRADING_CALLS = [
    (lambda c, s: c.get_open_position(s), "/v2/positions/{}"),
    (lambda c, s: c.close_position(s), "/v2/positions/{}"),
    (lambda c, s: c.get_asset(s), "/v2/assets/{}"),
    (
        lambda c, s: c.remove_asset_from_watchlist_by_id(ID, s),
        f"/v2/watchlists/{ID}/{{}}",
    ),
]

BROKER_CALLS = [
    (
        lambda c, s: c.get_open_position_for_account(ID, s),
        f"/v1/trading/accounts/{ID}/positions/{{}}",
    ),
    (
        lambda c, s: c.close_position_for_account(ID, s),
        f"/v1/trading/accounts/{ID}/positions/{{}}",
    ),
    (
        lambda c, s: c.remove_asset_from_watchlist_for_account_by_id(ID, ID, s),
        f"/v1/trading/accounts/{ID}/watchlists/{ID}/{{}}",
    ),
    (lambda c, s: c.get_asset(s), "/v1/assets/{}"),
]


@pytest.mark.parametrize(
    ("symbol", "segment"),
    [
        ("BTC/USD", "BTC%2FUSD"),
        ("BTC%2FUSD", "BTC%2FUSD"),
        ("BTCUSD", "BTCUSD"),
        ("BRK.B", "BRK.B"),
        (UUID(ID), ID),
    ],
)
@pytest.mark.parametrize(
    ("client_class", "call", "path"),
    [(TradingClient, *case) for case in TRADING_CALLS]
    + [(BrokerClient, *case) for case in BROKER_CALLS],
)
def test_symbol_is_a_single_path_segment(client_class, call, path, symbol, segment):
    client = client_class("key", "secret", raw_data=True)

    with requests_mock.Mocker() as mocker:
        mocker.register_uri(requests_mock.ANY, requests_mock.ANY, json={})
        call(client, symbol)

    url = mocker.last_request.url.split("?")[0]
    assert url.endswith(path.format(segment))


# Release-only symbol paths. They follow the same rule as the routes above: a slash
# is encoded and an already encoded symbol is left as is.
OTHER_SYMBOL_CALLS = [
    (
        TradingClient,
        lambda c, s: c.do_not_exercise_option(s),
        "/v2/positions/{}/do-not-exercise",
    ),
    (
        BrokerClient,
        lambda c, s: c.do_not_exercise_options_position_for_account(ID, s),
        f"/v1/trading/accounts/{ID}/positions/{{}}/do-not-exercise",
    ),
    (BrokerClient, lambda c, s: c.get_option_contract(s), "/v1/options/contracts/{}"),
    (BrokerClient, lambda c, s: c.get_logo(s), "/v1beta1/logos/{}"),
    (LogoClient, lambda c, s: c.get_logo(s), "/v1beta1/logos/{}"),
    (
        StockHistoricalDataClient,
        lambda c, s: c.get_stock_bars_for_symbol(
            StockBarsForSymbolRequest(symbol=s, timeframe=TimeFrame.Day)
        ),
        "/v2/stocks/{}/bars",
    ),
    (
        StockHistoricalDataClient,
        lambda c, s: c.get_stock_quotes_for_symbol(
            StockQuotesForSymbolRequest(symbol=s)
        ),
        "/v2/stocks/{}/quotes",
    ),
    (
        StockHistoricalDataClient,
        lambda c, s: c.get_stock_trades_for_symbol(
            StockTradesForSymbolRequest(symbol=s)
        ),
        "/v2/stocks/{}/trades",
    ),
    (
        StockHistoricalDataClient,
        lambda c, s: c.get_stock_latest_bar_for_symbol(
            StockLatestBarForSymbolRequest(symbol=s)
        ),
        "/v2/stocks/{}/bars/latest",
    ),
    (
        StockHistoricalDataClient,
        lambda c, s: c.get_stock_latest_quote_for_symbol(
            StockLatestQuoteForSymbolRequest(symbol=s)
        ),
        "/v2/stocks/{}/quotes/latest",
    ),
    (
        StockHistoricalDataClient,
        lambda c, s: c.get_stock_latest_trade_for_symbol(
            StockLatestTradeForSymbolRequest(symbol=s)
        ),
        "/v2/stocks/{}/trades/latest",
    ),
    (
        StockHistoricalDataClient,
        lambda c, s: c.get_stock_snapshot_for_symbol(
            StockSnapshotForSymbolRequest(symbol=s)
        ),
        "/v2/stocks/{}/snapshot",
    ),
    (
        StockHistoricalDataClient,
        lambda c, s: c.get_stock_auctions_for_symbol(
            StockAuctionsForSymbolRequest(symbol=s)
        ),
        "/v2/stocks/{}/auctions",
    ),
]


@pytest.mark.parametrize(
    ("symbol", "segment"),
    [
        ("BTC/USD", "BTC%2FUSD"),
        ("BTC%2FUSD", "BTC%2FUSD"),
        ("SPY?x=1#y", "SPY%3Fx%3D1%23y"),
        ("BRK.B", "BRK.B"),
    ],
)
@pytest.mark.parametrize(("client_class", "call", "path"), OTHER_SYMBOL_CALLS)
def test_other_symbol_paths_are_single_segments(
    client_class, call, path, symbol, segment
):
    client = client_class("key", "secret", raw_data=True)

    with requests_mock.Mocker() as mocker:
        mocker.register_uri(requests_mock.ANY, requests_mock.ANY, json={})
        call(client, symbol)

    url = mocker.last_request.url.split("?")[0]
    assert url.endswith(path.format(segment))


@pytest.mark.parametrize(
    "symbol",
    [
        "",
        ".",
        "..",
        "%2e",
        "%2E%2E",
        ".%2e",
        "%2e.",
        "..%2F",
        "%2e%2e%2f",
        "BTC%2F..",
        "/BTC",
        "%252e%252e",
        "..%252F",
        "..%5C",
        "..\\x",
        "%2e%2e%00",
        "BTC\x00",
        "%25252525252e",
    ],
)
@pytest.mark.parametrize(
    ("client_class", "call", "path"),
    [(TradingClient, *case) for case in TRADING_CALLS] + OTHER_SYMBOL_CALLS,
)
def test_symbol_that_would_change_the_route_is_rejected(
    client_class, call, path, symbol
):
    client = client_class("key", "secret", raw_data=True)

    with requests_mock.Mocker() as mocker:
        mocker.register_uri(requests_mock.ANY, requests_mock.ANY, json={})
        with pytest.raises(ValueError, match="invalid path segment"):
            call(client, symbol)

    assert mocker.call_count == 0


@pytest.mark.parametrize(
    ("client_class", "call", "path"),
    [
        (
            TradingClient,
            lambda c, v: c.get_v3_calendar(v),
            "/v3/calendar/{}",
        ),
        (BrokerClient, lambda c, v: c.get_v2_calendar(v), "/v2/calendar/{}"),
        (
            OptionHistoricalDataClient,
            lambda c, v: c.get_option_condition_codes(v),
            "/v1beta1/options/meta/conditions/{}",
        ),
        (
            StockHistoricalDataClient,
            lambda c, v: c.get_stock_condition_codes(v, "A"),
            "/v2/stocks/meta/conditions/{}",
        ),
    ],
)
def test_market_and_ticktype_are_single_segments(client_class, call, path):
    client = client_class("key", "secret", raw_data=True)

    with requests_mock.Mocker() as mocker:
        mocker.register_uri(requests_mock.ANY, requests_mock.ANY, json={})
        call(client, "a/b?c")

    url = mocker.last_request.url.split("?")[0]
    assert url.endswith(path.format("a%2Fb%3Fc"))
