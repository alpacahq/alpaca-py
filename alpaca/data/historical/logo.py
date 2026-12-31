from typing import Optional

from alpaca.common.enums import BaseURL
from alpaca.common.rest import RESTClient
from alpaca.common.types import RequestTimeout
from alpaca.common.utils import encode_path_symbol


class LogoClient(RESTClient):
    """
    The REST client for Alpaca company logo images.

    Responses are ``image/png`` bytes. There is no JSON response model.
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
        Instantiates a Logo Client.

        Args:
            api_key (Optional[str], optional): Alpaca API key. Defaults to None.
            secret_key (Optional[str], optional): Alpaca API secret key. Defaults to None.
            oauth_token (Optional[str]): The oauth token if authenticating via OAuth. Defaults to None.
            use_basic_auth (bool, optional): If true, API requests will use basic authorization headers.
            raw_data (bool, optional): Unused. Logo responses are always raw bytes.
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

    def get_logo(self, symbol: str, placeholder: Optional[bool] = None) -> bytes:
        """Returns the company logo for ``symbol`` as PNG bytes.

        Args:
            symbol (str): The ticker identifier used in the request path.
            placeholder (Optional[bool]): When false, omit the placeholder image if no logo exists.
                When omitted, the server default (true) applies.

        Returns:
            bytes: The PNG image.
        """
        params = None
        if placeholder is not None:
            params = {"placeholder": str(placeholder).lower()}

        url = (
            self._base_url
            + "/"
            + self._api_version
            + "/logos/"
            + encode_path_symbol(symbol)
        )
        response = self._request_raw("GET", url, params=params)
        try:
            return response.content
        finally:
            response.close()
