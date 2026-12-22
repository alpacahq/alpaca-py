import inspect
import json
from datetime import date
from typing import Any, Dict, List
from urllib.parse import parse_qs, urlparse

import pytest

from alpaca.broker.client import BrokerClient
from alpaca.broker.models import StreamEvent
from alpaca.broker.requests import GetEventsRequest
from alpaca.common.enums import BaseURL
from alpaca.common.exceptions import APIError

BASE = BaseURL.BROKER_SANDBOX.value

ULID_1 = "01K66Z3M4X8Q2R7T9V1W3Y5A6B"
ULID_2 = "01K66Z3M4X8Q2R7T9V1W3Y5A6C"
ULID_3 = "01K66Z3M4X8Q2R7T9V1W3Y5A6D"

FUNDING_PATH = "/v2/events/funding/status"
ACTIVITIES_PATH = "/v2beta1/events/activities"


def frames(*payloads: Dict[str, Any]) -> str:
    """An SSE body in the documented shape: bare JSON ``data:`` lines with
    ``:heartbeat`` comments between events and no SSE ``id:`` line."""
    body = ":heartbeat\n\n"
    for payload in payloads:
        body += f"data: {json.dumps(payload)}\n\n:heartbeat\n\n"
    return body


# Shapes follow StatusFundingEvent and ActivityEventV2 in the Broker API spec.
FUNDING_BODY = frames(
    {
        "event_id": ULID_1,
        "at": "2025-01-21T21:04:25.000000Z",
        "account_id": "8f8c8cee-2591-4f83-be12-82c659b5e748",
        "correspondent": "LPCA",
        "entity_id": "1b44a2a6-1b0c-4c29-8a8a-6a0f7b2a3c4d",
        "entity_type": "transfer",
        "status_from": "QUEUED",
        "status_to": "SUBMITTED",
    },
    {
        "event_id": ULID_2,
        "at": "2025-01-21T21:05:25.000000Z",
        "account_id": "8f8c8cee-2591-4f83-be12-82c659b5e748",
        "correspondent": "LPCA",
        "entity_id": "1b44a2a6-1b0c-4c29-8a8a-6a0f7b2a3c4d",
        "entity_type": "transfer",
        "status_from": "SUBMITTED",
        "status_to": "COMPLETE",
    },
)
ACTIVITIES_BODY = frames(
    {
        "event_id": ULID_1,
        "account_id": "8f8c8cee-2591-4f83-be12-82c659b5e748",
        "at": "2025-01-21T21:04:25.000000Z",
        "activity_type": "FEE",
        "executed_at": "2025-01-21T21:04:25.000000Z",
        "status": "executed",
        "settle_date": "2025-01-22",
        "currency": "USD",
        "ref_id": "4f3c1d2e-0000-4000-8000-000000000001",
        "details": {"net_amount": "-1.00"},
    },
    {
        "event_id": ULID_2,
        "account_id": "8f8c8cee-2591-4f83-be12-82c659b5e748",
        "at": "2025-01-21T21:05:25.000000Z",
        "activity_type": "FILL",
        "executed_at": "2025-01-21T21:05:25.000000Z",
        "status": "executed",
        "settle_date": "2025-01-22",
        "currency": "USD",
        "ref_id": "4f3c1d2e-0000-4000-8000-000000000002",
        "details": {"symbol": "AAPL", "qty": "1"},
    },
)

ROUTES = [
    pytest.param("get_funding_status_events", FUNDING_PATH, FUNDING_BODY, id="funding"),
    pytest.param(
        "get_activity_events", ACTIVITIES_PATH, ACTIVITIES_BODY, id="activities"
    ),
]


def query(reqmock, index: int = -1) -> Dict[str, List[str]]:
    return parse_qs(urlparse(reqmock.request_history[index].url).query)


@pytest.mark.parametrize("method,path,body", ROUTES)
def test_routes_to_fixed_endpoint(reqmock, client: BrokerClient, method, path, body):
    reqmock.get(BASE + path, text=body)

    events = list(getattr(client, method)())

    assert reqmock.call_count == 1
    assert urlparse(reqmock.last_request.url).path == path
    assert query(reqmock) == {}
    assert [json.loads(e)["event_id"] for e in events] == [ULID_1, ULID_2]
    assert reqmock.last_request.headers["Accept"] == "text/event-stream"


@pytest.mark.parametrize("version", ["v1", "v2", "v2beta1"])
@pytest.mark.parametrize("method,path,body", ROUTES)
def test_path_ignores_client_api_version(reqmock, version, method, path, body):
    client = BrokerClient("key-id", "secret-key", sandbox=True, api_version=version)
    reqmock.get(BASE + path, text=body)

    list(getattr(client, method)())

    assert urlparse(reqmock.last_request.url).path == path


@pytest.mark.parametrize("method,path,body", ROUTES)
def test_yields_stream_events_with_cursor(
    reqmock, client: BrokerClient, method, path, body
):
    reqmock.get(BASE + path, text=body)

    events = list(getattr(client, method)(include_event_id=True))

    assert all(isinstance(e, StreamEvent) for e in events)
    assert [e.cursor for e in events] == [ULID_1, ULID_2]
    assert [e.event for e in events] == ["message", "message"]
    assert [json.loads(e.data)["event_id"] for e in events] == [ULID_1, ULID_2]


@pytest.mark.parametrize("method,path,body", ROUTES)
def test_renames_ulid_bounds_to_id(reqmock, client: BrokerClient, method, path, body):
    reqmock.get(BASE + path, text=body)

    list(
        getattr(client, method)(GetEventsRequest(since_ulid=ULID_1, until_ulid=ULID_3))
    )

    assert query(reqmock) == {"since_id": [ULID_1], "until_id": [ULID_3]}


@pytest.mark.parametrize("method,path,body", ROUTES)
def test_sends_dates_unchanged(reqmock, client: BrokerClient, method, path, body):
    reqmock.get(BASE + path, text=body)

    list(
        getattr(client, method)(
            GetEventsRequest(since=date(2025, 1, 1), until="2025-01-31")
        )
    )

    assert query(reqmock) == {"since": ["2025-01-01"], "until": ["2025-01-31"]}


def test_activities_accept_rfc3339_since(reqmock, client: BrokerClient):
    reqmock.get(BASE + ACTIVITIES_PATH, text=ACTIVITIES_BODY)

    list(client.get_activity_events(GetEventsRequest(since="2025-01-21T21:00:00Z")))

    assert query(reqmock) == {"since": ["2025-01-21T21:00:00Z"]}


@pytest.mark.parametrize("method,path,body", ROUTES)
def test_resume_from_last_cursor(reqmock, client: BrokerClient, method, path, body):
    resumed = frames({"event_id": ULID_3})
    reqmock.get(BASE + path, [{"text": body}, {"text": resumed}])

    first = list(getattr(client, method)(include_event_id=True))
    cursor = first[-1].cursor
    second = list(
        getattr(client, method)(
            GetEventsRequest(since_ulid=cursor), include_event_id=True
        )
    )

    assert query(reqmock, 1) == {"since_id": [ULID_2]}
    assert [e.cursor for e in second] == [ULID_3]


@pytest.mark.filterwarnings("ignore::DeprecationWarning")
@pytest.mark.parametrize(
    "filter_kwargs,message",
    [
        ({"since_id": 1}, "since_id"),
        ({"until_id": 1}, "until_id"),
        ({"since": "2025-01-01", "since_ulid": ULID_1}, "since and since_ulid"),
        ({"until": "2025-01-01", "until_ulid": ULID_1}, "until and until_ulid"),
    ],
)
@pytest.mark.parametrize("method,path,body", ROUTES)
def test_rejects_unsupported_bounds(
    reqmock, client: BrokerClient, method, path, body, filter_kwargs, message
):
    reqmock.get(BASE + path, text=body)
    request = GetEventsRequest(**filter_kwargs)

    with pytest.raises(ValueError, match=message):
        list(getattr(client, method)(request))

    assert reqmock.call_count == 0


@pytest.mark.parametrize("include_event_id", [False, True])
@pytest.mark.parametrize("method,path,body", ROUTES)
def test_raises_api_error_by_default(
    reqmock, client: BrokerClient, method, path, body, include_event_id
):
    reqmock.get(
        BASE + path,
        status_code=422,
        text=json.dumps({"code": 42210000, "message": "invalid since_id"}),
    )

    with pytest.raises(APIError) as error:
        list(getattr(client, method)(include_event_id=include_event_id))

    assert error.value.status_code == 422
    assert error.value.code == 42210000


@pytest.mark.parametrize("method,path,body", ROUTES)
def test_signature(method, path, body):
    impl = getattr(BrokerClient, method)
    assert inspect.isgeneratorfunction(impl)
    params = inspect.signature(impl).parameters
    assert list(params) == ["self", "filter", "include_event_id"]
    assert params["filter"].default is None
    assert params["include_event_id"].kind is inspect.Parameter.KEYWORD_ONLY
    assert params["include_event_id"].default is False


def test_transfer_events_deprecation_names_replacement(reqmock, client: BrokerClient):
    reqmock.get(BASE + "/v1/events/transfers/status", text=frames())

    with pytest.warns(DeprecationWarning, match="get_funding_status_events"):
        list(client.get_transfer_events())
