from typing import Dict, Iterator, Literal, Optional, Union, overload

from alpaca.common.enums import BaseURL, PaginationType
from alpaca.common.rest import RESTClient
from alpaca.common.types import Credentials, RawData, RequestTimeout
from alpaca.data import Bar, Snapshot
from alpaca.data.enums import CryptoFeed, CryptoHistoricalLoc, CryptoLatestLoc
from alpaca.data.historical.utils import (
    parse_obj_as_symbol_dict,
)
from alpaca.data.models import BarSet, Orderbook, Quote, QuoteSet, Trade, TradeSet
from alpaca.data.requests import (
    CryptoBarsRequest,
    CryptoLatestBarRequest,
    CryptoLatestOrderbookRequest,
    CryptoLatestQuoteRequest,
    CryptoLatestTradeRequest,
    CryptoQuoteRequest,
    CryptoSnapshotRequest,
    CryptoTradesRequest,
)


class CryptoHistoricalDataClient(RESTClient):
    """
    A REST client for retrieving crypto market data.

    This client does not need any authentication to use.
    You can instantiate it with or without API keys.

    However, authenticating increases your data rate limit.

    Crypto market data API references:

    - Historical bars: https://docs.alpaca.markets/us/reference/cryptobars-1
    - Historical quotes: https://docs.alpaca.markets/us/reference/cryptoquotes-1
    - Historical trades: https://docs.alpaca.markets/us/reference/cryptotrades-1
    - Latest bars: https://docs.alpaca.markets/us/reference/cryptolatestbars-1
    - Latest quotes: https://docs.alpaca.markets/us/reference/cryptolatestquotes-1
    - Latest trades: https://docs.alpaca.markets/us/reference/cryptolatesttrades-1
    - Latest order book: https://docs.alpaca.markets/us/reference/cryptolatestorderbooks-1
    - Snapshots: https://docs.alpaca.markets/us/reference/cryptosnapshots-1
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        oauth_token: Optional[str] = None,
        raw_data: bool = False,
        url_override: Optional[str] = None,
        use_basic_auth: bool = False,
        sandbox: bool = False,
        timeout: Optional[RequestTimeout] = None,
    ) -> None:
        """
        Instantiates a Historical Data Client for Crypto Data.

        Args:
            api_key (Optional[str], optional): Alpaca API key. Defaults to None.
            secret_key (Optional[str], optional): Alpaca API secret key. Defaults to None.
            oauth_token (Optional[str]): The oauth token if authenticating via OAuth. Defaults to None.
            raw_data (bool, optional): If True, return data without wrapping it in SDK models. Defaults to False.
            url_override (Optional[str], optional): If specified allows you to override the base url the client points
              to for proxy/testing.
            use_basic_auth (bool, optional): If true, API requests will use basic authorization headers. Set to true if using
              broker api sandbox credentials
            sandbox (bool): True if using sandbox mode. Defaults to False.
            timeout (Optional[RequestTimeout]): Connect and read timeout in seconds for each HTTP
              request, or a ``(connect, read)`` pair where either side may be ``None``. A request
              that times out raises ``requests.exceptions.Timeout`` and is not retried. Defaults to
              None (no timeout).

        Raises:
            ValueError: If ``timeout`` is not a positive number of seconds or a valid pair.
        """

        base_url = (
            url_override
            if url_override is not None
            else BaseURL.DATA_SANDBOX if sandbox else BaseURL.DATA
        )

        super().__init__(
            api_key=api_key,
            secret_key=secret_key,
            oauth_token=oauth_token,
            api_version="v1beta3",
            base_url=base_url,
            sandbox=sandbox,
            raw_data=raw_data,
            use_basic_auth=use_basic_auth,
            timeout=timeout,
        )

    @overload
    def get_crypto_bars(
        self,
        request_params: CryptoBarsRequest,
        feed: CryptoFeed,
        handle_pagination: Literal[PaginationType.ITERATOR],
    ) -> Iterator[Union[BarSet, RawData]]: ...

    @overload
    def get_crypto_bars(
        self,
        request_params: CryptoBarsRequest,
        *,
        feed: CryptoFeed = ...,
        handle_pagination: Literal[PaginationType.ITERATOR],
    ) -> Iterator[Union[BarSet, RawData]]: ...

    @overload
    def get_crypto_bars(
        self,
        request_params: CryptoBarsRequest,
        feed: CryptoFeed = ...,
        handle_pagination: Optional[
            Literal[PaginationType.FULL, PaginationType.NONE]
        ] = None,
    ) -> Union[BarSet, RawData]: ...

    @overload
    def get_crypto_bars(
        self,
        request_params: CryptoBarsRequest,
        feed: CryptoFeed = ...,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[BarSet, RawData, Iterator[Union[BarSet, RawData]]]: ...

    def get_crypto_bars(
        self,
        request_params: CryptoBarsRequest,
        feed: Union[CryptoFeed, CryptoHistoricalLoc] = CryptoFeed.US,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[BarSet, RawData, Iterator[Union[BarSet, RawData]]]:
        """Gets bar/candle data for a cryptocurrency or list of cryptocurrencies.

        Args:
            request_params (CryptoBarsRequest): The parameters for the request.
            feed (CryptoFeed): The data feed for crypto bars.
            handle_pagination (Optional[PaginationType]): How to page through the results. Defaults to
              ``PaginationType.NONE`` (one page). ``PaginationType.FULL`` fetches every page and returns one merged BarSet.
              ``PaginationType.ITERATOR`` returns a lazy iterator that fetches and yields one page at a time,
              so large queries don't have to fit in memory. ``PaginationType.NONE`` fetches only one page;
              pass its ``next_page_token`` as the request's ``page_token`` to continue.

        Returns:
            Union[BarSet, RawData, Iterator[Union[BarSet, RawData]]]: The crypto bar data either in raw or wrapped form, or an
              iterator of pages for ``PaginationType.ITERATOR`` (raw JSON pages if raw_data is set).
        """

        return self._get_paginated_marketdata(
            path=f"/crypto/{feed.value}/bars",
            params=request_params.to_request_fields(),
            page_size=10_000,
            set_type=BarSet,
            handle_pagination=handle_pagination,
        )

    @overload
    def get_crypto_quotes(
        self,
        request_params: CryptoQuoteRequest,
        feed: CryptoFeed,
        handle_pagination: Literal[PaginationType.ITERATOR],
    ) -> Iterator[Union[QuoteSet, RawData]]: ...

    @overload
    def get_crypto_quotes(
        self,
        request_params: CryptoQuoteRequest,
        *,
        feed: CryptoFeed = ...,
        handle_pagination: Literal[PaginationType.ITERATOR],
    ) -> Iterator[Union[QuoteSet, RawData]]: ...

    @overload
    def get_crypto_quotes(
        self,
        request_params: CryptoQuoteRequest,
        feed: CryptoFeed = ...,
        handle_pagination: Optional[
            Literal[PaginationType.FULL, PaginationType.NONE]
        ] = None,
    ) -> Union[QuoteSet, RawData]: ...

    @overload
    def get_crypto_quotes(
        self,
        request_params: CryptoQuoteRequest,
        feed: CryptoFeed = ...,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[QuoteSet, RawData, Iterator[Union[QuoteSet, RawData]]]: ...

    def get_crypto_quotes(
        self,
        request_params: CryptoQuoteRequest,
        feed: Union[CryptoFeed, CryptoHistoricalLoc] = CryptoFeed.US,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[QuoteSet, RawData, Iterator[Union[QuoteSet, RawData]]]:
        """Returns the quote data for a cryptocurrency or list of cryptocurrencies.

        Args:
            request_params (CryptoQuoteRequest): The parameters for the request.
            feed (CryptoFeed): The data feed for crypto quotes.
            handle_pagination (Optional[PaginationType]): How to page through the results. Defaults to
              ``PaginationType.NONE`` (one page). ``PaginationType.FULL`` fetches every page and returns one merged QuoteSet.
              ``PaginationType.ITERATOR`` returns a lazy iterator that fetches and yields one page at a time,
              so large queries don't have to fit in memory. ``PaginationType.NONE`` fetches only one page;
              pass its ``next_page_token`` as the request's ``page_token`` to continue.

        Returns:
            Union[QuoteSet, RawData, Iterator[Union[QuoteSet, RawData]]]: The crypto quote data either in raw or wrapped form, or an
              iterator of pages for ``PaginationType.ITERATOR`` (raw JSON pages if raw_data is set).
        """

        return self._get_paginated_marketdata(
            path=f"/crypto/{feed.value}/quotes",
            params=request_params.to_request_fields(),
            page_size=10_000,
            set_type=QuoteSet,
            handle_pagination=handle_pagination,
        )

    @overload
    def get_crypto_trades(
        self,
        request_params: CryptoTradesRequest,
        feed: CryptoFeed,
        handle_pagination: Literal[PaginationType.ITERATOR],
    ) -> Iterator[Union[TradeSet, RawData]]: ...

    @overload
    def get_crypto_trades(
        self,
        request_params: CryptoTradesRequest,
        *,
        feed: CryptoFeed = ...,
        handle_pagination: Literal[PaginationType.ITERATOR],
    ) -> Iterator[Union[TradeSet, RawData]]: ...

    @overload
    def get_crypto_trades(
        self,
        request_params: CryptoTradesRequest,
        feed: CryptoFeed = ...,
        handle_pagination: Optional[
            Literal[PaginationType.FULL, PaginationType.NONE]
        ] = None,
    ) -> Union[TradeSet, RawData]: ...

    @overload
    def get_crypto_trades(
        self,
        request_params: CryptoTradesRequest,
        feed: CryptoFeed = ...,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[TradeSet, RawData, Iterator[Union[TradeSet, RawData]]]: ...

    def get_crypto_trades(
        self,
        request_params: CryptoTradesRequest,
        feed: Union[CryptoFeed, CryptoHistoricalLoc] = CryptoFeed.US,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[TradeSet, RawData, Iterator[Union[TradeSet, RawData]]]:
        """Returns the price and sales history over a given time period for a cryptocurrency
        or list of cryptocurrencies.

        Args:
            request_params (CryptoTradesRequest): The parameters for the request.
            feed (CryptoFeed): The data feed for crypto trades.
            handle_pagination (Optional[PaginationType]): How to page through the results. Defaults to
              ``PaginationType.NONE`` (one page). ``PaginationType.FULL`` fetches every page and returns one merged TradeSet.
              ``PaginationType.ITERATOR`` returns a lazy iterator that fetches and yields one page at a time,
              so large queries don't have to fit in memory. ``PaginationType.NONE`` fetches only one page;
              pass its ``next_page_token`` as the request's ``page_token`` to continue.

        Returns:
            Union[TradeSet, RawData, Iterator[Union[TradeSet, RawData]]]: The trade data either in raw or wrapped form, or an
              iterator of pages for ``PaginationType.ITERATOR`` (raw JSON pages if raw_data is set).
        """

        return self._get_paginated_marketdata(
            path=f"/crypto/{feed.value}/trades",
            params=request_params.to_request_fields(),
            page_size=10_000,
            set_type=TradeSet,
            handle_pagination=handle_pagination,
        )

    def get_crypto_latest_trade(
        self,
        request_params: CryptoLatestTradeRequest,
        feed: Union[CryptoFeed, CryptoLatestLoc] = CryptoFeed.US,
    ) -> Union[Dict[str, Trade], RawData]:
        """Returns the latest trade for a coin.

        Args:
            request_params (CryptoLatestTradeRequest): The parameters for the request.
            feed (CryptoFeed): The data feed for the latest crypto trade.

        Returns:
            Union[Dict[str, Trade], RawData]: The latest trade in raw or wrapped format
        """

        raw_trades = self._get_marketdata(
            path=f"/crypto/{feed.value}/latest/trades",
            params=request_params.to_request_fields(),
        )

        if self._use_raw_data:
            return raw_trades

        return parse_obj_as_symbol_dict(Trade, raw_trades)

    def get_crypto_latest_quote(
        self,
        request_params: CryptoLatestQuoteRequest,
        feed: Union[CryptoFeed, CryptoLatestLoc] = CryptoFeed.US,
    ) -> Union[Dict[str, Quote], RawData]:
        """Returns the latest quote for a coin.

        Args:
            request_params (CryptoLatestQuoteRequest): The parameters for the request.
            feed (CryptoFeed): The data feed for the latest crypto quote.

        Returns:
            Union[Dict[str, Quote], RawData]: The latest quote in raw or wrapped format
        """

        raw_quotes = self._get_marketdata(
            path=f"/crypto/{feed.value}/latest/quotes",
            params=request_params.to_request_fields(),
        )

        if self._use_raw_data:
            return raw_quotes

        return parse_obj_as_symbol_dict(Quote, raw_quotes)

    def get_crypto_latest_bar(
        self,
        request_params: CryptoLatestBarRequest,
        feed: Union[CryptoFeed, CryptoLatestLoc] = CryptoFeed.US,
    ) -> Union[Dict[str, Bar], RawData]:
        """Returns the latest minute bar for a coin.

        Args:
            request_params (CryptoLatestBarRequest): The parameters for the request.
            feed (CryptoFeed): The data feed for the latest crypto bar.

        Returns:
            Union[Dict[str, Bar], RawData]: The latest bar in raw or wrapped format
        """

        raw_bars = self._get_marketdata(
            path=f"/crypto/{feed.value}/latest/bars",
            params=request_params.to_request_fields(),
        )

        if self._use_raw_data:
            return raw_bars

        return parse_obj_as_symbol_dict(Bar, raw_bars)

    def get_crypto_latest_orderbook(
        self,
        request_params: CryptoLatestOrderbookRequest,
        feed: Union[CryptoFeed, CryptoLatestLoc] = CryptoFeed.US,
    ) -> Union[Dict[str, Orderbook], RawData]:
        """
        Returns the latest orderbook state for the queried crypto symbols.

        Args:
            request_params (CryptoOrderbookRequest): The parameters for the orderbook request.
            feed (CryptoFeed): The data feed for the latest crypto orderbook.

        Returns:
            Union[Dict[str, Orderbook], RawData]: The orderbook data either in raw or wrapped form.
        """

        raw_orderbooks = self._get_marketdata(
            path=f"/crypto/{feed.value}/latest/orderbooks",
            params=request_params.to_request_fields(),
        )

        if self._use_raw_data:
            return raw_orderbooks

        return parse_obj_as_symbol_dict(Orderbook, raw_orderbooks)

    def get_crypto_snapshot(
        self,
        request_params: CryptoSnapshotRequest,
        feed: Union[CryptoFeed, CryptoLatestLoc] = CryptoFeed.US,
    ) -> Union[Snapshot, RawData]:
        """Returns snapshots of queried crypto symbols. Snapshots contain latest trade, latest quote, latest minute bar,
        latest daily bar and previous daily bar data for the queried symbols.

        Args:
            request_params (CryptoSnapshotRequest): The parameters for the snapshot request.
            feed (CryptoFeed): The data feed for crypto snapshots.

        Returns:
            Union[SnapshotSet, RawData]: The snapshot data either in raw or wrapped form
        """

        raw_snapshots = self._get_marketdata(
            path=f"/crypto/{feed.value}/snapshots",
            params=request_params.to_request_fields(),
        )

        if self._use_raw_data:
            return raw_snapshots

        return parse_obj_as_symbol_dict(Snapshot, raw_snapshots)

    # We override the _validate_credentials static method for crypto,
    # because crypto does not actually require authentication.
    @staticmethod
    def _validate_credentials(
        api_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        oauth_token: Optional[str] = None,
    ) -> Credentials:
        """Gathers API credentials from parameters and environment variables, and validates them.
        Args:
            api_key (Optional[str]): The API key for authentication. Defaults to None.
            secret_key (Optional[str]): The secret key for authentication. Defaults to None.
            oauth_token (Optional[str]): The oauth token if authenticating via OAuth. Defaults to None.
        Raises:
             ValueError: If the combination of keys and tokens provided are not valid.
        Returns:
            Credentials: The set of validated authentication keys
        """

        if oauth_token and (api_key or secret_key):
            raise ValueError(
                "Either an oauth_token or an api_key may be supplied, but not both"
            )

        if api_key and not secret_key:
            raise ValueError(
                "A corresponding secret_key must be supplied with the api_key"
            )

        if not api_key and secret_key:
            raise ValueError(
                "A corresponding api_key must be supplied with the secret_key"
            )

        return api_key, secret_key, oauth_token
