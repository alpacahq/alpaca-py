import re
import platform
from fractions import Fraction

import numpy as np
import pytest
import requests_mock
from requests.exceptions import ReadTimeout
from requests_mock import Mocker

from alpaca import __version__
from alpaca.broker.client import BrokerClient
from alpaca.common.constants import DEFAULT_RETRY_ATTEMPTS, DEFAULT_RETRY_WAIT_SECONDS
from alpaca.common.enums import BaseURL
from alpaca.common.exceptions import APIError
from alpaca.common.rest import RESTClient
from alpaca.common.utils import get_default_user_agent
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.historical.corporate_actions import CorporateActionsClient
from alpaca.data.historical.crypto import CryptoHistoricalDataClient
from alpaca.data.historical.fixed_income import FixedIncomeClient
from alpaca.data.historical.logo import LogoClient
from alpaca.data.historical.news import NewsClient
from alpaca.data.historical.option import OptionHistoricalDataClient
from alpaca.data.historical.screener import ScreenerClient
from alpaca.trading.client import TradingClient

USER_AGENT_RE = re.compile(r"^APCA-PY/[^\s]+ Python/[^\s]+$")


def test_get_default_user_agent_format():
    """The User-Agent must follow APCA-<PLATFORM>/<sdk-version> <Runtime>/<runtime-version>."""

    user_agent = get_default_user_agent()

    assert USER_AGENT_RE.match(user_agent)
    assert user_agent == f"APCA-PY/{__version__} Python/{platform.python_version()}"


def test_rest_client_default_headers_include_user_agent(trading_client: TradingClient):
    headers = trading_client._get_default_headers()

    assert headers["User-Agent"] == get_default_user_agent()


def test_post_merges_caller_headers_onto_defaults(
    reqmock: Mocker, trading_client: TradingClient
):
    reqmock.post(f"{BaseURL.TRADING_PAPER.value}/v2/tokenization/mint", json={})

    trading_client.post(
        "/tokenization/mint",
        {"qty": "1"},
        headers={"Idempotency-Key": "mint-key"},
    )

    sent = reqmock.last_request.headers
    assert sent["Idempotency-Key"] == "mint-key"
    assert sent["APCA-API-KEY-ID"] == "key-id"
    assert sent["APCA-API-SECRET-KEY"] == "secret-key"
    assert sent["User-Agent"] == get_default_user_agent()


@pytest.mark.parametrize("method", ["GET", "DELETE"])
def test_request_rejects_params_for_get_and_delete(
    reqmock: Mocker, trading_client: TradingClient, method: str
):
    with pytest.raises(ValueError, match="`params` is not supported"):
        trading_client._request(method, "/orders", {"a": "1"}, params={"b": "2"})

    assert reqmock.call_count == 0


def test_get_rejects_params_passed_through_kwargs(
    reqmock: Mocker, trading_client: TradingClient
):
    with pytest.raises(ValueError, match="`params` is not supported"):
        trading_client.get("/orders", {"a": "1"}, params={"b": "2"})

    assert reqmock.call_count == 0


def test_post_sends_params_as_query_string(
    reqmock: Mocker, trading_client: TradingClient
):
    reqmock.post(f"{BaseURL.TRADING_PAPER.value}/v2/watchlists", json={})

    trading_client.post("/watchlists", {"name": "Tech"}, params={"name": "Tech"})

    assert reqmock.last_request.qs == {"name": ["tech"]}


def test_request_sends_user_agent_header(
    reqmock: Mocker, trading_client: TradingClient
):
    reqmock.get(
        f"{BaseURL.TRADING_PAPER.value}/v2/clock",
        text="""
        {
          "timestamp": "2022-04-28T14:07:04.451420928-04:00",
          "is_open": true,
          "next_open": "2022-04-29T09:30:00-04:00",
          "next_close": "2022-04-28T16:00:00-04:00"
        }
        """,
    )

    trading_client.get_clock()

    assert reqmock.called_once
    assert reqmock.last_request.headers["User-Agent"] == get_default_user_agent()


def test_request_retries_rate_limited_response(
    reqmock: Mocker, trading_client: TradingClient, monkeypatch
):
    """A 429 (Rate Limit) response is retried by default instead of raised."""
    sleeps = []
    monkeypatch.setattr(
        "alpaca.common.rest.time.sleep", lambda seconds: sleeps.append(seconds)
    )
    reqmock.get(
        f"{BaseURL.TRADING_PAPER.value}/v2/clock",
        [
            {"status_code": 429, "text": '{"message": "rate limit exceeded"}'},
            {
                "status_code": 200,
                "text": """
                {
                  "timestamp": "2022-04-28T14:07:04.451420928-04:00",
                  "is_open": true,
                  "next_open": "2022-04-29T09:30:00-04:00",
                  "next_close": "2022-04-28T16:00:00-04:00"
                }
                """,
            },
        ],
    )

    clock = trading_client.get_clock()

    assert reqmock.call_count == 2
    assert clock.is_open
    # Confirms the retry loop actually waits between attempts, not just that
    # it retries.
    assert sleeps == [DEFAULT_RETRY_WAIT_SECONDS]


def test_request_raises_after_exhausting_retries(
    reqmock: Mocker, trading_client: TradingClient, monkeypatch
):
    """If every attempt is rate limited, the client gives up and raises APIError
    instead of retrying forever."""
    monkeypatch.setattr("alpaca.common.rest.time.sleep", lambda seconds: None)
    reqmock.get(
        f"{BaseURL.TRADING_PAPER.value}/v2/clock",
        status_code=429,
        text='{"message": "rate limit exceeded"}',
    )

    with pytest.raises(APIError):
        trading_client.get_clock()

    # One initial attempt plus one retry per configured retry attempt.
    assert reqmock.call_count == DEFAULT_RETRY_ATTEMPTS + 1


def test_request_raw_refuses_redirects(reqmock: Mocker, trading_client: TradingClient):
    captured = {}
    real_request = trading_client._session.request

    def record_request(method, url, **kwargs):
        captured.update(kwargs)
        return real_request(method, url, **kwargs)

    trading_client._session.request = record_request
    reqmock.get("https://example.test/stream", text="ok")

    response = trading_client._request_raw("GET", "https://example.test/stream")

    response.close()
    assert captured["allow_redirects"] is False


def test_zero_retries_raise_on_first_rate_limit(reqmock: Mocker, monkeypatch):
    sleeps = []
    monkeypatch.setattr("alpaca.common.rest.time.sleep", sleeps.append)
    client = RESTClient(BaseURL.TRADING_PAPER, "key", "secret", retry_attempts=0)
    reqmock.get(
        f"{BaseURL.TRADING_PAPER.value}/v2/clock",
        status_code=429,
        json={"message": "rate limit exceeded"},
    )
    with pytest.raises(APIError):
        client.get("/clock")
    assert reqmock.call_count == 1
    assert sleeps == []


@pytest.mark.parametrize(
    ("timeout", "expected"),
    [
        (None, None),
        (2.5, 2.5),
        (3, 3.0),
        (2_147_483.647, 2_147_483.647),
        ((1.0, 3.0), (1.0, 3.0)),
        ((None, 5), (None, 5.0)),
        ((2, None), (2.0, None)),
        ((None, None), (None, None)),
        (np.int64(5), 5.0),
        (np.float32(5.0), 5.0),
        (Fraction(5, 2), 2.5),
        ((np.int64(5), Fraction(1, 3)), (5.0, 1 / 3)),
    ],
)
def test_rest_client_accepts_valid_timeouts(reqmock: Mocker, timeout, expected):
    reqmock.get(requests_mock.ANY, json={})
    client = RESTClient(BaseURL.TRADING_PAPER, "key", "secret", timeout=timeout)

    client.get("/clock")

    sent_timeout = reqmock.last_request.timeout
    assert sent_timeout == expected
    values = sent_timeout if isinstance(sent_timeout, tuple) else (sent_timeout,)
    assert all(value is None or type(value) is float for value in values)


@pytest.mark.parametrize(
    "timeout",
    [
        0,
        -1,
        0.0,
        True,
        np.bool_(True),
        "3",
        float("nan"),
        float("inf"),
        np.float32("nan"),
        np.float32("inf"),
        np.float32(2_147_483.75),
        np.int64(3_000_000),
        (float("inf"), 1),
        (1, float("inf")),
        2_147_483.648,
        1e20,
        (1e20, 5),
        (5, 1e20),
        10**400,
        (1.0,),
        (1.0, 2.0, 3.0),
        [1.0, 2.0],
        (0, 1),
    ],
)
def test_rest_client_rejects_invalid_timeouts(reqmock: Mocker, timeout):
    with pytest.raises(ValueError, match="timeout must be a finite positive number"):
        RESTClient(BaseURL.TRADING_PAPER, "key", "secret", timeout=timeout)

    assert reqmock.call_count == 0


def test_rest_client_overflowing_timeout_error_does_not_echo_value(reqmock: Mocker):
    with pytest.raises(ValueError, match="too large") as excinfo:
        RESTClient(BaseURL.TRADING_PAPER, "key", "secret", timeout=10**400)

    assert len(str(excinfo.value)) < 300
    assert isinstance(excinfo.value.__cause__, OverflowError)
    assert reqmock.call_count == 0


@pytest.mark.parametrize(
    "client_class",
    [
        TradingClient,
        BrokerClient,
        StockHistoricalDataClient,
        CryptoHistoricalDataClient,
        OptionHistoricalDataClient,
        NewsClient,
        ScreenerClient,
        FixedIncomeClient,
        CorporateActionsClient,
        LogoClient,
    ],
)
def test_every_rest_client_sends_its_timeout(reqmock: Mocker, client_class):
    reqmock.get(requests_mock.ANY, json={})
    configured = client_class("key", "secret", timeout=(1.0, 3.0))
    default = client_class("key", "secret")

    configured.get("/anything")
    default.get("/anything")

    assert [sent.timeout for sent in reqmock.request_history] == [(1.0, 3.0), None]


def test_request_raw_uses_client_timeout_unless_streaming(reqmock: Mocker):
    reqmock.get("https://example.test/file", text="ok")
    client = RESTClient(BaseURL.TRADING_PAPER, "key", "secret", timeout=2.5)

    client._request_raw("GET", "https://example.test/file").close()
    client._request_raw("GET", "https://example.test/file", timeout=7).close()
    client._request_raw("GET", "https://example.test/file", stream=True).close()

    assert [sent.timeout for sent in reqmock.request_history] == [2.5, 7, None]


@pytest.mark.parametrize(
    ("client_class", "method", "args"),
    [
        (TradingClient, "get_clock", ()),
        (LogoClient, "get_logo", ("AAPL",)),
    ],
)
def test_rest_body_read_timeout_is_not_retried(
    reqmock, stalled_response_body, client_class, method, args
):
    reqmock.get(requests_mock.ANY, raw=stalled_response_body)
    client = client_class("key", "secret", timeout=0.5)

    with pytest.raises(ReadTimeout, match="Read timed out"):
        getattr(client, method)(*args)

    assert reqmock.call_count == 1
