from typing import Iterator
from uuid import UUID

import pytest
from requests_mock import Mocker

from alpaca.common.enums import BaseURL
from alpaca.common.exceptions import APIError
from alpaca.trading.client import TradingClient
from alpaca.trading.models import (
    ClosePositionResponse,
    FailedClosePositionDetails,
    Order,
    Position,
)
from alpaca.trading.requests import ClosePositionRequest


def test_get_all_positions(reqmock, trading_client: TradingClient):
    reqmock.get(
        f"{BaseURL.TRADING_PAPER.value}/v2/positions",
        text="""
        [
            {
                "asset_id": "904837e3-3b76-47ec-b432-046db621571b",
                "symbol": "AAPL",
                "exchange": "NASDAQ",
                "asset_class": "us_equity",
                "avg_entry_price": "100.0",
                "qty": "5",
                "side": "long",
                "market_value": "600.0",
                "cost_basis": "500.0",
                "unrealized_pl": "100.0",
                "unrealized_plpc": "0.20",
                "unrealized_intraday_pl": "10.0",
                "unrealized_intraday_plpc": "0.0084",
                "current_price": "120.0",
                "lastday_price": "119.0",
                "change_today": "0.0084",
                "usd": {
                    "avg_entry_price": "100.0",
                    "market_value": "600.0",
                    "cost_basis": "500.0",
                    "unrealized_pl": "100.0",
                    "unrealized_plpc": "0.20",
                    "unrealized_intraday_pl": "10.0",
                    "unrealized_intraday_plpc": "0.0084",
                    "current_price": "120.0",
                    "lastday_price": "119.0",
                    "change_today": "0.0084"
                }
            }
        ]
        """,
    )

    positions = trading_client.get_all_positions()

    assert reqmock.called_once
    assert isinstance(positions, list)
    assert isinstance(positions[0], Position)


def test_get_open_position_with_asset_id(reqmock, trading_client: TradingClient):
    asset_id = UUID("904837e3-3b76-47ec-b432-046db621571b")

    reqmock.get(
        f"{BaseURL.TRADING_PAPER.value}/v2/positions/{asset_id}",
        text=f"""
        {{
            "asset_id": "{asset_id}",
            "symbol": "AAPL",
            "exchange": "NASDAQ",
            "asset_class": "us_equity",
            "avg_entry_price": "100.0",
            "qty": "5",
            "side": "long",
            "market_value": "600.0",
            "cost_basis": "500.0",
            "unrealized_pl": "100.0",
            "unrealized_plpc": "0.20",
            "unrealized_intraday_pl": "10.0",
            "unrealized_intraday_plpc": "0.0084",
            "current_price": "120.0",
            "lastday_price": "119.0",
            "change_today": "0.0084",
            "usd": {{
                "avg_entry_price": "100.0",
                "market_value": "600.0",
                "cost_basis": "500.0",
                "unrealized_pl": "100.0",
                "unrealized_plpc": "0.20",
                "unrealized_intraday_pl": "10.0",
                "unrealized_intraday_plpc": "0.0084",
                "current_price": "120.0",
                "lastday_price": "119.0",
                "change_today": "0.0084"
            }}
        }}
        """,
    )

    position = trading_client.get_open_position(asset_id)

    assert reqmock.called_once
    assert isinstance(position, Position)
    assert position.asset_id == asset_id


def test_get_open_position_with_symbol(reqmock, trading_client: TradingClient):
    symbol = "AAPL"

    reqmock.get(
        f"{BaseURL.TRADING_PAPER.value}/v2/positions/{symbol}",
        text=f"""
        {{
            "asset_id": "904837e3-3b76-47ec-b432-046db621571b",
            "symbol": "{symbol}",
            "exchange": "NASDAQ",
            "asset_class": "us_equity",
            "avg_entry_price": "100.0",
            "qty": "5",
            "side": "long",
            "market_value": "600.0",
            "cost_basis": "500.0",
            "unrealized_pl": "100.0",
            "unrealized_plpc": "0.20",
            "unrealized_intraday_pl": "10.0",
            "unrealized_intraday_plpc": "0.0084",
            "current_price": "120.0",
            "lastday_price": "119.0",
            "change_today": "0.0084",
            "usd": {{
                "avg_entry_price": "100.0",
                "market_value": "600.0",
                "cost_basis": "500.0",
                "unrealized_pl": "100.0",
                "unrealized_plpc": "0.20",
                "unrealized_intraday_pl": "10.0",
                "unrealized_intraday_plpc": "0.0084",
                "current_price": "120.0",
                "lastday_price": "119.0",
                "change_today": "0.0084"
            }}
        }}
        """,
    )

    position = trading_client.get_open_position(symbol)

    assert reqmock.called_once
    assert isinstance(position, Position)
    assert position.symbol == symbol


def test_close_all_positions(reqmock, trading_client: TradingClient):
    reqmock.delete(
        f"{BaseURL.TRADING_PAPER.value}/v2/positions",
        text="""
    [
        {
            "symbol": "BTCUSD",
            "status": 200,
            "body": {
                "id": "e6419d12-56e4-4d67-a61b-f6e464e1f8a8",
                "client_order_id": "c6814ede-8c93-4480-9a27-7a00853d9881",
                "created_at": "2022-07-27T08:12:33.66897767Z",
                "updated_at": "2022-07-27T08:12:33.66902729Z",
                "submitted_at": "2022-07-27T08:12:33.667750101Z",
                "filled_at": null,
                "expired_at": null,
                "canceled_at": null,
                "failed_at": null,
                "replaced_at": null,
                "replaced_by": null,
                "replaces": null,
                "asset_id": "276e2673-764b-4ab6-a611-caf665ca6340",
                "symbol": "BTC/USD",
                "asset_class": "crypto",
                "notional": null,
                "qty": "0.0283",
                "filled_qty": "0",
                "filled_avg_price": null,
                "order_class": "",
                "order_type": "market",
                "type": "market",
                "side": "sell",
                "time_in_force": "gtc",
                "limit_price": null,
                "stop_price": null,
                "status": "pending_new",
                "extended_hours": false,
                "legs": null,
                "trail_percent": null,
                "trail_price": null,
                "hwm": null,
                "position_intent": "sell_to_close",
                "subtag": null,
                "source": null
            }
        },
        {
            "symbol": "SQQQ",
            "status": 403,
            "body": {
                "available": "0",
                "code": 40310000,
                "existing_qty": "1000",
                "held_for_orders": "1000",
                "message": "insufficient qty available for order (requested: 1000, available: 0)",
                "symbol": "SQQQ"
            }
        },
        {
            "symbol": "NYC",
            "status": 403,
            "body": {
                "code": 40310000,
                "message": "account is not allowed to short"
            }
        }
    ]
        """,
    )

    close_orders = trading_client.close_all_positions(True)

    assert reqmock.called_once
    assert reqmock.request_history[0].qs == {"cancel_orders": ["true"]}
    assert isinstance(close_orders, list)
    assert isinstance(close_orders[0], ClosePositionResponse)


def test_close_position_with_id(reqmock, trading_client: TradingClient):
    asset_id = UUID("904837e3-3b76-47ec-b432-046db621571b")

    reqmock.delete(
        f"{BaseURL.TRADING_PAPER.value}/v2/positions/{asset_id}",
        text=f"""
            {{
              "id": "61e69015-8549-4bfd-b9c3-01e75843f47d",
              "client_order_id": "eb9e2aaa-f71a-4f51-b5b4-52a6c565dad4",
              "created_at": "2021-03-16T18:38:01.942282Z",
              "updated_at": "2021-03-16T18:38:01.942282Z",
              "submitted_at": "2021-03-16T18:38:01.937734Z",
              "filled_at": null,
              "expired_at": null,
              "canceled_at": null,
              "failed_at": null,
              "replaced_at": null,
              "replaced_by": null,
              "replaces": null,
              "asset_id": "{asset_id}",
              "symbol": "AAPL",
              "asset_class": "us_equity",
              "notional": "500",
              "qty": null,
              "filled_qty": "0",
              "filled_avg_price": null,
              "order_class": "simple",
              "order_type": "market",
              "type": "market",
              "side": "buy",
              "time_in_force": "day",
              "limit_price": null,
              "stop_price": null,
              "status": "accepted",
              "extended_hours": false,
              "legs": null,
              "trail_percent": null,
              "trail_price": null,
              "hwm": null,
              "position_intent": "buy_to_open",
              "commission": 1.25
            }}
        """,
    )

    close_order = trading_client.close_position(asset_id)

    assert reqmock.called_once
    assert reqmock.request_history[0].qs == {}
    assert isinstance(close_order, Order)
    assert close_order.asset_id == asset_id


def test_close_position_with_symbol(reqmock, trading_client: TradingClient):
    symbol = "AAPL"

    reqmock.delete(
        f"{BaseURL.TRADING_PAPER.value}/v2/positions/{symbol}",
        text=f"""
            {{
              "id": "61e69015-8549-4bfd-b9c3-01e75843f47d",
              "client_order_id": "eb9e2aaa-f71a-4f51-b5b4-52a6c565dad4",
              "created_at": "2021-03-16T18:38:01.942282Z",
              "updated_at": "2021-03-16T18:38:01.942282Z",
              "submitted_at": "2021-03-16T18:38:01.937734Z",
              "filled_at": null,
              "expired_at": null,
              "canceled_at": null,
              "failed_at": null,
              "replaced_at": null,
              "replaced_by": null,
              "replaces": null,
              "asset_id": "904837e3-3b76-47ec-b432-046db621571b",
              "symbol": "{symbol}",
              "asset_class": "us_equity",
              "notional": "500",
              "qty": null,
              "filled_qty": "0",
              "filled_avg_price": null,
              "order_class": "simple",
              "order_type": "market",
              "type": "market",
              "side": "buy",
              "time_in_force": "day",
              "limit_price": null,
              "stop_price": null,
              "status": "accepted",
              "extended_hours": false,
              "legs": null,
              "trail_percent": null,
              "trail_price": null,
              "hwm": null,
              "position_intent": "buy_to_open",
              "commission": 1.25
            }}
        """,
    )

    close_order = trading_client.close_position(symbol)

    assert reqmock.called_once
    assert reqmock.request_history[0].qs == {}
    assert isinstance(close_order, Order)
    assert close_order.symbol == symbol


def test_close_position_with_qty(reqmock, trading_client: TradingClient):
    asset_id = UUID("904837e3-3b76-47ec-b432-046db621571b")

    reqmock.delete(
        f"{BaseURL.TRADING_PAPER.value}/v2/positions/{asset_id}",
        text="""
        {
          "id": "61e69015-8549-4bfd-b9c3-01e75843f47d",
          "client_order_id": "eb9e2aaa-f71a-4f51-b5b4-52a6c565dad4",
          "created_at": "2021-03-16T18:38:01.942282Z",
          "updated_at": "2021-03-16T18:38:01.942282Z",
          "submitted_at": "2021-03-16T18:38:01.937734Z",
          "filled_at": null,
          "expired_at": null,
          "canceled_at": null,
          "failed_at": null,
          "replaced_at": null,
          "replaced_by": null,
          "replaces": null,
          "asset_id": "904837e3-3b76-47ec-b432-046db621571b",
          "symbol": "AAPL`",
          "asset_class": "us_equity",
          "notional": "500",
          "qty": null,
          "filled_qty": "0",
          "filled_avg_price": null,
          "order_class": "simple",
          "order_type": "market",
          "type": "market",
          "side": "buy",
          "time_in_force": "day",
          "limit_price": null,
          "stop_price": null,
          "status": "accepted",
          "extended_hours": false,
          "legs": null,
          "trail_percent": null,
          "trail_price": null,
          "hwm": null,
          "position_intent": "buy_to_open",
          "commission": 1.25
        }
    """,
    )

    close_options = ClosePositionRequest(qty="100")
    close_order = trading_client.close_position(asset_id, close_options)

    assert reqmock.called_once
    assert reqmock.request_history[0].qs == {"qty": ["100"]}
    assert isinstance(close_order, Order)


def test_close_position_with_percentage(reqmock, trading_client: TradingClient):
    asset_id = UUID("904837e3-3b76-47ec-b432-046db621571b")

    reqmock.delete(
        f"{BaseURL.TRADING_PAPER.value}/v2/positions/{asset_id}",
        text="""
        {
          "id": "61e69015-8549-4bfd-b9c3-01e75843f47d",
          "client_order_id": "eb9e2aaa-f71a-4f51-b5b4-52a6c565dad4",
          "created_at": "2021-03-16T18:38:01.942282Z",
          "updated_at": "2021-03-16T18:38:01.942282Z",
          "submitted_at": "2021-03-16T18:38:01.937734Z",
          "filled_at": null,
          "expired_at": null,
          "canceled_at": null,
          "failed_at": null,
          "replaced_at": null,
          "replaced_by": null,
          "replaces": null,
          "asset_id": "904837e3-3b76-47ec-b432-046db621571b",
          "symbol": "AAPL`",
          "asset_class": "us_equity",
          "notional": "500",
          "qty": null,
          "filled_qty": "0",
          "filled_avg_price": null,
          "order_class": "simple",
          "order_type": "market",
          "type": "market",
          "side": "buy",
          "time_in_force": "day",
          "limit_price": null,
          "stop_price": null,
          "status": "accepted",
          "extended_hours": false,
          "legs": null,
          "trail_percent": null,
          "trail_price": null,
          "hwm": null,
          "position_intent": "buy_to_open",
          "commission": 1.25
        }
    """,
    )

    close_options = ClosePositionRequest(percentage="0.5")
    close_order = trading_client.close_position(asset_id, close_options)

    assert reqmock.called_once
    assert reqmock.request_history[0].qs == {"percentage": ["0.5"]}
    assert isinstance(close_order, Order)


def test_exercise_options_position_with_symbol(
    reqmock: Mocker, trading_client: TradingClient
) -> None:
    symbol = "SPY240304P00480000"

    reqmock.post(
        f"{BaseURL.TRADING_PAPER.value}/v2/positions/{symbol}/exercise",
        text="",
    )

    res = trading_client.exercise_options_position(symbol_or_contract_id=symbol)

    assert reqmock.called_once
    assert reqmock.request_history[0].qs == {}
    assert res is None


def test_exercise_options_position_with_id(
    reqmock: Mocker, trading_client: TradingClient
) -> None:
    contract_id = UUID("fb37307e-0f6a-4b02-8dd2-10fc16b1d9e9")

    reqmock.post(
        f"{BaseURL.TRADING_PAPER.value}/v2/positions/{contract_id}/exercise",
        text="",
    )

    res = trading_client.exercise_options_position(symbol_or_contract_id=contract_id)

    assert reqmock.called_once
    assert reqmock.request_history[0].qs == {}
    assert res is None


def test_close_position_nonexistent_position_returns_failed_details(
    reqmock: Mocker, trading_client: TradingClient
) -> None:
    reqmock.delete(
        f"{BaseURL.TRADING_PAPER.value}/v2/positions/DOESNOTEXIST",
        status_code=404,
        text='{"code": 40410000, "message": "position does not exist"}',
    )

    result = trading_client.close_position("DOESNOTEXIST")

    assert reqmock.called_once
    assert isinstance(result, FailedClosePositionDetails)
    assert result.code == 40410000
    assert result.message == "position does not exist"
    assert result.symbol == "DOESNOTEXIST"


def test_close_position_nonexistent_position_with_asset_id_returns_failed_details(
    reqmock: Mocker, trading_client: TradingClient
) -> None:
    asset_id = UUID("904837e3-3b76-47ec-b432-046db621571b")

    reqmock.delete(
        f"{BaseURL.TRADING_PAPER.value}/v2/positions/{asset_id}",
        status_code=404,
        text='{"code": 40410000, "message": "position does not exist"}',
    )

    result = trading_client.close_position(asset_id)

    assert reqmock.called_once
    assert isinstance(result, FailedClosePositionDetails)
    assert result.code == 40410000
    assert result.symbol == str(asset_id)


def test_close_position_non_404_error_still_raises(
    reqmock: Mocker, trading_client: TradingClient
) -> None:
    reqmock.delete(
        f"{BaseURL.TRADING_PAPER.value}/v2/positions/AAPL",
        status_code=500,
        text='{"code": 50010000, "message": "internal server error"}',
    )

    with pytest.raises(APIError):
        trading_client.close_position("AAPL")


def test_close_position_404_with_unexpected_body_still_raises(
    reqmock: Mocker, trading_client: TradingClient
) -> None:
    reqmock.delete(
        f"{BaseURL.TRADING_PAPER.value}/v2/positions/AAPL",
        status_code=404,
        text="not json",
    )

    with pytest.raises(APIError):
        trading_client.close_position("AAPL")


def test_close_position_raw_data_client_still_raises_on_404(
    reqmock: Mocker,
) -> None:
    raw_trading_client = TradingClient("key-id", "secret-key", raw_data=True)
    reqmock.delete(
        f"{BaseURL.TRADING_PAPER.value}/v2/positions/AAPL",
        status_code=404,
        text='{"code": 40410000, "message": "position does not exist"}',
    )

    with pytest.raises(APIError):
        raw_trading_client.close_position("AAPL")
