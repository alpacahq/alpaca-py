from typing import Awaitable, Callable, Dict, Optional, Union

from alpaca.common.enums import BaseURL
from alpaca.data.enums import OptionsFeed
from alpaca.data.live.websocket import DataStream
from alpaca.data.models.quotes import Quote
from alpaca.data.models.trades import Trade


class OptionDataStream(DataStream):
    """
    A WebSocket client for streaming live option data.
    """

    def __init__(
        self,
        api_key: str,
        secret_key: str,
        raw_data: bool = False,
        feed: Union[OptionsFeed, str] = OptionsFeed.INDICATIVE,
        websocket_params: Optional[Dict] = None,
        url_override: Optional[str] = None,
        data_timeout: Optional[float] = None,
    ) -> None:
        """
        Instantiates a WebSocket client for accessing live option data.

        Args:
            api_key (str): Alpaca API key.
            secret_key (str): Alpaca API secret key.
            raw_data (bool): Whether to return wrapped data or raw API data. Defaults to False.
            feed (Union[OptionsFeed, str]): The source feed of the data. `opra` or `indicative`.
                Defaults to `indicative`. `opra` requires a subscription.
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
        """
        feed = OptionsFeed(feed)
        super().__init__(
            endpoint=(
                url_override
                if url_override is not None
                else BaseURL.MARKET_DATA_STREAM.value + "/v1beta1/" + feed.value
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
            handler (Callable[[Union[Quote, Dict]], Awaitable[None]]): The coroutine callback
                function to handle the incoming data.
            *symbols: List of ticker symbols to subscribe to. "*" for everything.
        """
        self._subscribe(handler, symbols, self._handlers["quotes"])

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
