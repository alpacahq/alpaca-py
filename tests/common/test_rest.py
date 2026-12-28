import re
import platform

import pytest
from requests_mock import Mocker

from alpaca import __version__
from alpaca.common.constants import DEFAULT_RETRY_ATTEMPTS, DEFAULT_RETRY_WAIT_SECONDS
from alpaca.common.enums import BaseURL
from alpaca.common.exceptions import APIError
from alpaca.common.rest import RESTClient, _get_marketdata_entries
from alpaca.common.utils import get_default_user_agent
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
    "base_url",
    [
        "https://paper-api.alpaca.markets/",
        "https://paper-api.alpaca.markets///",
    ],
)
def test_request_strips_trailing_slash_from_url_override(
    reqmock: Mocker, base_url: str
):
    client = TradingClient("key", "secret", url_override=base_url)
    reqmock.get(
        "https://paper-api.alpaca.markets/v2/clock",
        json={
            "timestamp": "2022-04-28T14:07:04.451420928-04:00",
            "is_open": True,
            "next_open": "2022-04-29T09:30:00-04:00",
            "next_close": "2022-04-28T16:00:00-04:00",
        },
    )

    clock = client.get_clock()

    assert reqmock.called_once
    assert reqmock.last_request.url == "https://paper-api.alpaca.markets/v2/clock"
    assert clock.is_open


def test_request_strips_trailing_slash_from_base_url_override(reqmock: Mocker):
    client = RESTClient(BaseURL.TRADING_PAPER, "key", "secret")
    reqmock.get("https://custom.alpaca.markets/v2/clock", json={"is_open": True})

    result = client.get("/clock", base_url="https://custom.alpaca.markets/")

    assert reqmock.called_once
    assert reqmock.last_request.url == "https://custom.alpaca.markets/v2/clock"
    assert result == {"is_open": True}


@pytest.mark.parametrize("bad_response", [None, [], ["bars"], "bars", 123])
@pytest.mark.parametrize("no_sub_key", [False, True])
def test_get_marketdata_entries_rejects_non_dict_response(
    bad_response, no_sub_key: bool
):
    with pytest.raises(ValueError, match="Expected dict response"):
        _get_marketdata_entries(bad_response, no_sub_key)


@pytest.mark.parametrize("no_sub_key", [False, True])
def test_get_marketdata_empty_204_raises_value_error(reqmock: Mocker, no_sub_key: bool):
    client = RESTClient(BaseURL.DATA, "key", "secret")
    reqmock.get(f"{BaseURL.DATA.value}/v2/stocks/bars", status_code=204, text="")

    with pytest.raises(ValueError, match="Expected dict response"):
        client._get_marketdata(path="/stocks/bars", params={}, no_sub_key=no_sub_key)
