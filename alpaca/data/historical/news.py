from typing import Iterator, Optional, Union

from alpaca.common.enums import BaseURL, PaginationType
from alpaca.common.rest import RESTClient
from alpaca.common.types import RawData, RequestTimeout
from alpaca.data.models.news import NewsSet
from alpaca.data.requests import NewsRequest


class NewsClient(RESTClient):
    """
    The REST client for interacting with Alpaca News API endpoints.

    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        oauth_token: Optional[str] = None,
        use_basic_auth: bool = False,
        raw_data: bool = False,
        url_override: Optional[str] = None,
        timeout: Optional[RequestTimeout] = None,
    ) -> None:
        """
        Instantiates a Historical Data Client.

        Args:
            api_key (Optional[str], optional): Alpaca API key. Defaults to None.
            secret_key (Optional[str], optional): Alpaca API secret key. Defaults to None.
            oauth_token (Optional[str]): The oauth token if authenticating via OAuth. Defaults to None.
            use_basic_auth (bool, optional): If true, API requests will use basic authorization headers.
            raw_data (bool, optional): If True, return data without wrapping it in SDK models. Defaults to False.
            url_override (Optional[str], optional): If specified allows you to override the base url the client points
              to for proxy/testing.
            timeout (Optional[RequestTimeout]): Connect and read timeout in seconds for each HTTP
              request, or a ``(connect, read)`` pair where either side may be ``None``. A request
              that times out raises ``requests.exceptions.Timeout`` and is not retried. Defaults to
              None (no timeout).

        Raises:
            ValueError: If ``timeout`` is not a positive number of seconds or a valid pair.
        """
        super().__init__(
            api_key=api_key,
            secret_key=secret_key,
            oauth_token=oauth_token,
            use_basic_auth=use_basic_auth,
            api_version="v1beta1",
            base_url=url_override if url_override is not None else BaseURL.DATA,
            sandbox=False,
            raw_data=raw_data,
            timeout=timeout,
        )

    def get_news(
        self,
        request_params: NewsRequest,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[RawData, NewsSet, Iterator[Union[RawData, NewsSet]]]:
        """Returns news data.

        Args:
            request_params (NewsRequest): The request params to filter the news data.
            handle_pagination (Optional[PaginationType]): How to page through the results. Defaults to
              ``PaginationType.FULL``, which fetches every page and returns one merged NewsSet.
              ``PaginationType.ITERATOR`` yields one page at a time. ``PaginationType.NONE`` fetches
              only one page; pass its ``next_page_token`` as the request's ``page_token`` to continue.
        """
        return self._get_paginated_marketdata(
            path="/news",
            params=request_params.to_request_fields(),
            page_size=50,
            set_type=NewsSet,
            handle_pagination=handle_pagination,
        )
