.. _market-data:

===========
Market Data
===========

The market data API allows you to access both live and historical data for equities, cryptocurrencies, and options.
Over 5 years of historical data is available for thousands of equity and cryptocurrency symbols.
Various data types are available such as bars/candles (OHLCV), trade data (price and sales), and quote data. For
crypto, there is also orderbook data. For more information on the data types available,
please look at the `API reference <https://docs.alpaca.markets/us/docs/about-market-data-api>`_.


Subscription Plans
------------------

Most market data features are free to use. However, if you are a professional or institution, you may
wish to expand with the unlimited plan. Learn more about the subscriptions plans at
`alpaca.markets/data <https://alpaca.markets/data>`_.


API Keys
--------

You can sign up for API keys `here <https://app.alpaca.markets/signup>`_. API keys allow you to access
stock data. Keep in mind, crypto data does not require authentication to use. i.e. you can initialize ``CryptoHistoricalDataClient`` without
providing API keys. However, if you do provide API keys, your rate limit will be higher.


Historical Data
---------------

There are 3 historical data clients: ``StockHistoricalDataClient``, ``CryptoHistoricalDataClient``, and ``OptionHistoricalDataClient``.
The crypto data client does not require API keys to use.


Clients
^^^^^^^

Historical Data can be queried by using one of the two historical data clients: ``StockHistoricalDataClient``,
``CryptoHistoricalDataClient``, and ``OptionHistoricalDataClient``. Historical data is available for Bar, Trade and Quote datatypes.
For crypto, latest orderbook data is also available.

.. code-block:: python

    from alpaca.data import CryptoHistoricalDataClient, StockHistoricalDataClient, OptionHistoricalDataClient

    # no keys required.
    crypto_client = CryptoHistoricalDataClient()

    # keys required
    stock_client = StockHistoricalDataClient("api-key",  "secret-key")
    option_client = OptionHistoricalDataClient("api-key",  "secret-key")


Retrieving Latest Quote Data
^^^^^^^^^^^^^^^^^^^^^^^^^^^^

The examples below use ``StockLatestQuoteRequest`` for stocks and ``CryptoLatestQuoteRequest``
for crypto. By default, both methods return a dictionary of ``Quote`` objects keyed by symbol,
even when you request a single symbol. Use the symbol to look up the quote and access fields
such as ``ask_price`` and ``bid_price``.

**Multi Symbol**

Here is an example of submitting a data request for multiple symbols. The `symbol_or_symbols` parameter
can accommodate both a single symbol or a list of symbols. Notice how the data for a single
symbol is accessed after the query. We use the symbol we desire as a key to access the data.

.. code-block:: python

    from alpaca.data.historical import StockHistoricalDataClient
    from alpaca.data.requests import StockLatestQuoteRequest

    # keys required for stock historical data client
    client = StockHistoricalDataClient('api-key', 'secret-key')

    # multi symbol request - single symbol is similar
    multisymbol_request_params = StockLatestQuoteRequest(symbol_or_symbols=["SPY", "GLD", "TLT"])

    latest_multisymbol_quotes = client.get_stock_latest_quote(multisymbol_request_params)

    gld_latest_ask_price = latest_multisymbol_quotes["GLD"].ask_price

**Single Symbol**

This is a similar example but for a single symbol. The key thing to notice is how we still
need to use the symbol as a key to access the data we desire. This might seem odd since we only
queried a single symbol. However, this must be done since the data models are agnostic to the number
of symbols.

.. code-block:: python

    from alpaca.data.historical import CryptoHistoricalDataClient
    from alpaca.data.requests import CryptoLatestQuoteRequest

    # no keys required
    client = CryptoHistoricalDataClient()

    # single symbol request
    request_params = CryptoLatestQuoteRequest(symbol_or_symbols="ETH/USD")

    latest_quote = client.get_crypto_latest_quote(request_params)

    # must use symbol to access even though it is single symbol
    latest_quote["ETH/USD"].ask_price


Retrieving Historical Bar Data
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

You can request bar (candlestick) data via the HistoricalDataClients. In this example, we query
daily bar data for "BTC/USD" and "ETH/USD" since July 1st 2022 using ``CryptoHistoricalDataClient``.
You can convert the response to a multi-index pandas dataframe using the ``.df`` property.

.. code-block:: python

    from alpaca.data.historical import CryptoHistoricalDataClient
    from alpaca.data.requests import CryptoBarsRequest
    from alpaca.data.timeframe import TimeFrame
    from datetime import datetime

    # no keys required for crypto data
    client = CryptoHistoricalDataClient()

    request_params = CryptoBarsRequest(
                            symbol_or_symbols=["BTC/USD", "ETH/USD"],
                            timeframe=TimeFrame.Day,
                            start=datetime(2022, 7, 1),
                            end=datetime(2022, 9, 1)
                     )

    bars = client.get_crypto_bars(request_params)

    # convert to dataframe
    bars.df

    # access bars as list - important to note that you must access by symbol key
    # even for a single symbol request - models are agnostic to number of symbols
    bars["BTC/USD"]

Paging Through Large Historical Queries
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

**Breaking change in 0.50.0.** List methods return one page by default
(``PaginationType.NONE``). Callers that need every page pass
``handle_pagination=PaginationType.FULL``. The same default applies to broker list
methods such as ``get_runs`` and ``get_account_activities``.

``PaginationType.FULL`` fetches every page and returns one merged ``BarSet``,
``QuoteSet`` or ``TradeSet``. For large queries (for example a day of trades or
quotes for a liquid symbol) pass ``handle_pagination=PaginationType.ITERATOR``
to get a lazy iterator instead. It requests one API page at a time and yields it
as its own set, so only one page is held in memory and you can start processing
(or writing to disk) right away. A ``limit`` on the request still caps the total
number of items across pages.

.. code-block:: python

    from alpaca.common.enums import PaginationType
    from alpaca.data.historical import StockHistoricalDataClient
    from alpaca.data.requests import StockTradesRequest
    from datetime import datetime

    client = StockHistoricalDataClient("api-key", "secret-key")

    request_params = StockTradesRequest(
                            symbol_or_symbols="NVDA",
                            start=datetime(2024, 6, 3),
                            end=datetime(2024, 6, 4)
                     )

    pages = client.get_stock_trades(request_params, handle_pagination=PaginationType.ITERATOR)

    for i, page in enumerate(pages):
        page.df.to_parquet(f"nvda-trades-{i:05d}.parquet")

Each page carries the ``next_page_token`` that continues after it. ``PaginationType.NONE`` returns
just one page; to resume, for example after a crash in a long download, pass a saved token back
through the request's ``page_token``:

.. code-block:: python

    request_params.page_token = saved_token  # None starts from the first page
    page = client.get_stock_trades(request_params, handle_pagination=PaginationType.NONE)

    process(page)
    saved_token = page.next_page_token  # None once there are no more pages

With ``raw_data=True`` the iterator yields each page's JSON body as returned by the API.

Real Time Data
--------------

Clients
^^^^^^^

The data stream clients lets you subscribe to real-time data via WebSockets. There are clients
for crypto data, stock data and option data. These clients are different from the historical ones. They do not
have methods which return data immediately. Instead, the methods in these clients allow you to assign
methods to receive real-time data.

All stream clients default ``data_timeout`` to ``None`` (disabled), so a quiet subscription
(for example statuses or infrequently updated bars) does not trigger unnecessary reconnects.
Pass a positive number of seconds (for example ``data_timeout=60``) to opt in to staleness
detection for subscriptions that are expected to receive frequent market data; the client
then reconnects if the socket stays open but stops delivering data.


.. code-block:: python

    from alpaca.data.live import CryptoDataStream, OptionDataStream, StockDataStream

    # keys are required for live data; data_timeout defaults to None (disabled)
    crypto_stream = CryptoDataStream("api-key", "secret-key")

    # keys required
    stock_stream = StockDataStream("api-key", "secret-key")
    option_stream = OptionDataStream("api-key", "secret-key")


Subscribing to Real-Time Quote Data
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

This example shows how to receive live quote data for stocks. To receive real time data, you will need to provide
the client an asynchronous function to handle the data. The client will assign this provided method
to receive the real-time data as it is available.

Finally, you will need to call the ``run`` method to start receiving data.

.. code-block:: python

    from alpaca.data.live import StockDataStream


    wss_client = StockDataStream('api-key', 'secret-key')

    # async handler
    async def quote_data_handler(data):
        # quote data will arrive here
        print(data)

    wss_client.subscribe_quotes(quote_data_handler, "SPY")

    wss_client.run()


.. _websocket-params:

WebSocket parameters
^^^^^^^^^^^^^^^^^^^^

``websocket_params`` is forwarded to ``websockets.connect()`` (requires ``websockets >= 15.0``).
Environment proxies are honored by default (pass ``proxy=None`` to disable), and legacy
``extra_headers`` is translated to ``additional_headers`` automatically. Header names are matched
case-insensitively and each header is sent once: a header in ``additional_headers`` replaces the
same header in ``extra_headers``, and the SDK's own ``User-Agent`` (plus ``Content-Type`` for
market data streams) always takes precedence. When migrating from legacy ``websockets`` (< 14),
remove ``read_limit``, replace ``create_protocol`` with ``create_connection``, and note that
``write_limit`` now defaults to 32 KiB instead of 64 KiB.
