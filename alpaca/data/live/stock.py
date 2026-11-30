import asyncio
from typing import Awaitable, Callable, Dict, Optional, Union

from alpaca.common.enums import BaseURL
from alpaca.data.enums import DataFeed, StockLatestFeed
from alpaca.data.live.websocket import DataStream
from alpaca.data.models.bars import Bar
from alpaca.data.models.quotes import Quote
from alpaca.data.models.trades import Trade, TradeCancel, TradeCorrection, TradingStatus

# Stream endpoint version per feed value, as documented in
# https://docs.alpaca.markets/us/docs/real-time-stock-pricing-data
# Keyed by value so DataFeed and StockLatestFeed members both resolve.
_FEED_VERSIONS = {
    "iex": "v2",
    "sip": "v2",
    "delayed_sip": "v2",
    "boats": "v1beta1",
    "overnight": "v1beta1",
}


class StockDataStream(DataStream):
    """
    A WebSocket client for streaming live stock data.
    """

    def __init__(
        self,
        api_key: str,
        secret_key: str,
        raw_data: bool = False,
        feed: Union[DataFeed, StockLatestFeed] = DataFeed.IEX,
        websocket_params: Optional[Dict] = None,
        url_override: Optional[str] = None,
        data_timeout: Optional[float] = None,
    ) -> None:
        """
        Instantiates a WebSocket client for accessing live stock data.

        Args:
            api_key (str): Alpaca API key.
            secret_key (str): Alpaca API secret key.
            raw_data (bool, optional): Whether to return wrapped data or raw API data. Defaults to False.
            feed (DataFeed, optional): Which market data feed to use; IEX, SIP, DELAYED_SIP,
                BOATS or OVERNIGHT. Defaults to IEX. Access to each feed depends on your
                subscription and is enforced by the server at authentication.
            websocket_params (Optional[Dict], optional): Any websocket connection configuration parameters
                passed to ``websockets.connect()`` (e.g. ``additional_headers``, ``ping_interval``,
                ``ping_timeout``, ``max_queue``, ``write_limit``, ``create_connection``, and ``proxy``).
                Environment proxies are honored by default; pass ``proxy=None`` to disable them. Legacy
                ``extra_headers`` is translated to ``additional_headers``. Header names are
                case-insensitive: ``additional_headers`` overrides ``extra_headers``, and the SDK's
                ``User-Agent`` and ``Content-Type`` headers always take precedence. When upgrading from
                ``websockets`` < 14, see the migration notes at
                https://alpaca.markets/sdks/python/market_data.html#websocket-params. Defaults to None.
            url_override (Optional[str]): If specified allows you to override the base url the client
                points to for proxy/testing. Defaults to None.
            data_timeout (Optional[float], optional): Maximum number of seconds to wait without
                receiving market data before treating the connection as stale and forcing a
                reconnect. Detects "connected-but-mute" sockets. Defaults to ``None`` (disabled).
                Pass a positive number of seconds to opt in for frequently-updated subscriptions.

        Raises:
            ValueError: Only IEX, SIP, DELAYED_SIP, BOATS or OVERNIGHT market data feeds are supported
        """
        if feed.value not in _FEED_VERSIONS:
            supported = ", ".join(value.upper() for value in _FEED_VERSIONS)
            raise ValueError(f"only {supported} feeds are supported")

        super().__init__(
            endpoint=(
                url_override
                if url_override is not None
                else f"{BaseURL.MARKET_DATA_STREAM.value}/{_FEED_VERSIONS[feed.value]}/{feed.value}"
            ),
            api_key=api_key,
            secret_key=secret_key,
            raw_data=raw_data,
            websocket_params=websocket_params,
            data_timeout=data_timeout,
        )

    def subscribe_trades(
        self, handler: Callable[[Union[Trade, Dict]], Awaitable[None]], *symbols: str
    ) -> None:
        """Subscribe to trades.

        Args:
            handler (Callable[[Union[Trade, Dict]], Awaitable[None]]): The coroutine callback
                function to handle the incoming data.
            *symbols: List of ticker symbols to subscribe to. "*" for everything.
        """
        self._subscribe(handler, symbols, self._handlers["trades"])

    def subscribe_quotes(
        self, handler: Callable[[Union[Quote, Dict]], Awaitable[None]], *symbols: str
    ) -> None:
        """Subscribe to quotes

        Args:
            handler (Callable[[Union[Trade, Dict]], Awaitable[None]]): The coroutine callback
                function to handle the incoming data.
            *symbols: List of ticker symbols to subscribe to. "*" for everything.
        """
        self._subscribe(handler, symbols, self._handlers["quotes"])

    def subscribe_bars(
        self, handler: Callable[[Union[Bar, Dict]], Awaitable[None]], *symbols: str
    ) -> None:
        """Subscribe to minute bars

        Args:
            handler (Callable[[Union[Trade, Dict]], Awaitable[None]]): The coroutine callback
                function to handle the incoming data.
            *symbols: List of ticker symbols to subscribe to. "*" for everything.
        """
        self._subscribe(handler, symbols, self._handlers["bars"])

    def subscribe_updated_bars(
        self, handler: Callable[[Union[Bar, Dict]], Awaitable[None]], *symbols: str
    ) -> None:
        """Subscribe to updated minute bars

        Args:
            handler (Callable[[Union[Bar, Dict]], Awaitable[None]]): The coroutine callback
                function to handle the incoming data.
            *symbols: List of ticker symbols to subscribe to. "*" for everything.
        """
        self._subscribe(handler, symbols, self._handlers["updatedBars"])

    def subscribe_daily_bars(
        self, handler: Callable[[Union[Bar, Dict]], Awaitable[None]], *symbols: str
    ) -> None:
        """Subscribe to daily bars

        Args:
            handler (Callable[[Union[Bar, Dict]], Awaitable[None]]): The coroutine callback
                function to handle the incoming data.
            *symbols: List of ticker symbols to subscribe to. "*" for everything.
        """
        self._subscribe(handler, symbols, self._handlers["dailyBars"])

    def subscribe_trading_statuses(
        self, handler: Callable[[Union[TradingStatus, Dict]], Awaitable[None]], *symbols
    ) -> None:
        """Subscribe to trading statuses (halts, resumes)

        Args:
            handler (Callable[[Union[TradingStatus, Dict]], Awaitable[None]]): The coroutine callback
                function to handle the incoming data.
            *symbols: List of ticker symbols to subscribe to. "*" for everything.
        """
        self._subscribe(handler, symbols, self._handlers["statuses"])

    def register_trade_corrections(
        self, handler: Callable[[Union[TradeCorrection, Dict]], Awaitable[None]]
    ) -> None:
        """Register a trade correction handler. You can only subscribe to trade corrections by
        subscribing to the underlying trades.

        Args:
            handler (Callable[[Union[TradeCorrection, Dict]]): The coroutine callback
                function to handle the incoming data.
        """
        self._handlers["corrections"] = {"*": handler}

    def register_trade_cancels(
        self, handler: Callable[[Union[TradeCancel, Dict]], Awaitable[None]]
    ) -> None:
        """Register a trade cancel handler. You can only subscribe to trade cancels by
        subscribing to the underlying trades.

        Args:
            handler (Callable[[Union[TradeCancel, Dict]], Awaitable[None]]): The coroutine callback
                function to handle the incoming data.
        """
        self._handlers["cancelErrors"] = {"*": handler}

    def unsubscribe_trades(self, *symbols: str) -> None:
        """Unsubscribe from trades

        Args:
            *symbols (str): List of ticker symbols to unsubscribe from. "*" for everything.
        """
        self._unsubscribe("trades", symbols)

    def unsubscribe_quotes(self, *symbols: str) -> None:
        """Unsubscribe from quotes

        Args:
            *symbols (str): List of ticker symbols to unsubscribe from. "*" for everything.
        """
        self._unsubscribe("quotes", symbols)

    def unsubscribe_bars(self, *symbols: str) -> None:
        """Unsubscribe from minute bars

        Args:
            *symbols (str): List of ticker symbols to unsubscribe from. "*" for everything.
        """
        self._unsubscribe("bars", symbols)

    def unsubscribe_updated_bars(self, *symbols: str) -> None:
        """Unsubscribe from updated bars

        Args:
            *symbols (str): List of ticker symbols to unsubscribe from. "*" for everything.
        """
        self._unsubscribe("updatedBars", symbols)

    def unsubscribe_daily_bars(self, *symbols: str) -> None:
        """Unsubscribe from daily bars

        Args:
            *symbols (str): List of ticker symbols to unsubscribe from. "*" for everything.
        """
        self._unsubscribe("dailyBars", symbols)

    def unsubscribe_trading_statuses(self, *symbols: str) -> None:
        """Unsubscribe from trading statuses

        Args:
            *symbols (str): List of ticker symbols to unsubscribe from. "*" for everything.
        """
        self._unsubscribe("statuses", symbols)
