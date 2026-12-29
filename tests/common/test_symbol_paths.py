from uuid import UUID

import pytest
import requests_mock

from alpaca.broker.client import BrokerClient
from alpaca.trading.client import TradingClient

ID = "904837e3-3b76-47ec-b432-046db621571b"

TRADING_CALLS = [
    (lambda c, s: c.get_open_position(s), "/v2/positions/{}"),
    (lambda c, s: c.close_position(s), "/v2/positions/{}"),
    (lambda c, s: c.exercise_options_position(s), "/v2/positions/{}/exercise"),
    (lambda c, s: c.get_asset(s), "/v2/assets/{}"),
    (lambda c, s: c.get_option_contract(s), "/v2/options/contracts/{}"),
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
        lambda c, s: c.exercise_options_position_for_account_by_id(s, ID),
        f"/v1/trading/accounts/{ID}/positions/{{}}/exercise",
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
