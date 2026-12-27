import re
import platform

import pytest
from requests_mock import Mocker

from alpaca import __version__
from alpaca.common.constants import DEFAULT_RETRY_ATTEMPTS, DEFAULT_RETRY_WAIT_SECONDS
from alpaca.common.enums import BaseURL
from alpaca.common.exceptions import APIError
from alpaca.common.rest import RESTClient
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


def test_iter_marketdata_pages_counts_dict_entries_as_single_items(reqmock: Mocker):
    client = RESTClient(BaseURL.DATA, "key", "secret", api_version="v1beta1")
    snapshot = {
        "greeks": {"delta": 0.5},
        "impliedVolatility": 0.3,
        "latestQuote": {"ap": 1.1},
        "latestTrade": {"p": 1.0},
    }
    pages = [
        {"snapshots": {"OPT1": snapshot, "OPT2": snapshot}, "next_page_token": "p1"},
        {"snapshots": {"OPT3": snapshot, "OPT4": snapshot}, "next_page_token": "p2"},
        {"snapshots": {"OPT5": snapshot}, "next_page_token": "p3"},
        {"snapshots": {"OPT6": snapshot}, "next_page_token": None},
    ]
    seen = []

    def callback(request, context):
        seen.append(dict(request.qs))
        token = request.qs.get("page_token", [None])[0]
        index = 0 if token is None else int(token[1:])
        return pages[index]

    reqmock.get(f"{BaseURL.DATA.value}/v1beta1/options/snapshots", json=callback)

    result = client._get_marketdata(
        path="/options/snapshots",
        params={"limit": 5},
        page_limit=1000,
        page_size=1000,
    )

    assert list(result.keys()) == ["OPT1", "OPT2", "OPT3", "OPT4", "OPT5"]
    assert [qs["limit"][0] for qs in seen] == ["5", "3", "1"]
    assert reqmock.call_count == 3


def test_iter_marketdata_pages_caps_request_limit_by_page_size(reqmock: Mocker):
    client = RESTClient(BaseURL.DATA, "key", "secret", api_version="v2")
    pages = [
        {"bars": {"AAPL": [{"c": 1}] * 4}, "next_page_token": "p1"},
        {"bars": {"AAPL": [{"c": 2}] * 4}, "next_page_token": "p2"},
        {"bars": {"AAPL": [{"c": 3}] * 2}, "next_page_token": "p3"},
        {"bars": {"AAPL": [{"c": 4}] * 2}, "next_page_token": None},
    ]
    seen = []

    def callback(request, context):
        seen.append(dict(request.qs))
        token = request.qs.get("page_token", [None])[0]
        index = 0 if token is None else int(token[1:])
        return pages[index]

    reqmock.get(f"{BaseURL.DATA.value}/v2/stocks/bars", json=callback)

    result = client._get_marketdata(
        path="/stocks/bars",
        params={"symbols": "AAPL", "limit": 10},
        page_limit=10_000,
        page_size=4,
    )

    assert len(result["AAPL"]) == 10
    assert [qs["limit"][0] for qs in seen] == ["4", "4", "2"]
    assert reqmock.call_count == 3


def test_iter_marketdata_pages_caps_request_limit_by_page_limit(reqmock: Mocker):
    client = RESTClient(BaseURL.DATA, "key", "secret", api_version="v2")
    pages = [
        {"bars": {"AAPL": [{"c": 1}] * 3}, "next_page_token": "p1"},
        {"bars": {"AAPL": [{"c": 2}] * 2}, "next_page_token": "p2"},
    ]
    seen = []

    def callback(request, context):
        seen.append(dict(request.qs))
        token = request.qs.get("page_token", [None])[0]
        index = 0 if token is None else int(token[1:])
        return pages[index]

    reqmock.get(f"{BaseURL.DATA.value}/v2/stocks/bars", json=callback)

    result = client._get_marketdata(
        path="/stocks/bars",
        params={"symbols": "AAPL", "limit": 5},
        page_limit=3,
        page_size=10_000,
    )

    assert len(result["AAPL"]) == 5
    assert [qs["limit"][0] for qs in seen] == ["3", "2"]
    assert reqmock.call_count == 2


@pytest.mark.parametrize(
    "initial_params",
    [
        {"symbols": "AAPL", "limit": 5},
        {"symbols": "AAPL"},
    ],
)
def test_iter_marketdata_pages_does_not_mutate_caller_params(
    reqmock: Mocker, initial_params
):
    client = RESTClient(BaseURL.DATA, "key", "secret", api_version="v2")
    reqmock.get(
        f"{BaseURL.DATA.value}/v2/stocks/bars",
        [
            {"json": {"bars": {"AAPL": [{"c": 1}, {"c": 2}]}, "next_page_token": "p1"}},
            {"json": {"bars": {"AAPL": [{"c": 3}]}, "next_page_token": None}},
        ],
    )

    params = dict(initial_params)
    pages = list(
        client._iter_marketdata_pages(
            path="/stocks/bars",
            params=params,
            page_limit=10_000,
            page_size=10_000,
        )
    )

    assert len(pages) == 2
    assert params == initial_params
