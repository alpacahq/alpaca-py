"""
Contains tests for Trading API's asset routes.
"""

import warnings
from typing import List
from alpaca.common.enums import BaseURL
from alpaca.data.enums import Exchange
from alpaca.trading.enums import AssetClass, AssetExchange, AssetStatus
from alpaca.trading.requests import GetAssetsRequest
from alpaca.trading.client import TradingClient
from alpaca.trading.models import Asset, Assets


def test_get_all_assets(reqmock, trading_client: TradingClient):
    reqmock.get(
        f"{BaseURL.TRADING_PAPER.value}/v2/assets?status=active",
        text="""
        [
            {
              "id": "904837e3-3b76-47ec-b432-046db621571b",
              "class": "us_equity",
              "exchange": "NASDAQ",
              "symbol": "AAPL",
              "name": "Apple Inc. Common Stock",
              "status": "active",
              "tradable": true,
              "marginable": true,
              "shortable": true,
              "easy_to_borrow": true,
              "fractionable": true,
              "last_close_pct_change": "string",
              "last_price": "string",
              "attributes": [
                "attribute1",
                "attribute2"
              ]
            }
      ]
      """,
    )

    assets = trading_client.get_all_assets(GetAssetsRequest(status=AssetStatus.ACTIVE))

    assert reqmock.called_once
    assert isinstance(assets, List)
    assert len(assets) == 1
    assert isinstance(assets[0], Asset)
    asset = assets[0]
    assert asset.status == AssetStatus.ACTIVE
    assert asset.attributes == ["attribute1", "attribute2"]


def test_get_all_assets_params(reqmock, trading_client: TradingClient):
    reqmock.get(
        f"{BaseURL.TRADING_PAPER.value}/v2/assets?status=active&asset_class=us_equity&exchange=NASDAQ&attributes=attribute1%2Cattribute2",
        text="""
        [
            {
              "id": "904837e3-3b76-47ec-b432-046db621571b",
              "class": "us_equity",
              "exchange": "NASDAQ",
              "symbol": "AAPL",
              "name": "Apple Inc. Common Stock",
              "status": "active",
              "tradable": true,
              "marginable": true,
              "shortable": true,
              "easy_to_borrow": true,
              "fractionable": true,
              "last_close_pct_change": "string",
              "last_price": "string",
              "attributes": [
                "attribute1",
                "attribute2"
              ]
            }
      ]
      """,
    )

    assets = trading_client.get_all_assets(
        GetAssetsRequest(
            status=AssetStatus.ACTIVE,
            asset_class=AssetClass.US_EQUITY,
            exchange=AssetExchange.NASDAQ,
            attributes=",".join(["attribute1", "attribute2"]),
        )
    )

    assert reqmock.called_once
    assert isinstance(assets, List)
    assert len(assets) == 1
    assert isinstance(assets[0], Asset)
    asset = assets[0]
    assert asset.status == AssetStatus.ACTIVE
    assert asset.asset_class == AssetClass.US_EQUITY
    assert asset.exchange == AssetExchange.NASDAQ
    assert asset.attributes == ["attribute1", "attribute2"]


def test_get_asset(reqmock, trading_client: TradingClient):
    symbol = "AAPL"

    reqmock.get(
        f"{BaseURL.TRADING_PAPER.value}/v2/assets/{symbol}",
        text="""
            {
              "id": "904837e3-3b76-47ec-b432-046db621571b",
              "class": "us_equity",
              "exchange": "NASDAQ",
              "symbol": "AAPL",
              "name": "Apple Inc. Common Stock",
              "status": "active",
              "tradable": true,
              "marginable": true,
              "shortable": true,
              "easy_to_borrow": true,
              "fractionable": true,
              "last_close_pct_change": "string",
              "last_price": "string",
              "attributes": [
                "attribute1",
                "attribute2"
              ]
            }
            """,
    )

    asset = trading_client.get_asset(symbol)

    assert reqmock.called_once
    assert isinstance(asset, Asset)
    assert asset.symbol == symbol
    assert asset.status == AssetStatus.ACTIVE
    assert asset.attributes == ["attribute1", "attribute2"]


def test_get_asset_txse_exchange(reqmock, trading_client: TradingClient):
    symbol = "AAPL"

    reqmock.get(
        f"{BaseURL.TRADING_PAPER.value}/v2/assets/{symbol}",
        text="""
            {
              "id": "904837e3-3b76-47ec-b432-046db621571b",
              "class": "us_equity",
              "exchange": "TXSE",
              "symbol": "AAPL",
              "name": "Apple Inc. Common Stock",
              "status": "active",
              "tradable": true,
              "marginable": true,
              "shortable": true,
              "easy_to_borrow": true,
              "fractionable": true
            }
            """,
    )

    asset = trading_client.get_asset(symbol)

    assert reqmock.called_once
    assert asset.exchange == AssetExchange.TXSE


def test_get_asset_returns_the_generated_assets_on_request(
    reqmock, trading_client: TradingClient
):
    reqmock.get(
        f"{BaseURL.TRADING_PAPER.value}/v2/assets/AAPL",
        text="""
        {
          "id": "904837e3-3b76-47ec-b432-046db621571b",
          "class": "us_equity",
          "exchange": "NASDAQ",
          "symbol": "AAPL",
          "name": "Apple Inc. Common Stock",
          "status": "active",
          "tradable": true,
          "marginable": true,
          "shortable": true,
          "easy_to_borrow": true,
          "fractionable": true,
          "margin_requirement_long": "30",
          "margin_requirement_short": "100",
          "attributes": ["has_options"]
        }
        """,
    )

    assert type(trading_client.get_asset("AAPL")) is Asset
    generated = trading_client.get_asset("AAPL", generated=True)
    assert type(generated) is Assets
    assert generated.symbol == "AAPL"


def test_get_all_assets_returns_the_generated_assets_on_request(
    reqmock, trading_client: TradingClient
):
    reqmock.get(
        f"{BaseURL.TRADING_PAPER.value}/v2/assets",
        text="""
        [{
          "id": "904837e3-3b76-47ec-b432-046db621571b",
          "class": "us_equity",
          "exchange": "NASDAQ",
          "symbol": "AAPL",
          "name": "Apple Inc. Common Stock",
          "status": "active",
          "tradable": true,
          "marginable": true,
          "shortable": true,
          "easy_to_borrow": true,
          "fractionable": true,
          "margin_requirement_long": "30",
          "margin_requirement_short": "100",
          "attributes": ["has_options"]
        }]
        """,
    )

    assert [type(a) for a in trading_client.get_all_assets()] == [Asset]
    assert [type(a) for a in trading_client.get_all_assets(generated=True)] == [Assets]


def test_get_asset_generated_keeps_crypto_borrow_and_increment_fields_raw(
    reqmock, trading_client: TradingClient
):
    # Shape of a recorded crypto asset: easy_to_borrow false, no borrow_status,
    # and decimal-string increments.
    reqmock.get(
        f"{BaseURL.TRADING_PAPER.value}/v2/assets/DOT%2FUSDC",
        text="""
        {
          "id": "ec294909-7421-4bcd-b991-e8de5a67ecab",
          "class": "crypto",
          "exchange": "CRYPTO",
          "symbol": "DOT/USDC",
          "name": "Polkadot / USD Coin",
          "status": "active",
          "tradable": true,
          "marginable": false,
          "shortable": false,
          "easy_to_borrow": false,
          "fractionable": true,
          "min_order_size": "1.188354129",
          "min_trade_increment": "0.000000001",
          "price_increment": "0.000000001",
          "margin_requirement_long": "100",
          "margin_requirement_short": "100",
          "attributes": ["fractional_eh_enabled"]
        }
        """,
    )

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        legacy = trading_client.get_asset("DOT/USDC")
        assert legacy.easy_to_borrow is False
    assert legacy.min_order_size == 1.188354129

    # The deprecation message tells users about each of these differences.
    generated = trading_client.get_asset("DOT/USDC", generated=True)
    assert not hasattr(generated, "easy_to_borrow")
    assert generated.borrow_status is None
    assert generated.min_order_size == "1.188354129"
    assert generated.min_trade_increment == "0.000000001"
    assert generated.price_increment == "0.000000001"
