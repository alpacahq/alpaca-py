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
from alpaca.trading.requests import ClosePositionRequest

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


def _client_with_504_first(monkeypatch):
    """A client whose transport returns 504 once, then 200, recording calls."""
    client = RESTClient(BaseURL.TRADING_PAPER, "key", "secret", retry_attempts=3)
    calls = []

    class _Response:
        def __init__(self, status):
            self.status_code = status
            self.text = '{"message": "gateway timeout"}'

        def raise_for_status(self):
            if self.status_code >= 400:
                raise __import__("requests").HTTPError()

        def json(self):
            return {}

    def fake_request(method, url, **kwargs):
        calls.append(method)
        return _Response(504 if len(calls) == 1 else 200)

    client._session.request = fake_request
    monkeypatch.setattr("alpaca.common.rest.time.sleep", lambda seconds: None)
    return client, calls


def test_post_is_not_retried_after_504(monkeypatch):
    """A 504 may follow a committed write, so a POST must not be replayed."""
    client, calls = _client_with_504_first(monkeypatch)

    with pytest.raises(APIError):
        client.post("/v1/accounts/a/transfers", {})

    # A POST that got a 504 is reported once, never silently replayed.
    assert calls == ["POST"]


@pytest.mark.parametrize("retries", [0, 2])
def test_keyed_write_raises_after_exhausting_504_retries(
    reqmock: Mocker, monkeypatch, retries
):
    monkeypatch.setattr("alpaca.common.rest.time.sleep", lambda seconds: None)
    client = RESTClient(
        "https://example.invalid", "key", "secret", retry_attempts=retries
    )
    reqmock.post(
        "https://example.invalid/v2/test",
        status_code=504,
        json={"message": "gateway timeout"},
    )

    with pytest.raises(APIError) as exc:
        client._request(
            "POST",
            "/test",
            headers={"Idempotency-Key": "key-1"},
            supports_idempotency_key=True,
        )

    assert exc.value.status_code == 504
    assert reqmock.call_count == retries + 1


def _mock_504_then_200(reqmock: Mocker, monkeypatch) -> RESTClient:
    """A client using real Requests header handling, with one 504 before a 200."""
    monkeypatch.setattr("alpaca.common.rest.time.sleep", lambda seconds: None)
    reqmock.post(
        "https://example.invalid/v2/test",
        [
            {"status_code": 504, "json": {"message": "gateway timeout"}},
            {"status_code": 200, "json": {"ok": True}},
        ],
    )
    return RESTClient("https://example.invalid", "key", "secret", retry_attempts=3)


@pytest.mark.parametrize(
    "headers",
    [
        {"Idempotency-Key": "key-1"},
        {"idempotency-key": "key-1"},
        {"Idempotency-Key": None, "idempotency-key": "key-1"},
    ],
)
def test_supported_write_with_idempotency_key_is_retried_after_504(
    reqmock: Mocker, monkeypatch, headers
):
    """The server deduplicates on the key, so replaying the POST is safe."""
    client = _mock_504_then_200(reqmock, monkeypatch)

    result = client._request(
        "POST", "/test", {}, headers=headers, supports_idempotency_key=True
    )

    assert result == {"ok": True}
    assert [sent.headers["Idempotency-Key"] for sent in reqmock.request_history] == [
        "key-1",
        "key-1",
    ]


@pytest.mark.parametrize(
    "headers",
    [
        None,
        {"Idempotency-Key": ""},
        {"Idempotency-Key": None},
        # Requests treats both spellings as one header; the later None removes it.
        {"Idempotency-Key": "key-1", "idempotency-key": None},
    ],
)
def test_supported_write_without_a_sent_key_is_not_retried_after_504(
    reqmock: Mocker, monkeypatch, headers
):
    """Without a key on the wire, the server has nothing to deduplicate on."""
    client = _mock_504_then_200(reqmock, monkeypatch)

    with pytest.raises(APIError):
        client._request(
            "POST", "/test", {}, headers=headers, supports_idempotency_key=True
        )

    assert reqmock.call_count == 1
    assert not reqmock.last_request.headers.get("Idempotency-Key")


def test_post_with_idempotency_key_is_not_retried_after_504_without_opt_in(
    reqmock: Mocker, monkeypatch
):
    """The header alone does not prove that the endpoint deduplicates on it."""
    client = _mock_504_then_200(reqmock, monkeypatch)

    with pytest.raises(APIError):
        client.post("/test", {}, headers={"Idempotency-Key": "key-1"})

    assert reqmock.call_count == 1
    assert reqmock.last_request.headers["Idempotency-Key"] == "key-1"


def test_post_is_retried_after_429(reqmock: Mocker, monkeypatch):
    """Rate-limit retries for POST remain unchanged."""
    client = RESTClient("https://example.invalid", "key", "secret", retry_attempts=3)
    monkeypatch.setattr("alpaca.common.rest.time.sleep", lambda seconds: None)
    reqmock.post(
        "https://example.invalid/v2/test",
        [
            {"status_code": 429, "json": {"message": "rate limit"}},
            {"status_code": 200, "json": {"ok": True}},
        ],
    )
    assert client.post("/test", {"value": 1}) == {"ok": True}
    assert reqmock.call_count == 2
    assert all(call.method == "POST" for call in reqmock.request_history)


def test_patch_is_not_retried_after_504(reqmock: Mocker, monkeypatch):
    """A timed-out PATCH may have already applied, so it must not replay."""
    client = RESTClient("https://example.invalid", "key", "secret", retry_attempts=3)
    monkeypatch.setattr("alpaca.common.rest.time.sleep", lambda seconds: None)
    reqmock.patch(
        "https://example.invalid/v2/test",
        [
            {"status_code": 504, "json": {"message": "gateway timeout"}},
            {"status_code": 200, "json": {"ok": True}},
        ],
    )
    with pytest.raises(APIError):
        client.patch("/test", {"value": 1})
    assert reqmock.call_count == 1
    assert reqmock.last_request.method == "PATCH"


def test_get_is_retried_after_504(monkeypatch):
    """Read-only methods keep the 504 retry behaviour."""
    client, calls = _client_with_504_first(monkeypatch)

    client.get("/v2/clock")

    # One initial attempt plus one successful retry.
    assert calls == ["GET", "GET"]


def test_delete_is_not_retried_after_504(monkeypatch):
    """Writes are not replayed after 504, even though HTTP DELETE is idempotent."""
    client, calls = _client_with_504_first(monkeypatch)

    with pytest.raises(APIError):
        client.delete("/v2/positions/AAPL", {"qty": "1"})

    assert calls == ["DELETE"]


def test_partial_position_liquidation_is_not_retried_after_504(monkeypatch):
    """A partial close uses DELETE to submit an order, so a 504 must not replay it."""
    client = TradingClient("key", "secret")
    calls = []

    class _Response:
        status_code = 504
        text = '{"message": "gateway timeout"}'

        def raise_for_status(self):
            raise __import__("requests").HTTPError()

    def fake_request(method, url, **kwargs):
        calls.append((method, url, kwargs.get("params")))
        return _Response()

    client._session.request = fake_request
    monkeypatch.setattr("alpaca.common.rest.time.sleep", lambda seconds: None)

    with pytest.raises(APIError):
        client.close_position("AAPL", ClosePositionRequest(qty="1"))

    assert calls == [
        (
            "DELETE",
            f"{BaseURL.TRADING_PAPER.value}/v2/positions/AAPL",
            {"qty": "1"},
        )
    ]


def test_custom_retry_codes_are_preserved(monkeypatch):
    """A custom retry_exception_codes list must still drive retries."""
    client = RESTClient(
        BaseURL.TRADING_PAPER,
        "key",
        "secret",
        retry_attempts=3,
        retry_exception_codes=[503],
    )
    calls = []

    class _Response:
        def __init__(self, status):
            self.status_code = status
            self.text = '{"message": "unavailable"}'

        def raise_for_status(self):
            if self.status_code >= 400:
                raise __import__("requests").HTTPError()

        def json(self):
            return {}

    def fake_request(method, url, **kwargs):
        calls.append(method)
        return _Response(503 if len(calls) == 1 else 200)

    client._session.request = fake_request
    monkeypatch.setattr("alpaca.common.rest.time.sleep", lambda seconds: None)

    client.get("/v2/clock")
    assert calls == ["GET", "GET"]

    # An excluded code must not be retried even on an idempotent method.
    calls.clear()
    client._retry_codes = [504]

    def fake_429(method, url, **kwargs):
        calls.append(method)
        return _Response(429 if len(calls) == 1 else 200)

    client._session.request = fake_429
    with pytest.raises(APIError):
        client.get("/v2/clock")
    assert calls == ["GET"]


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
