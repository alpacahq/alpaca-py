from typing import Optional, Union

from alpaca.common._deprecation import build_from_response as _build_from_response
from alpaca.common.enums import BaseURL
from alpaca.common.rest import RESTClient
from alpaca.common.types import RawData, RequestTimeout
from alpaca.data.models.screener import MostActives, Movers
from alpaca.data.requests import MarketMoversRequest, MostActivesRequest


class ScreenerClient(RESTClient):
    """
    The REST client for interacting with Alpaca Screener API endpoints.

    Learn more about the screener endpoints:
    most actives: https://docs.alpaca.markets/us/reference/mostactives-1
    market movers: https://docs.alpaca.markets/us/reference/movers-1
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

    def get_most_actives(
        self, request_params: MostActivesRequest
    ) -> Union[RawData, MostActives]:
        """Returns most active stocks."""
        response = self.get(
            path="/screener/stocks/most-actives",
            data=request_params.to_request_fields(),
        )
        if self._use_raw_data:
            return response
        return _build_from_response(MostActives, response)

    def get_market_movers(
        self, request_params: MarketMoversRequest
    ) -> Union[RawData, Movers]:
        """Return market movers."""
        response = self.get(
            path=f"/screener/{request_params.market_type.lower()}/movers",
            data=request_params.model_dump(exclude={"market_type"}),
        )
        if self._use_raw_data:
            return response
        return _build_from_response(Movers, response)
