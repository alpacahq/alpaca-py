import base64
import numbers
import time
from abc import ABC
from collections import defaultdict
from collections.abc import Callable
from contextlib import contextmanager
from itertools import chain
from typing import (
    TYPE_CHECKING,
    Any,
    Dict,
    Iterator,
    List,
    Optional,
    Tuple,
    Type,
    Union,
)

from pydantic import BaseModel
from requests import Response, Session
from requests.exceptions import ConnectionError, HTTPError, ReadTimeout
from urllib3.exceptions import ReadTimeoutError

from alpaca.common.constants import (
    DEFAULT_RETRY_ATTEMPTS,
    DEFAULT_RETRY_EXCEPTION_CODES,
    DEFAULT_RETRY_WAIT_SECONDS,
)
from alpaca.common.exceptions import APIError, RetryException
from alpaca.common.types import Credentials, HTTPResult, RawData, RequestTimeout
from alpaca.common.utils import get_default_user_agent

from .constants import PageItem
from .enums import BaseURL, PaginationType

if TYPE_CHECKING:
    from alpaca.data.models.base import BaseDataSet


# CPython's socket polling path passes the timeout to poll() as a C int in
# milliseconds. Use the signed 32-bit range for both timeout values.
# https://github.com/python/cpython/blob/v3.11.0/Modules/socketmodule.c#L709-L724
_MAX_REQUEST_TIMEOUT_SECONDS = (2**31 - 1) / 1000


@contextmanager
def _convert_timeout_errors() -> Iterator[None]:
    """Expose response-body read timeouts as Requests timeouts."""
    try:
        yield
    except ConnectionError as error:
        # Requests wraps urllib3 read timeouts raised during body iteration.
        if error.args and isinstance(error.args[0], ReadTimeoutError):
            raise ReadTimeout(
                str(error), request=error.request, response=error.response
            ) from error
        raise


class RESTClient(ABC):
    """Abstract base class for REST clients"""

    def __init__(
        self,
        base_url: Union[BaseURL, str],
        api_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        oauth_token: Optional[str] = None,
        use_basic_auth: bool = False,
        api_version: str = "v2",
        sandbox: bool = False,
        raw_data: bool = False,
        retry_attempts: Optional[int] = None,
        retry_wait_seconds: Optional[int] = None,
        retry_exception_codes: Optional[List[int]] = None,
        timeout: Optional[RequestTimeout] = None,
    ) -> None:
        """Abstract base class for REST clients. Handles submitting HTTP requests to
        Alpaca API endpoints.

        Args:
            base_url (Union[BaseURL, str]): The base url to target requests to. Should be an instance of BaseURL, but
              allows for raw str if you need to override
            api_key (Optional[str]): The api key string for authentication.
            secret_key (Optional[str]): The corresponding secret key string for the api key.
            oauth_token (Optional[str]): The oauth token if authenticating via OAuth.
            use_basic_auth (bool): Whether API requests should use basic authorization headers.
            api_version (Optional[str]): The API version for the endpoints.
            sandbox (bool): False if the live API should be used.
            raw_data (bool): Whether API responses should be wrapped in data models or returned raw.
            retry_attempts (Optional[int]): The number of times to retry a request that returns a RetryException.
              Set to 0 to disable retries.
            retry_wait_seconds (Optional[int]): The number of seconds to wait between requests before retrying.
            retry_exception_codes (Optional[List[int]]): The API exception codes to retry a request on.
            timeout (Optional[RequestTimeout]): Connect and read timeout in seconds, or a
              ``(connect, read)`` pair where either side may be ``None``. ``None`` sets no timeout.

        Raises:
            ValueError: If ``timeout`` is not a positive number of seconds or a valid pair.
        """

        self._api_key, self._secret_key, self._oauth_token = self._validate_credentials(
            api_key=api_key, secret_key=secret_key, oauth_token=oauth_token
        )
        self._api_version: str = api_version
        self._base_url: Union[BaseURL, str] = base_url
        self._sandbox: bool = sandbox
        self._use_basic_auth: bool = use_basic_auth
        self._use_raw_data: bool = raw_data
        self._session: Session = Session()
        self._timeout: Optional[RequestTimeout] = self._validate_timeout(timeout)

        # setting up request retry configurations
        self._retry: int = DEFAULT_RETRY_ATTEMPTS
        self._retry_wait: int = DEFAULT_RETRY_WAIT_SECONDS
        self._retry_codes: List[int] = DEFAULT_RETRY_EXCEPTION_CODES

        if retry_attempts is not None and retry_attempts >= 0:
            self._retry = retry_attempts

        if retry_wait_seconds and retry_wait_seconds > 0:
            self._retry_wait = retry_wait_seconds

        if retry_exception_codes:
            self._retry_codes = retry_exception_codes

    def _request(
        self,
        method: str,
        path: str,
        data: Optional[Union[dict, str]] = None,
        base_url: Optional[Union[BaseURL, str]] = None,
        api_version: Optional[str] = None,
        headers: Optional[dict] = None,
        params: Optional[dict] = None,
        supports_idempotency_key: bool = False,
    ) -> HTTPResult:
        """Prepares and submits HTTP requests to given API endpoint and returns response.
        Handles retrying if 429 (Rate Limit) error arises.

        Args:
            method (str): The API endpoint HTTP method
            path (str): The API endpoint path
            data (Optional[Union[dict, str]]): Either the payload in json format, query params urlencoded, or a dict
             of values to be converted to appropriate format based on `method`. Defaults to None.
            base_url (Optional[Union[BaseURL, str]]): The base URL of the API. Defaults to None.
            api_version (Optional[str]): The API version. Defaults to None.
            headers (Optional[dict]): Extra request headers merged onto the default
             auth and User-Agent headers. A name already set by the defaults is replaced.
            params (Optional[dict]): Query parameters for methods that also send a body.
             GET and DELETE send ``data`` as the query string, so ``params`` is rejected there.
            supports_idempotency_key (bool): Whether the endpoint documents that it deduplicates
             requests by ``Idempotency-Key``. Only then is a write that sends the key retried
             after a 504. Defaults to False.

        Raises:
            ValueError: Raised if ``params`` is given for a GET or DELETE request.

        Returns:
            HTTPResult: The response from the API
        """
        if params and method.upper() in ["GET", "DELETE"]:
            raise ValueError(
                f"`params` is not supported for {method.upper()} requests; "
                "pass the query parameters as `data`"
            )

        base_url = base_url or self._base_url
        version = api_version if api_version else self._api_version
        url: str = base_url + "/" + version + path

        request_headers = self._get_default_headers()
        if headers:
            request_headers.update(headers)

        opts = {
            "headers": request_headers,
            # Since we allow users to set endpoint URL via env var,
            # human error to put non-SSL endpoint could exploit
            # uncanny issues in non-GET request redirecting http->https.
            # It's better to fail early if the URL isn't right.
            "allow_redirects": False,
        }

        if method.upper() in ["GET", "DELETE"]:
            opts["params"] = data
        else:
            opts["json"] = data
            if params:
                opts["params"] = params

        if self._timeout is not None:
            opts["timeout"] = self._timeout

        retry = self._retry

        while retry >= 0:
            try:
                return self._one_request(
                    method,
                    url,
                    opts,
                    retry,
                    supports_idempotency_key=supports_idempotency_key,
                )
            except RetryException:
                time.sleep(self._retry_wait)
                retry -= 1
                continue

    def _get_default_headers(self) -> dict:
        """
        Returns a dict with some default headers set; ie AUTH headers and such that should be useful on all requests
        Extracted for cases when using the default request functions are insufficient

        Returns:
            dict: The resulting dict of headers
        """
        headers = self._get_auth_headers()

        headers["User-Agent"] = get_default_user_agent()

        return headers

    def _get_auth_headers(self) -> dict:
        """
        Get the auth headers for a request. Meant to be overridden in clients that don't use this format for requests,
        ie: BrokerClient

        Returns:
            dict: A dict containing the expected auth headers
        """

        headers = {}

        if self._oauth_token:
            headers["Authorization"] = "Bearer " + self._oauth_token
        elif self._use_basic_auth:
            if self._api_key and self._secret_key:
                api_key_secret = "{key}:{secret}".format(
                    key=self._api_key, secret=self._secret_key
                ).encode("utf-8")
                encoded_api_key_secret = base64.b64encode(api_key_secret).decode(
                    "utf-8"
                )
                headers["Authorization"] = "Basic " + encoded_api_key_secret
        elif self._api_key or self._secret_key:
            headers["APCA-API-KEY-ID"] = self._api_key
            headers["APCA-API-SECRET-KEY"] = self._secret_key

        return headers

    @_convert_timeout_errors()
    def _one_request(
        self,
        method: str,
        url: str,
        opts: dict,
        retry: int,
        supports_idempotency_key: bool = False,
    ) -> dict:
        """Perform one request, possibly raising RetryException in the case
        the response is 429. Otherwise, if error text contain "code" string,
        then it decodes to json object and returns APIError.
        Returns the body json in the 200 status.

        Args:
            method (str): The HTTP method - GET, POST, etc
            url (str): The API endpoint URL
            opts (dict): Contains optional parameters including headers and parameters
            retry (int): The number of times to retry in case of RetryException
            supports_idempotency_key (bool): Whether the endpoint deduplicates requests by
              ``Idempotency-Key``

        Raises:
            RetryException: Raised if request produces 429 error and retry limit has not been reached
            APIError: Raised if API returns an error

        Returns:
            dict: The response data
        """
        response = self._session.request(method, url, **opts)

        try:
            response.raise_for_status()
        except HTTPError as http_error:
            # Honour the configured retry codes. A 504 (gateway timeout) can be
            # returned after the server already committed the request, so only
            # replay it automatically for read-only methods. Writes are unsafe
            # even when their HTTP method looks idempotent: DELETE also submits
            # liquidation orders in the trading API, and a retried partial close
            # can liquidate twice. The exception is an endpoint that documents
            # Idempotency-Key support, when the key was sent: every retry reuses
            # it, so the server returns the first result. Check the prepared
            # request, since Requests merges header names case-insensitively and
            # drops None values.
            read_only = method.upper() in ("GET", "HEAD", "OPTIONS")
            replay_safe = read_only or (
                supports_idempotency_key
                and bool(response.request.headers.get("Idempotency-Key"))
            )
            retryable_status = response.status_code in self._retry_codes and (
                response.status_code != 504 or replay_safe
            )
            if retryable_status and retry > 0:
                raise RetryException()

            # raise API error for all other errors
            error = response.text

            raise APIError(error, http_error)

        if response.text != "":
            return response.json()

    def _request_raw(
        self,
        method: str,
        url: str,
        params: Optional[dict] = None,
        headers: Optional[dict] = None,
        stream: bool = False,
        timeout: Optional[RequestTimeout] = None,
    ) -> Response:
        """Submits an HTTP request to a full URL and returns the unparsed response,
        with the same retry behavior as ``_request``. Use for non-JSON (bytes) or
        streamed responses. When ``stream`` is true the caller must close the response.

        Args:
            method (str): The HTTP method
            url (str): The full request URL
            params (Optional[dict]): Query parameters
            headers (Optional[dict]): Request headers. Defaults to the default headers.
            stream (bool): Whether to stream the response body.
            timeout (Optional[RequestTimeout]): Connect and read timeout in seconds, or
                ``(connect, read)``. When ``None``, a non-streamed request uses the client
                timeout, while a stream never times out. Streams never inherit the client timeout
                because their read timeout is the longest quiet gap between bytes.

        Raises:
            APIError: Raised if the API returns an error (after retries are exhausted)
            requests.exceptions.Timeout: Raised if connecting or reading before this
                method returns exceeds ``timeout``. With ``stream=True``, Requests raises
                ``ConnectionError`` for body read timeouts during iteration. Read the body
                inside ``_convert_timeout_errors()`` to receive ``ReadTimeout``.

        Returns:
            Response: The successful response
        """
        if timeout is None and not stream:
            timeout = self._timeout

        opts = {
            "headers": headers if headers is not None else self._get_default_headers(),
            "params": params,
            "stream": stream,
            "timeout": timeout,
            # Same reason as ``_request``: a user-configured base URL must not
            # follow a redirect that would send auth headers to another host.
            "allow_redirects": False,
        }

        retry = self._retry

        while retry >= 0:
            try:
                return self._one_raw_request(method, url, opts, retry)
            except RetryException:
                time.sleep(self._retry_wait)
                retry -= 1

    @_convert_timeout_errors()
    def _one_raw_request(
        self, method: str, url: str, opts: dict, retry: int
    ) -> Response:
        """Performs one request, raising RetryException for retryable status codes
        while retries remain, and APIError for any other error. The error body is
        read before the (possibly streamed) response is closed.
        """
        response = self._session.request(method, url, **opts)

        try:
            response.raise_for_status()
        except HTTPError as http_error:
            try:
                if response.status_code in self._retry_codes and retry > 0:
                    raise RetryException()

                error = response.text
                raise APIError(error, http_error)
            finally:
                response.close()

        return response

    def get(
        self, path: str, data: Optional[Union[dict, str]] = None, **kwargs
    ) -> HTTPResult:
        """Performs a single GET request

        Args:
            path (str): The API endpoint path
            data (Union[dict, str], optional): Query parameters to send, either
            as a str urlencoded, or a dict of values to be converted. Defaults to None.

        Returns:
            dict: The response
        """
        return self._request("GET", path, data, **kwargs)

    def post(
        self,
        path: str,
        data: Optional[Union[dict, List[dict]]] = None,
        headers: Optional[dict] = None,
        params: Optional[dict] = None,
        api_version: Optional[str] = None,
    ) -> HTTPResult:
        """Performs a single POST request

        Args:
            path (str): The API endpoint path
            data (Optional[Union[dict, List[dict]]): The json payload as a dict of values to be converted.
             Defaults to None.
            headers (Optional[dict]): Extra request headers merged onto the default headers.
            params (Optional[dict]): Query parameters sent alongside the body.
            api_version (Optional[str]): Overrides the client API version for this request.

        Returns:
            dict: The response
        """
        return self._request(
            "POST",
            path,
            data,
            api_version=api_version,
            headers=headers,
            params=params,
        )

    def put(
        self, path: str, data: Optional[dict] = None, params: Optional[dict] = None
    ) -> dict:
        """Performs a single PUT request

        Args:
            path (str): The API endpoint path
            data (Optional[dict]): The json payload as a dict of values to be converted.
             Defaults to None.
            params (Optional[dict]): Query parameters sent alongside the body.

        Returns:
            dict: The response
        """
        return self._request("PUT", path, data, params=params)

    def patch(
        self, path: str, data: Optional[dict] = None, params: Optional[dict] = None
    ) -> dict:
        """Performs a single PATCH request

        Args:
            path (str): The API endpoint path
            data (Optional[dict]): The json payload as a dict of values to be converted.
             Defaults to None.
            params (Optional[dict]): Query parameters sent alongside the body.

        Returns:
            dict: The response
        """
        return self._request("PATCH", path, data, params=params)

    def delete(
        self,
        path,
        data: Optional[Union[dict, str]] = None,
        api_version: Optional[str] = None,
    ) -> dict:
        """Performs a single DELETE request

        Args:
            path (str): The API endpoint path
            data (Union[dict, str], optional): The payload if any. Defaults to None.
            api_version (Optional[str]): Overrides the client API version for this request.

        Returns:
            dict: The response
        """
        return self._request("DELETE", path, data, api_version=api_version)

    # TODO: Refactor to be able to handle both parsing to types and parsing to collections of types (parse_as_obj)
    def response_wrapper(
        self, model: Type[BaseModel], raw_data: RawData, **kwargs
    ) -> Union[BaseModel, RawData]:
        """To allow the user to get raw response from the api, we wrap all
        functions with this method, checking if the user has set raw_data
        bool. if they didn't, we wrap the response with a BaseModel object.

        Args:
            model (Type[BaseModel]): Class that response will be wrapped in
            raw_data (RawData): The raw data from API in dictionary
            kwargs : Any constructor parameters necessary for the base model

        Returns:
            Union[BaseModel, RawData]: either raw or parsed data
        """
        if self._use_raw_data:
            return raw_data
        else:
            return model(raw_data=raw_data, **kwargs)

    @staticmethod
    def _validate_pagination(
        max_items_limit: Optional[int], handle_pagination: Optional[PaginationType]
    ) -> PaginationType:
        """
        Private method for validating the max_items_limit and handle_pagination arguments, returning the resolved
        PaginationType.
        """
        if handle_pagination is None:
            # Same default as 0.45.0: every method that takes handle_pagination here
            # shipped returning all pages, so None must keep meaning FULL.
            handle_pagination = PaginationType.FULL

        if handle_pagination != PaginationType.FULL and max_items_limit is not None:
            raise ValueError(
                "max_items_limit can only be specified for PaginationType.FULL"
            )
        return handle_pagination

    @staticmethod
    def _return_paginated_result(
        iterator: Iterator[PageItem], handle_pagination: PaginationType
    ) -> Union[List[PageItem], Iterator[List[PageItem]]]:
        """
        Private method for converting an iterator that yields results to the proper pagination type result.
        """
        if handle_pagination == PaginationType.NONE:
            # One page. An empty first page is an empty list, not StopIteration.
            return next(iterator, [])
        elif handle_pagination == PaginationType.FULL:
            # the iterator returns "pages", so we use chain to flatten them all into 1 list
            return list(chain.from_iterable(iterator))
        elif handle_pagination == PaginationType.ITERATOR:
            return iterator
        else:
            raise ValueError(f"Invalid pagination type: {handle_pagination}.")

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

        if not oauth_token and not api_key:
            raise ValueError("You must supply a method of authentication")

        if oauth_token and (api_key or secret_key):
            raise ValueError(
                "Either an oauth_token or an api_key may be supplied, but not both"
            )

        if not oauth_token and not (api_key and secret_key):
            raise ValueError(
                "A corresponding secret_key must be supplied with the api_key"
            )

        return api_key, secret_key, oauth_token

    @staticmethod
    def _validate_timeout(
        timeout: Optional[RequestTimeout],
    ) -> Optional[RequestTimeout]:
        """Validate the timeout and normalize its numbers for the socket layer.

        Args:
            timeout (Optional[RequestTimeout]): A finite positive number of seconds,
              or a ``(connect, read)`` pair whose entries may also be ``None``.
              Each number must fit in the supported socket polling range.

        Raises:
            ValueError: If ``timeout`` is not one of the accepted forms.

        Returns:
            Optional[RequestTimeout]: The timeout with numeric values converted to floats.
        """

        def normalize_seconds(value: Any) -> Optional[float]:
            if value is None:
                return None
            if isinstance(value, numbers.Real) and not isinstance(value, bool):
                try:
                    seconds = float(value)
                except OverflowError as error:
                    # Do not echo the value: an integer this large can be hundreds
                    # of digits long.
                    raise ValueError(
                        "timeout must be a finite positive number of seconds or a "
                        "(connect, read) pair of finite positive numbers or None. "
                        "A number is too large to convert to a float; each number "
                        f"must be at most {_MAX_REQUEST_TIMEOUT_SECONDS} seconds"
                    ) from error
                if 0 < seconds <= _MAX_REQUEST_TIMEOUT_SECONDS:
                    return seconds

            raise ValueError(
                "timeout must be a finite positive number of seconds or a (connect, read) "
                "pair of finite positive numbers or None. Each number must be at most "
                f"{_MAX_REQUEST_TIMEOUT_SECONDS} seconds, got {timeout!r}"
            )

        if isinstance(timeout, tuple) and len(timeout) == 2:
            connect, read = timeout
            return normalize_seconds(connect), normalize_seconds(read)
        return normalize_seconds(timeout)

    def _iter_marketdata_pages(
        self,
        path: str,
        params: Dict[str, Any],
        page_limit: int = 10_000,
        page_size: Optional[int] = None,
        no_sub_key: bool = False,
    ) -> Iterator[Tuple[HTTPResult, RawData]]:
        """Lazily requests market data one API page at a time.

        Yields a ``(response, entries)`` tuple per page, where ``response`` is the
        JSON body as returned by the API and ``entries`` is the data extracted from
        it (keyed by symbol for most endpoints). A ``limit`` in ``params`` is
        respected across pages, the same way ``_get_marketdata`` respects it.
        """
        # Missing page_size indicates that we should not set a limit (e.g. for latest endpoints)
        actual_limit = min(page_size, page_limit) if page_size else None
        limit = params.get("limit")
        # Item counts per key, mirroring how _get_marketdata merges pages:
        # lists are extended across pages, other values replace earlier ones.
        counts: Dict[str, int] = {}
        page_token = params.get("page_token")

        while True:
            # `limit` is a total across pages. Each request stays within the
            # route's page size (`page_size`) and `page_limit`.
            if limit is not None:
                remaining = int(limit) - sum(counts.values())
                if remaining < 1:
                    break
                caps = [remaining, page_limit]
                if page_size is not None:
                    caps.append(page_size)
                actual_limit = min(caps)
            params["limit"] = actual_limit
            params["page_token"] = page_token

            response = self.get(path=path, data=params)
            entries = _get_marketdata_entries(response, no_sub_key)

            # if we've sent a request with a limit, keep count of the items received
            if actual_limit:
                for k, v in entries.items():
                    if isinstance(v, list):
                        counts[k] = counts.get(k, 0) + len(v)
                    else:
                        counts[k] = len(v)

            # read the token before yielding: callers get the (mutable) response itself
            page_token = response.get("next_page_token", None)

            yield response, entries

            if page_token is None:
                break

    def _get_marketdata(
        self,
        path: str,
        params: Dict[str, Any],
        page_limit: int = 10_000,
        page_size: Optional[int] = None,
        no_sub_key: bool = False,
    ) -> Dict[str, List[Any]]:
        d = defaultdict(list)

        for _, entries in self._iter_marketdata_pages(
            path=path,
            params=params,
            page_limit=page_limit,
            page_size=page_size,
            no_sub_key=no_sub_key,
        ):
            for k, v in entries.items():
                if isinstance(v, list):
                    d[k].extend(v)
                else:
                    d[k] = v

        return dict(d)

    def _get_paginated_marketdata(
        self,
        path: str,
        params: Dict[str, Any],
        page_size: int,
        set_type: Type["BaseDataSet"],
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union["BaseDataSet", RawData, Iterator[Union["BaseDataSet", RawData]]]:
        """Fetches a paginated time series (bars, quotes or trades) according to ``handle_pagination``.

        * ``PaginationType.FULL`` (default, as in 0.45.0): every page is fetched and
          merged into one set, or one symbol-keyed dict with ``raw_data=True``.
          A ``limit`` in ``params`` is a total across pages.
        * ``PaginationType.NONE``: requests only the first page and returns it
          (with ``next_page_token`` set), or the raw JSON page with ``raw_data=True``.
          Pass that token back through the request's ``page_token`` to fetch the next page.
        * ``PaginationType.ITERATOR``: returns a lazy iterator that requests one API page at
          a time and yields it as its own set (with ``next_page_token`` set), or as the raw
          JSON page with ``raw_data=True``.
        """
        if handle_pagination is None:
            # Every caller shipped in 0.45.0 returning all pages; keep that default.
            handle_pagination = PaginationType.FULL

        if handle_pagination == PaginationType.FULL:
            raw = self._get_marketdata(path=path, params=params, page_size=page_size)
            if self._use_raw_data:
                return raw
            return set_type(raw)

        if handle_pagination not in (PaginationType.ITERATOR, PaginationType.NONE):
            raise ValueError(f"Invalid pagination type: {handle_pagination}.")

        pages = self._iter_marketdata_pages(
            path=path, params=params, page_size=page_size
        )

        def to_page(response: HTTPResult, entries: RawData):
            if self._use_raw_data:
                return response
            page = set_type(entries)
            page.next_page_token = response.get("next_page_token")
            return page

        iterator = (to_page(response, entries) for response, entries in pages)

        if handle_pagination == PaginationType.ITERATOR:
            return iterator

        # PaginationType.NONE returns the first page. An empty API body is
        # still yielded, so next() returns that page.
        try:
            return next(iterator)
        except StopIteration:
            # A non-positive limit yields nothing and sends no request.
            # Return an empty page instead of letting StopIteration escape.
            if self._use_raw_data:
                return {}
            return set_type({})


def _get_marketdata_entries(response: HTTPResult, no_sub_key: bool) -> RawData:
    if no_sub_key:
        return response

    data_keys = {
        "bar",
        "bars",
        "corporate_actions",
        "news",
        "orderbook",
        "orderbooks",
        "quote",
        "quotes",
        "snapshot",
        "snapshots",
        "trade",
        "trades",
    }
    selected_keys = data_keys.intersection(response)
    # Neither of these should ever happen!
    if selected_keys is None or len(selected_keys) < 1:
        raise ValueError("The data in response does not match any known keys.")
    if len(selected_keys) > 1:
        raise ValueError("The data in response matches multiple known keys.")
    selected_key = selected_keys.pop()
    if selected_key == "news":
        return {"news": response[selected_key]}
    return response[selected_key]
