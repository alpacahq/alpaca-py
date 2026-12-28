"""Without handle_pagination, the paginated Market Data methods fetch every page.

alpaca-py 0.45.0 shipped these methods returning all pages by default, with
``limit`` as a total across pages and, with ``raw_data=True``, one symbol-keyed
dict. Returning only the first page instead would silently truncate results, so
these tests pin the released default. Pass ``PaginationType.NONE`` for one page.
"""

from datetime import date, datetime

import pytest

from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.historical.corporate_actions import CorporateActionsClient
from alpaca.data.historical.crypto import CryptoHistoricalDataClient
from alpaca.data.historical.news import NewsClient
from alpaca.data.historical.option import OptionHistoricalDataClient
from alpaca.data.requests import (
    CorporateActionsRequest,
    CryptoBarsRequest,
    CryptoQuoteRequest,
    CryptoTradesRequest,
    NewsRequest,
    OptionBarsRequest,
    OptionTradesRequest,
    StockBarsRequest,
    StockQuotesRequest,
    StockTradesRequest,
)
from alpaca.data.timeframe import TimeFrame
from tests.data.test_marketdata_pagination import (
    BAR,
    QUOTE,
    TRADE,
    _items,
    _serve_pages,
)

START = datetime(2024, 1, 2)
OPTION = "AAPL240119C00100000"

TIME_SERIES = [
    pytest.param(
        StockHistoricalDataClient,
        "get_stock_bars",
        lambda **kw: StockBarsRequest(
            symbol_or_symbols="AAPL", timeframe=TimeFrame.Day, start=START, **kw
        ),
        "https://data.alpaca.markets/v2/stocks/bars",
        "bars",
        BAR,
        id="get_stock_bars",
    ),
    pytest.param(
        StockHistoricalDataClient,
        "get_stock_quotes",
        lambda **kw: StockQuotesRequest(symbol_or_symbols="AAPL", start=START, **kw),
        "https://data.alpaca.markets/v2/stocks/quotes",
        "quotes",
        QUOTE,
        id="get_stock_quotes",
    ),
    pytest.param(
        StockHistoricalDataClient,
        "get_stock_trades",
        lambda **kw: StockTradesRequest(symbol_or_symbols="AAPL", start=START, **kw),
        "https://data.alpaca.markets/v2/stocks/trades",
        "trades",
        TRADE,
        id="get_stock_trades",
    ),
    pytest.param(
        CryptoHistoricalDataClient,
        "get_crypto_bars",
        lambda **kw: CryptoBarsRequest(
            symbol_or_symbols="BTC/USD", timeframe=TimeFrame.Day, start=START, **kw
        ),
        "https://data.alpaca.markets/v1beta3/crypto/us/bars",
        "bars",
        BAR,
        id="get_crypto_bars",
    ),
    pytest.param(
        CryptoHistoricalDataClient,
        "get_crypto_quotes",
        lambda **kw: CryptoQuoteRequest(symbol_or_symbols="BTC/USD", start=START, **kw),
        "https://data.alpaca.markets/v1beta3/crypto/us/quotes",
        "quotes",
        QUOTE,
        id="get_crypto_quotes",
    ),
    pytest.param(
        CryptoHistoricalDataClient,
        "get_crypto_trades",
        lambda **kw: CryptoTradesRequest(
            symbol_or_symbols="BTC/USD", start=START, **kw
        ),
        "https://data.alpaca.markets/v1beta3/crypto/us/trades",
        "trades",
        TRADE,
        id="get_crypto_trades",
    ),
    pytest.param(
        OptionHistoricalDataClient,
        "get_option_bars",
        lambda **kw: OptionBarsRequest(
            symbol_or_symbols=OPTION, timeframe=TimeFrame.Day, start=START, **kw
        ),
        "https://data.alpaca.markets/v1beta1/options/bars",
        "bars",
        BAR,
        id="get_option_bars",
    ),
    pytest.param(
        OptionHistoricalDataClient,
        "get_option_trades",
        lambda **kw: OptionTradesRequest(symbol_or_symbols=OPTION, start=START, **kw),
        "https://data.alpaca.markets/v1beta1/options/trades",
        "trades",
        TRADE,
        id="get_option_trades",
    ),
]


def _two_pages(reqmock, request_factory, url, key, template):
    symbol = request_factory().symbol_or_symbols
    seen = _serve_pages(
        reqmock,
        url,
        key,
        [{symbol: _items(template, 2, 2)}, {symbol: _items(template, 1, 3)}],
    )
    return symbol, seen


@pytest.mark.parametrize(
    "client_type, method, request_factory, url, key, template", TIME_SERIES
)
def test_time_series_default_fetches_every_page(
    reqmock, client_type, method, request_factory, url, key, template
):
    symbol, seen = _two_pages(reqmock, request_factory, url, key, template)
    client = client_type("key-id", "secret-key")

    result = getattr(client, method)(request_factory())

    assert reqmock.call_count == 2
    assert seen[1]["page_token"] == ["p1"]
    assert len(result[symbol]) == 3


@pytest.mark.parametrize(
    "client_type, method, request_factory, url, key, template", TIME_SERIES
)
def test_time_series_default_raw_data_is_one_symbol_keyed_dict(
    reqmock, client_type, method, request_factory, url, key, template
):
    symbol, _ = _two_pages(reqmock, request_factory, url, key, template)
    client = client_type("key-id", "secret-key", raw_data=True)

    result = getattr(client, method)(request_factory())

    assert reqmock.call_count == 2
    assert set(result) == {symbol}
    assert len(result[symbol]) == 3


@pytest.mark.parametrize(
    "client_type, method, request_factory, url, key, template", TIME_SERIES
)
def test_time_series_default_limit_is_a_total_across_pages(
    reqmock, client_type, method, request_factory, url, key, template
):
    symbol = request_factory().symbol_or_symbols
    seen = _serve_pages(
        reqmock,
        url,
        key,
        [{symbol: _items(template, 1, 2)}, {symbol: _items(template, 1, 3)}],
    )
    client = client_type("key-id", "secret-key")

    result = getattr(client, method)(request_factory(limit=2))

    assert reqmock.call_count == 2
    assert [qs["limit"] for qs in seen] == [["2"], ["1"]]
    assert len(result[symbol]) == 2


def _article(article_id: int) -> dict:
    return {
        "id": article_id,
        "headline": "headline",
        "source": "source",
        "url": "https://example.com",
        "summary": "summary",
        "created_at": "2024-08-18T20:15:44Z",
        "updated_at": "2024-08-18T20:15:44Z",
        "symbols": ["AAPL"],
        "author": "John",
        "content": "",
        "images": [],
    }


@pytest.mark.parametrize("raw_data", [False, True])
def test_news_default_fetches_every_page(reqmock, raw_data):
    _serve_pages(
        reqmock,
        "https://data.alpaca.markets/v1beta1/news",
        "news",
        [[_article(1), _article(2)], [_article(3)]],
    )
    client = NewsClient("key-id", "secret-key", raw_data=raw_data)

    result = client.get_news(NewsRequest(symbols="AAPL", start=START))

    assert reqmock.call_count == 2
    articles = result["news"]
    assert len(articles) == 3
    if raw_data:
        assert set(result) == {"news"}


def _cash_dividend(dividend_id: str, symbol: str) -> dict:
    return {
        "id": dividend_id,
        "cusip": "037833100",
        "symbol": symbol,
        "rate": 0.24,
        "special": False,
        "foreign": False,
        "process_date": "2024-02-16",
        "ex_date": "2024-02-09",
    }


@pytest.mark.parametrize("raw_data", [False, True])
def test_corporate_actions_default_fetches_every_page(reqmock, raw_data):
    _serve_pages(
        reqmock,
        "https://data.alpaca.markets/v1/corporate-actions",
        "corporate_actions",
        [
            {
                "cash_dividends": [
                    _cash_dividend("a7932b15-f816-4f83-921e-998b524487c0", "AAPL")
                ]
            },
            {
                "cash_dividends": [
                    _cash_dividend("a7932b15-f816-4f83-921e-998b524487c1", "MSFT")
                ]
            },
        ],
    )
    client = CorporateActionsClient("key-id", "secret-key", raw_data=raw_data)

    result = client.get_corporate_actions(
        CorporateActionsRequest(symbols=["AAPL", "MSFT"], start=date(2024, 1, 1))
    )

    assert reqmock.call_count == 2
    assert len(result["cash_dividends"]) == 2
    if raw_data:
        assert set(result) == {"cash_dividends"}
