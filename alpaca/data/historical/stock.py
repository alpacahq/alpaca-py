from copy import deepcopy
from typing import (
    Any,
    Callable,
    Dict,
    Iterator,
    Literal,
    Optional,
    Type,
    Union,
    overload,
)

from pydantic import BaseModel

from alpaca.common.enums import BaseURL, PaginationType
from alpaca.common.rest import RESTClient
from alpaca.common.types import RawData, RequestTimeout
from alpaca.common.utils import encode_path_symbol, path_segment
from alpaca.data import Bar, Quote, Snapshot, Trade
from alpaca.data.enums import StockMetaConditionsTapeParameter
from alpaca.data._generated.models import (
    StockAuctionsResp,
    StockAuctionsRespSingle,
)
from alpaca.data.historical.utils import (
    parse_obj_as_symbol_dict,
)
from alpaca.data.models import BarSet, QuoteSet, TradeSet

_ENVELOPE_META = {"next_page_token", "symbol", "currency"}
# Market Data OAS `limit` maximum on stock bars, quotes, trades, and auctions.
_STOCK_PAGE_LIMIT = 10_000


def _envelope_item_count(body: Dict[str, Any]) -> int:
    """Count list items in one response page, ignoring envelope metadata."""
    total = 0
    for key, value in body.items():
        if key in _ENVELOPE_META:
            continue
        if isinstance(value, list):
            total += len(value)
        elif isinstance(value, dict):
            total += sum(
                len(items) for items in value.values() if isinstance(items, list)
            )
    return total


def _symbol_set(
    set_type: Type[Any], list_field: str
) -> Callable[[Dict[str, Any]], Any]:
    """Parse one single-symbol page into the set type used by the multi-symbol methods."""

    def parse(raw: Dict[str, Any]) -> Any:
        if not isinstance(raw, dict):
            return set_type({})
        symbol = raw.get("symbol")
        items = raw.get(list_field) or []
        page = set_type({symbol: items} if symbol else {})
        page.next_page_token = raw.get("next_page_token")
        return page

    return parse


def _merge_envelope_pages(pages: list) -> Dict[str, Any]:
    """Concatenate list fields across pages and clear ``next_page_token``."""
    if not pages:
        return {}
    merged = deepcopy(pages[0]) if isinstance(pages[0], dict) else {}
    for page in pages[1:]:
        if not isinstance(page, dict):
            continue
        for key, value in page.items():
            if key in _ENVELOPE_META:
                continue
            current = merged.get(key)
            if isinstance(current, list) and isinstance(value, list):
                current.extend(deepcopy(value))
            elif isinstance(current, dict) and isinstance(value, dict):
                for name, items in value.items():
                    existing = current.get(name)
                    if isinstance(existing, list) and isinstance(items, list):
                        existing.extend(deepcopy(items))
                    else:
                        current[name] = deepcopy(items)
            else:
                merged[key] = deepcopy(value)
    merged["next_page_token"] = None
    return merged


from alpaca.data.requests import (
    StockAuctionsForSymbolRequest,
    StockAuctionsRequest,
    StockBarsForSymbolRequest,
    StockBarsRequest,
    StockLatestBarForSymbolRequest,
    StockLatestBarRequest,
    StockLatestQuoteForSymbolRequest,
    StockLatestQuoteRequest,
    StockLatestTradeForSymbolRequest,
    StockLatestTradeRequest,
    StockQuotesForSymbolRequest,
    StockQuotesRequest,
    StockSnapshotForSymbolRequest,
    StockSnapshotRequest,
    StockTradesForSymbolRequest,
    StockTradesRequest,
)


class StockHistoricalDataClient(RESTClient):
    """
    The REST client for interacting with Alpaca Market Data API stock data endpoints.

    Learn more on https://docs.alpaca.markets/us/docs/about-market-data-api
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        oauth_token: Optional[str] = None,
        use_basic_auth: bool = False,
        raw_data: bool = False,
        url_override: Optional[str] = None,
        sandbox: bool = False,
        timeout: Optional[RequestTimeout] = None,
    ) -> None:
        """
        Instantiates a Historical Data Client.

        Args:
            api_key (Optional[str], optional): Alpaca API key. Defaults to None.
            secret_key (Optional[str], optional): Alpaca API secret key. Defaults to None.
            oauth_token (Optional[str]): The oauth token if authenticating via OAuth. Defaults to None.
            use_basic_auth (bool, optional): If true, API requests will use basic authorization headers. Set to true if using
              broker api sandbox credentials
            raw_data (bool, optional): If True, return data without wrapping it in SDK models. Defaults to False.
            url_override (Optional[str], optional): If specified allows you to override the base url the client points
              to for proxy/testing.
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
            use_basic_auth=use_basic_auth,
            api_version="v2",
            base_url=base_url,
            sandbox=sandbox,
            raw_data=raw_data,
            timeout=timeout,
        )

    @overload
    def get_stock_bars(
        self,
        request_params: StockBarsRequest,
        handle_pagination: Literal[PaginationType.ITERATOR],
    ) -> Iterator[Union[BarSet, RawData]]: ...

    @overload
    def get_stock_bars(
        self,
        request_params: StockBarsRequest,
        handle_pagination: Optional[
            Literal[PaginationType.FULL, PaginationType.NONE]
        ] = None,
    ) -> Union[BarSet, RawData]: ...

    @overload
    def get_stock_bars(
        self,
        request_params: StockBarsRequest,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[BarSet, RawData, Iterator[Union[BarSet, RawData]]]: ...

    def get_stock_bars(
        self,
        request_params: StockBarsRequest,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[BarSet, RawData, Iterator[Union[BarSet, RawData]]]:
        """Returns bar data for an equity or list of equities over a given
        time period and timeframe.

        Args:
            request_params (GetStockBarsRequest): The request object for retrieving stock bar data.
            handle_pagination (Optional[PaginationType]): How to page through the results. Defaults to
              ``PaginationType.FULL``, which fetches every page and returns one merged BarSet.
              ``PaginationType.ITERATOR`` returns a lazy iterator that fetches and yields one page at a time,
              so large queries don't have to fit in memory. ``PaginationType.NONE`` fetches only one page;
              pass its ``next_page_token`` as the request's ``page_token`` to continue.

        Returns:
            Union[BarSet, RawData, Iterator[Union[BarSet, RawData]]]: The bar data either in raw or wrapped form, or an
              iterator of pages for ``PaginationType.ITERATOR`` (raw JSON pages if raw_data is set).
        """
        return self._get_paginated_marketdata(
            path="/stocks/bars",
            params=request_params.to_request_fields(),
            page_size=10_000,
            set_type=BarSet,
            handle_pagination=handle_pagination,
        )

    @overload
    def get_stock_quotes(
        self,
        request_params: StockQuotesRequest,
        handle_pagination: Literal[PaginationType.ITERATOR],
    ) -> Iterator[Union[QuoteSet, RawData]]: ...

    @overload
    def get_stock_quotes(
        self,
        request_params: StockQuotesRequest,
        handle_pagination: Optional[
            Literal[PaginationType.FULL, PaginationType.NONE]
        ] = None,
    ) -> Union[QuoteSet, RawData]: ...

    @overload
    def get_stock_quotes(
        self,
        request_params: StockQuotesRequest,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[QuoteSet, RawData, Iterator[Union[QuoteSet, RawData]]]: ...

    def get_stock_quotes(
        self,
        request_params: StockQuotesRequest,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[QuoteSet, RawData, Iterator[Union[QuoteSet, RawData]]]:
        """Returns level 1 quote data over a given time period for a security or list of securities.

        Args:
            request_params (GetStockQuotesRequest): The request object for retrieving stock quote data.
            handle_pagination (Optional[PaginationType]): How to page through the results. Defaults to
              ``PaginationType.FULL``, which fetches every page and returns one merged QuoteSet.
              ``PaginationType.ITERATOR`` returns a lazy iterator that fetches and yields one page at a time,
              so large queries don't have to fit in memory. ``PaginationType.NONE`` fetches only one page;
              pass its ``next_page_token`` as the request's ``page_token`` to continue.

        Returns:
            Union[QuoteSet, RawData, Iterator[Union[QuoteSet, RawData]]]: The quote data either in raw or wrapped form, or an
              iterator of pages for ``PaginationType.ITERATOR`` (raw JSON pages if raw_data is set).
        """
        return self._get_paginated_marketdata(
            path="/stocks/quotes",
            params=request_params.to_request_fields(),
            page_size=10_000,
            set_type=QuoteSet,
            handle_pagination=handle_pagination,
        )

    @overload
    def get_stock_trades(
        self,
        request_params: StockTradesRequest,
        handle_pagination: Literal[PaginationType.ITERATOR],
    ) -> Iterator[Union[TradeSet, RawData]]: ...

    @overload
    def get_stock_trades(
        self,
        request_params: StockTradesRequest,
        handle_pagination: Optional[
            Literal[PaginationType.FULL, PaginationType.NONE]
        ] = None,
    ) -> Union[TradeSet, RawData]: ...

    @overload
    def get_stock_trades(
        self,
        request_params: StockTradesRequest,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[TradeSet, RawData, Iterator[Union[TradeSet, RawData]]]: ...

    def get_stock_trades(
        self,
        request_params: StockTradesRequest,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[TradeSet, RawData, Iterator[Union[TradeSet, RawData]]]:
        """Returns the price and sales history over a given time period for a security or list of securities.

        Args:
            request_params (GetStockTradesRequest): The request object for retrieving stock trade data.
            handle_pagination (Optional[PaginationType]): How to page through the results. Defaults to
              ``PaginationType.FULL``, which fetches every page and returns one merged TradeSet.
              ``PaginationType.ITERATOR`` returns a lazy iterator that fetches and yields one page at a time,
              so large queries don't have to fit in memory. ``PaginationType.NONE`` fetches only one page;
              pass its ``next_page_token`` as the request's ``page_token`` to continue.

        Returns:
            Union[TradeSet, RawData, Iterator[Union[TradeSet, RawData]]]: The trade data either in raw or wrapped form, or an
              iterator of pages for ``PaginationType.ITERATOR`` (raw JSON pages if raw_data is set).
        """
        return self._get_paginated_marketdata(
            path="/stocks/trades",
            params=request_params.to_request_fields(),
            page_size=10_000,
            set_type=TradeSet,
            handle_pagination=handle_pagination,
        )

    def get_stock_latest_trade(
        self, request_params: StockLatestTradeRequest
    ) -> Union[Dict[str, Trade], RawData]:
        """Retrieves the latest trade for an equity symbol or list of equities.

        Args:
            request_params (StockLatestTradeRequest): The request object for retrieving the latest trade data.

        Returns:
            Union[Dict[str, Trade], RawData]: The latest trade in raw or wrapped format
        """
        raw_latest_trades = self._get_marketdata(
            path="/stocks/trades/latest",
            params=request_params.to_request_fields(),
        )

        if self._use_raw_data:
            return raw_latest_trades

        return parse_obj_as_symbol_dict(Trade, raw_latest_trades)

    def get_stock_latest_quote(
        self, request_params: StockLatestQuoteRequest
    ) -> Union[Dict[str, Quote], RawData]:
        """Retrieves the latest quote for an equity symbol or list of equity symbols.

        Args:
            request_params (StockLatestQuoteRequest): The request object for retrieving the latest quote data.

        Returns:
            Union[Dict[str, Quote], RawData]: The latest quote in raw or wrapped format
        """
        raw_latest_quotes = self._get_marketdata(
            path="/stocks/quotes/latest",
            params=request_params.to_request_fields(),
        )

        if self._use_raw_data:
            return raw_latest_quotes

        return parse_obj_as_symbol_dict(Quote, raw_latest_quotes)

    def get_stock_latest_bar(
        self, request_params: StockLatestBarRequest
    ) -> Union[Dict[str, Bar], RawData]:
        """Retrieves the latest minute bar for an equity symbol or list of equity symbols.

        Args:
            request_params (StockLatestBarRequest): The request object for retrieving the latest bar data.

        Returns:
            Union[Dict[str, Bar], RawData]: The latest minute bar in raw or wrapped format
        """
        raw_latest_bars = self._get_marketdata(
            path="/stocks/bars/latest",
            params=request_params.to_request_fields(),
        )

        if self._use_raw_data:
            return raw_latest_bars

        return parse_obj_as_symbol_dict(Bar, raw_latest_bars)

    def get_stock_snapshot(
        self, request_params: StockSnapshotRequest
    ) -> Union[Dict[str, Snapshot], RawData]:
        """Returns snapshots of queried symbols. Snapshots contain latest trade, latest quote, latest minute bar,
        latest daily bar and previous daily bar data for the queried symbols.

        Args:
            request_params (StockSnapshotRequest): The request object for retrieving snapshot data.

        Returns:
            Union[SnapshotSet, RawData]: The snapshot data either in raw or wrapped form
        """
        raw_snapshots = self._get_marketdata(
            path="/stocks/snapshots",
            params=request_params.to_request_fields(),
            no_sub_key=True,
        )

        if self._use_raw_data:
            return raw_snapshots

        return parse_obj_as_symbol_dict(Snapshot, raw_snapshots)

    @overload
    def get_stock_bars_for_symbol(
        self,
        request_params: StockBarsForSymbolRequest,
        handle_pagination: Literal[PaginationType.ITERATOR],
    ) -> Iterator[Union[BarSet, RawData]]: ...

    @overload
    def get_stock_bars_for_symbol(
        self,
        request_params: StockBarsForSymbolRequest,
        handle_pagination: Optional[
            Literal[PaginationType.FULL, PaginationType.NONE]
        ] = None,
    ) -> Union[BarSet, RawData]: ...

    @overload
    def get_stock_bars_for_symbol(
        self,
        request_params: StockBarsForSymbolRequest,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[BarSet, RawData, Iterator[Union[BarSet, RawData]]]: ...

    def get_stock_bars_for_symbol(
        self,
        request_params: StockBarsForSymbolRequest,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[BarSet, RawData, Iterator[Union[BarSet, RawData]]]:
        """Returns bar data for one equity symbol.

        The symbol is a path parameter. The default is one ``BarSet``, the same
        model ``get_stock_bars`` returns, so each bar has ``open``, ``close`` and
        ``timestamp``. Pass the page's ``next_page_token`` back as ``page_token``.

        Args:
            request_params (StockBarsForSymbolRequest): The request object for retrieving stock bar data.
            handle_pagination (Optional[PaginationType]): How to page through the results. Defaults to
              ``PaginationType.NONE`` (one page). ``PaginationType.FULL`` fetches every page and merges
              the bars. ``PaginationType.ITERATOR`` yields one page at a time.

        Returns:
            Union[BarSet, RawData, Iterator[Union[BarSet, RawData]]]: One page,
              every page merged, or an iterator of pages. Raw responses keep the API envelope.
        """
        return self._get_envelope(
            path=f"/stocks/{encode_path_symbol(request_params.symbol)}/bars",
            params=request_params.to_request_fields(),
            handle_pagination=handle_pagination,
            parse=_symbol_set(BarSet, "bars"),
        )

    @overload
    def get_stock_quotes_for_symbol(
        self,
        request_params: StockQuotesForSymbolRequest,
        handle_pagination: Literal[PaginationType.ITERATOR],
    ) -> Iterator[Union[QuoteSet, RawData]]: ...

    @overload
    def get_stock_quotes_for_symbol(
        self,
        request_params: StockQuotesForSymbolRequest,
        handle_pagination: Optional[
            Literal[PaginationType.FULL, PaginationType.NONE]
        ] = None,
    ) -> Union[QuoteSet, RawData]: ...

    @overload
    def get_stock_quotes_for_symbol(
        self,
        request_params: StockQuotesForSymbolRequest,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[
        QuoteSet,
        RawData,
        Iterator[Union[QuoteSet, RawData]],
    ]: ...

    def get_stock_quotes_for_symbol(
        self,
        request_params: StockQuotesForSymbolRequest,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[
        QuoteSet,
        RawData,
        Iterator[Union[QuoteSet, RawData]],
    ]:
        """Returns quote data for one equity symbol.

        The page is a ``QuoteSet``, the same model ``get_stock_quotes`` returns.

        Args:
            request_params (StockQuotesForSymbolRequest): The request object for retrieving stock quote data.
            handle_pagination (Optional[PaginationType]): How to page through the results. Defaults to
              ``PaginationType.NONE`` (one page). ``PaginationType.FULL`` fetches every page and merges
              the quotes. ``PaginationType.ITERATOR`` yields one page at a time.

        Returns:
            Union[QuoteSet, RawData, Iterator[Union[QuoteSet, RawData]]]: One page,
              every page merged, or an iterator of pages.
        """
        return self._get_envelope(
            path=f"/stocks/{encode_path_symbol(request_params.symbol)}/quotes",
            params=request_params.to_request_fields(),
            handle_pagination=handle_pagination,
            parse=_symbol_set(QuoteSet, "quotes"),
        )

    @overload
    def get_stock_trades_for_symbol(
        self,
        request_params: StockTradesForSymbolRequest,
        handle_pagination: Literal[PaginationType.ITERATOR],
    ) -> Iterator[Union[TradeSet, RawData]]: ...

    @overload
    def get_stock_trades_for_symbol(
        self,
        request_params: StockTradesForSymbolRequest,
        handle_pagination: Optional[
            Literal[PaginationType.FULL, PaginationType.NONE]
        ] = None,
    ) -> Union[TradeSet, RawData]: ...

    @overload
    def get_stock_trades_for_symbol(
        self,
        request_params: StockTradesForSymbolRequest,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[
        TradeSet,
        RawData,
        Iterator[Union[TradeSet, RawData]],
    ]: ...

    def get_stock_trades_for_symbol(
        self,
        request_params: StockTradesForSymbolRequest,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[
        TradeSet,
        RawData,
        Iterator[Union[TradeSet, RawData]],
    ]:
        """Returns trade data for one equity symbol.

        The page is a ``TradeSet``, the same model ``get_stock_trades`` returns.

        Args:
            request_params (StockTradesForSymbolRequest): The request object for retrieving stock trade data.
            handle_pagination (Optional[PaginationType]): How to page through the results. Defaults to
              ``PaginationType.NONE`` (one page). ``PaginationType.FULL`` fetches every page and merges
              the trades. ``PaginationType.ITERATOR`` yields one page at a time.

        Returns:
            Union[TradeSet, RawData, Iterator[Union[TradeSet, RawData]]]: One page,
              every page merged, or an iterator of pages.
        """
        return self._get_envelope(
            path=f"/stocks/{encode_path_symbol(request_params.symbol)}/trades",
            params=request_params.to_request_fields(),
            handle_pagination=handle_pagination,
            parse=_symbol_set(TradeSet, "trades"),
        )

    def get_stock_latest_bar_for_symbol(
        self, request_params: StockLatestBarForSymbolRequest
    ) -> Union[Bar, RawData]:
        """Returns the latest minute bar for one equity symbol.

        The bar is a ``Bar``, the same model ``get_stock_latest_bar`` returns.

        Args:
            request_params (StockLatestBarForSymbolRequest): The request object for retrieving the latest bar.

        Returns:
            Union[Bar, RawData]: The latest bar, or the JSON object the server sent.
        """
        return self._get_envelope(
            path=f"/stocks/{encode_path_symbol(request_params.symbol)}/bars/latest",
            params=request_params.to_request_fields(),
            parse=lambda raw: Bar(raw["symbol"], raw["bar"]),
        )

    def get_stock_latest_quote_for_symbol(
        self, request_params: StockLatestQuoteForSymbolRequest
    ) -> Union[Quote, RawData]:
        """Returns the latest quote for one equity symbol.

        The quote is a ``Quote``, the same model ``get_stock_latest_quote`` returns.

        Args:
            request_params (StockLatestQuoteForSymbolRequest): The request object for retrieving the latest quote.

        Returns:
            Union[Quote, RawData]: The latest quote, or the JSON object the server sent.
        """
        return self._get_envelope(
            path=f"/stocks/{encode_path_symbol(request_params.symbol)}/quotes/latest",
            params=request_params.to_request_fields(),
            parse=lambda raw: Quote(raw["symbol"], raw["quote"]),
        )

    def get_stock_latest_trade_for_symbol(
        self, request_params: StockLatestTradeForSymbolRequest
    ) -> Union[Trade, RawData]:
        """Returns the latest trade for one equity symbol.

        The trade is a ``Trade``, the same model ``get_stock_latest_trade`` returns.

        Args:
            request_params (StockLatestTradeForSymbolRequest): The request object for retrieving the latest trade.

        Returns:
            Union[Trade, RawData]: The latest trade, or the JSON object the server sent.
        """
        return self._get_envelope(
            path=f"/stocks/{encode_path_symbol(request_params.symbol)}/trades/latest",
            params=request_params.to_request_fields(),
            parse=lambda raw: Trade(raw["symbol"], raw["trade"]),
        )

    def get_stock_snapshot_for_symbol(
        self, request_params: StockSnapshotForSymbolRequest
    ) -> Union[Snapshot, RawData]:
        """Returns the latest snapshot for one equity symbol.

        The snapshot is a ``Snapshot``, the same model ``get_stock_snapshot`` returns.

        Args:
            request_params (StockSnapshotForSymbolRequest): The request object for retrieving the snapshot.

        Returns:
            Union[Snapshot, RawData]: The snapshot, or the JSON object the server sent.
        """
        return self._get_envelope(
            path=f"/stocks/{encode_path_symbol(request_params.symbol)}/snapshot",
            params=request_params.to_request_fields(),
            parse=lambda raw: Snapshot(raw["symbol"], raw),
        )

    @overload
    def get_stock_auctions(
        self,
        request_params: StockAuctionsRequest,
        handle_pagination: Literal[PaginationType.ITERATOR],
    ) -> Iterator[Union[StockAuctionsResp, RawData]]: ...

    @overload
    def get_stock_auctions(
        self,
        request_params: StockAuctionsRequest,
        handle_pagination: Optional[
            Literal[PaginationType.FULL, PaginationType.NONE]
        ] = None,
    ) -> Union[StockAuctionsResp, RawData]: ...

    @overload
    def get_stock_auctions(
        self,
        request_params: StockAuctionsRequest,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[
        StockAuctionsResp, RawData, Iterator[Union[StockAuctionsResp, RawData]]
    ]: ...

    def get_stock_auctions(
        self,
        request_params: StockAuctionsRequest,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[StockAuctionsResp, RawData, Iterator[Union[StockAuctionsResp, RawData]]]:
        """Returns auction prices for a list of equity symbols.

        Args:
            request_params (StockAuctionsRequest): The request object for retrieving auction data.
            handle_pagination (Optional[PaginationType]): How to page through the results. Defaults to
              ``PaginationType.NONE`` (one page). ``PaginationType.FULL`` fetches every page and merges
              auctions by symbol. ``PaginationType.ITERATOR`` yields one page at a time.

        Returns:
            Union[StockAuctionsResp, RawData, Iterator[Union[StockAuctionsResp, RawData]]]: One page,
              every page merged, or an iterator of pages. A page keeps ``currency`` and ``next_page_token``.
        """
        return self._get_envelope(
            model=StockAuctionsResp,
            path="/stocks/auctions",
            params=request_params.to_request_fields(),
            handle_pagination=handle_pagination,
        )

    @overload
    def get_stock_auctions_for_symbol(
        self,
        request_params: StockAuctionsForSymbolRequest,
        handle_pagination: Literal[PaginationType.ITERATOR],
    ) -> Iterator[Union[StockAuctionsRespSingle, RawData]]: ...

    @overload
    def get_stock_auctions_for_symbol(
        self,
        request_params: StockAuctionsForSymbolRequest,
        handle_pagination: Optional[
            Literal[PaginationType.FULL, PaginationType.NONE]
        ] = None,
    ) -> Union[StockAuctionsRespSingle, RawData]: ...

    @overload
    def get_stock_auctions_for_symbol(
        self,
        request_params: StockAuctionsForSymbolRequest,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[
        StockAuctionsRespSingle,
        RawData,
        Iterator[Union[StockAuctionsRespSingle, RawData]],
    ]: ...

    def get_stock_auctions_for_symbol(
        self,
        request_params: StockAuctionsForSymbolRequest,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[
        StockAuctionsRespSingle,
        RawData,
        Iterator[Union[StockAuctionsRespSingle, RawData]],
    ]:
        """Returns auction prices for one equity symbol.

        Args:
            request_params (StockAuctionsForSymbolRequest): The request object for retrieving auction data.
            handle_pagination (Optional[PaginationType]): How to page through the results. Defaults to
              ``PaginationType.NONE`` (one page). ``PaginationType.FULL`` fetches every page and merges
              the auctions. ``PaginationType.ITERATOR`` yields one page at a time.

        Returns:
            Union[StockAuctionsRespSingle, RawData, Iterator[Union[StockAuctionsRespSingle, RawData]]]:
              One page, every page merged, or an iterator of pages.
        """
        return self._get_envelope(
            model=StockAuctionsRespSingle,
            path=f"/stocks/{encode_path_symbol(request_params.symbol)}/auctions",
            params=request_params.to_request_fields(),
            handle_pagination=handle_pagination,
        )

    def get_stock_condition_codes(
        self,
        ticktype: Literal["trade", "quote"],
        tape: Union[StockMetaConditionsTapeParameter, str],
    ) -> RawData:
        """Returns the mapping between condition codes and names for one tape.

        Args:
            ticktype (Literal["trade", "quote"]): ``trade`` or ``quote``.
            tape (Union[StockMetaConditionsTapeParameter, str]): One-character tape
                name: ``A``, ``B``, or ``C``.

        Returns:
            RawData: Condition code map.
        """
        return self.get(
            path=f"/stocks/meta/conditions/{path_segment(ticktype)}",
            data={"tape": tape},
        )

    def get_stock_exchange_codes(self) -> RawData:
        """Returns the mapping between stock exchange codes and exchange names.

        Returns:
            RawData: Exchange code map.
        """
        return self.get(path="/stocks/meta/exchanges")

    def _get_envelope(
        self,
        path: str,
        params: Dict[str, Any],
        handle_pagination: Optional[PaginationType] = None,
        model: Optional[Type[BaseModel]] = None,
        parse: Optional[Callable[[Dict[str, Any]], Any]] = None,
    ) -> Union[BaseModel, RawData, Iterator[Union[BaseModel, RawData]]]:
        """GET a market-data envelope, one page unless ``handle_pagination`` says otherwise.

        ``PaginationType.NONE`` (the default) returns the first page intact.
        ``PaginationType.FULL`` follows ``next_page_token`` and merges list fields.
        ``PaginationType.ITERATOR`` yields one page at a time and does not request
        the next page until the caller advances.
        """
        if handle_pagination is None:
            handle_pagination = PaginationType.NONE

        if handle_pagination == PaginationType.NONE:
            query = dict(params)
            if query.get("limit") is not None:
                query["limit"] = min(int(query["limit"]), _STOCK_PAGE_LIMIT)
            raw = self.get(path=path, data=query)
            if self._use_raw_data:
                return raw
            return self._parse_envelope(model, parse, raw)

        if handle_pagination == PaginationType.ITERATOR:
            return self._iterate_envelopes(model, path, params, parse)

        if handle_pagination != PaginationType.FULL:
            raise ValueError(f"Invalid pagination type: {handle_pagination}.")

        pages = list(self._iter_raw_envelopes(path, params))
        if not pages:
            return {}
        merged = _merge_envelope_pages(pages)
        if self._use_raw_data:
            return merged
        return self._parse_envelope(model, parse, merged)

    def _parse_envelope(
        self,
        model: Optional[Type[BaseModel]],
        parse: Optional[Callable[[Dict[str, Any]], Any]],
        raw: Dict[str, Any],
    ) -> Any:
        if parse is not None:
            return parse(raw)
        if model is None:
            raise ValueError("An envelope parser or model is required.")
        return model.model_validate(raw)

    def _iterate_envelopes(
        self,
        model: Optional[Type[BaseModel]],
        path: str,
        params: Dict[str, Any],
        parse: Optional[Callable[[Dict[str, Any]], Any]] = None,
    ) -> Iterator[Union[BaseModel, RawData]]:
        for raw in self._iter_raw_envelopes(path, params):
            if self._use_raw_data:
                yield raw
            else:
                yield self._parse_envelope(model, parse, raw)

    def _iter_raw_envelopes(
        self, path: str, params: Dict[str, Any]
    ) -> Iterator[Dict[str, Any]]:
        query = dict(params)
        remaining = query.get("limit")
        if remaining is not None:
            remaining = int(remaining)
        page_token = query.get("page_token")

        while True:
            if remaining is not None and remaining < 1:
                break
            if remaining is not None:
                query["limit"] = min(remaining, _STOCK_PAGE_LIMIT)
            if page_token is None:
                query.pop("page_token", None)
            else:
                query["page_token"] = page_token

            raw = self.get(path=path, data=query)
            if not isinstance(raw, dict):
                raw = {}
            yield raw

            if remaining is not None:
                remaining -= _envelope_item_count(raw)
            page_token = raw.get("next_page_token")
            if not page_token:
                break
