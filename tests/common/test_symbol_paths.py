from uuid import UUID

import pytest
import requests_mock

from alpaca.broker.client import BrokerClient
from alpaca.data.historical.option import OptionHistoricalDataClient
from alpaca.data.requests import OptionChainRequest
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


@pytest.mark.parametrize(
    ("symbol", "segment"),
    [("BTC/USD", "BTC%2FUSD"), ("BTC%2FUSD", "BTC%2FUSD"), ("SPY?x#y", "SPY%3Fx%23y")],
)
def test_option_chain_underlying_symbol_is_a_single_path_segment(symbol, segment):
    client = OptionHistoricalDataClient("key", "secret", raw_data=True)

    with requests_mock.Mocker() as mocker:
        mocker.register_uri(
            requests_mock.ANY, requests_mock.ANY, json={"snapshots": {}}
        )
        client.get_option_chain(OptionChainRequest(underlying_symbol=symbol))

    url = mocker.last_request.url.split("?")[0]
    assert url.endswith(f"/v1beta1/options/snapshots/{segment}")


@pytest.mark.parametrize("symbol", ["", ".", "..", "%2e", "%2E%2E", ".%2e", "%2e."])
@pytest.mark.parametrize(
    ("client_class", "call", "path"),
    [(TradingClient, *case) for case in TRADING_CALLS]
    + [(BrokerClient, *case) for case in BROKER_CALLS],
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
