from typing import Iterator, Optional, Union

import sseclient
from requests.exceptions import ConnectionError as ConnectionError
from requests.exceptions import ReadTimeout as ReadTimeout
from urllib3.exceptions import ReadTimeoutError as ReadTimeoutError

from alpaca.common.enums import BaseURL, PaginationType
from alpaca.common.rest import RESTClient, _convert_timeout_errors
from alpaca.common.types import RawData, RequestTimeout
from alpaca.data.models.corporate_actions import CorporateActionsSet
from alpaca.data.requests import CorporateActionEventsRequest, CorporateActionsRequest

# Market-data SSE writes a ``:heartbeat`` comment every 10 seconds. Three missed
# beats is long enough to ignore one late comment and short enough that a
# half-open socket stops the iterator instead of blocking it forever.
_CORPORATE_ACTION_EVENTS_READ_TIMEOUT_SECONDS = 30


class CorporateActionsClient(RESTClient):
    """
    The REST client for interacting with Alpaca Corporate Actions API endpoints.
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
        Instantiates a Corporate Actions Client.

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
              that times out raises ``requests.exceptions.Timeout`` and is not retried.
              With the default ``None``, ordinary HTTP requests have no timeout and the
              corporate-action events stream keeps its 30-second read timeout. A configured
              timeout also applies to the event stream, which sends a heartbeat every 10 seconds.

        Raises:
            ValueError: If ``timeout`` is not a positive number of seconds or a valid pair.
        """
        super().__init__(
            api_key=api_key,
            secret_key=secret_key,
            oauth_token=oauth_token,
            use_basic_auth=use_basic_auth,
            api_version="v1",
            base_url=url_override if url_override is not None else BaseURL.DATA,
            sandbox=False,
            raw_data=raw_data,
            timeout=timeout,
        )

    def get_corporate_actions(
        self,
        request_params: CorporateActionsRequest,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[
        RawData, CorporateActionsSet, Iterator[Union[RawData, CorporateActionsSet]]
    ]:
        """Returns corporate actions data.

        Args:
            request_params (CorporateActionsRequest): The request params to filter the corporate actions data.
            handle_pagination (Optional[PaginationType]): How to page through the results. Defaults to
              ``PaginationType.FULL``, which fetches every page and returns one merged set.
              ``PaginationType.ITERATOR`` yields one page at a time. ``PaginationType.NONE`` fetches
              only one page; pass its ``next_page_token`` back as the request's ``page_token`` to
              fetch the next page.
        """
        params = request_params.to_request_fields()

        if request_params.symbols:
            params["symbols"] = ",".join(request_params.symbols)
        if request_params.cusips:
            params["cusips"] = ",".join(request_params.cusips)
        if request_params.types:
            params["types"] = ",".join(request_params.types)
        if request_params.ids:
            params["ids"] = ",".join(request_params.ids)

        return self._get_paginated_marketdata(
            path="/corporate-actions",
            params=params,
            page_size=1000,
            set_type=CorporateActionsSet,
            handle_pagination=handle_pagination,
        )

    def get_corporate_action_events(
        self, request_params: Optional[CorporateActionEventsRequest] = None
    ) -> Iterator:
        """
        Subscribes to the corporate-actions SSE stream.

        The client itself is version ``v1``. This stream is ``v1beta1``, so the
        request URL is ``/v1beta1/events/corporate-actions`` and does not use the
        client API version prefix.

        Args:
            request_params: Query filters and the optional ``Last-Event-Id`` reconnect header.

        Returns:
            Iterator: Yields event payloads as they arrive.

        Raises:
            requests.exceptions.Timeout: No bytes arrived within the read timeout
                (the client ``timeout`` if set, otherwise 30 seconds), including a stall
                after events have started. The caller can reconnect with ``last_event_id``.
        """
        params = {}
        headers = self._get_sse_headers()

        if request_params is not None:
            params = request_params.to_request_fields()
            if request_params.last_event_id:
                headers["Last-Event-Id"] = request_params.last_event_id

        url = self._base_url + "/v1beta1/events/corporate-actions"
        response = self._request_raw(
            "GET",
            url,
            params=params,
            headers=headers,
            stream=True,
            timeout=(
                self._timeout
                if self._timeout is not None
                else _CORPORATE_ACTION_EVENTS_READ_TIMEOUT_SECONDS
            ),
        )

        client = sseclient.SSEClient(response)
        try:
            with _convert_timeout_errors():
                for event in client.events():
                    yield event.data
        finally:
            response.close()

    def _get_sse_headers(self) -> dict:
        headers = self._get_default_headers()
        headers["Connection"] = "keep-alive"
        headers["Cache-Control"] = "no-cache"
        headers["Accept"] = "text/event-stream"
        return headers
