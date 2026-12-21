import inspect
import json
from datetime import date
from typing import Any, Dict, List
from urllib.parse import parse_qs, urlparse

import pytest
import requests_mock

from alpaca.broker.client import BrokerClient
from alpaca.broker.models import StreamEvent
from alpaca.broker.requests import GetEventsRequest
from alpaca.common.enums import BaseURL
from alpaca.common.exceptions import APIError

BASE = BaseURL.BROKER_SANDBOX.value

ULID_1 = "01K66Z3M4X8Q2R7T9V1W3Y5A6B"
ULID_2 = "01K66Z3M4X8Q2R7T9V1W3Y5A6C"
ULID_3 = "01K66Z3M4X8Q2R7T9V1W3Y5A6D"


def frames(*payloads: Dict[str, Any]) -> str:
    """An SSE body in the shape Alpaca documents.

    Each event is a bare JSON ``data:`` line with the ULID inside the payload,
    with ``:heartbeat`` comments between events and no SSE ``id:`` line.
    """
    body = ":heartbeat\n\n"
    for payload in payloads:
        body += f"data: {json.dumps(payload)}\n\n:heartbeat\n\n"
    return body


# v1 streams put the ULID in ``event_ulid`` (account status also keeps a legacy
# integer ``event_id``); v2 streams put it in ``event_id`` as a string.
V1_BODY = frames(
    {"event_id": 101, "event_ulid": ULID_1, "status_to": "ACTIVE"},
    {"event_id": 102, "event_ulid": ULID_2, "status_to": "CLOSED"},
)
V2_BODY = frames(
    {"event_id": ULID_1, "event": "new"},
    {"event_id": ULID_2, "event": "fill"},
)

EVENT_ROUTES = [
    ("get_account_status_events", "/v1/events/accounts/status", V1_BODY),
    ("get_trade_events", "/v2/events/trades", V2_BODY),
    ("get_journal_events", "/v1/events/journals/status", V1_BODY),
    ("get_transfer_events", "/v1/events/transfers/status", V1_BODY),
    ("get_non_trading_activity_events", "/v1/events/nta", V1_BODY),
]


def query(reqmock, index: int = -1) -> Dict[str, List[str]]:
    return parse_qs(urlparse(reqmock.request_history[index].url).query)


# ############################## Routing ################################# #


def test_get_trade_events_uses_v2_endpoint(reqmock, client: BrokerClient):
    reqmock.get(f"{BASE}/v2/events/trades", text=V2_BODY)

    event = next(
        client.get_trade_events(
            GetEventsRequest(since=date(2024, 3, 1), until=date(2024, 3, 8))
        )
    )

    assert json.loads(event)["event_id"] == ULID_1
    assert reqmock.request_history[0].path == "/v2/events/trades"
    assert query(reqmock) == {"since": ["2024-03-01"], "until": ["2024-03-08"]}


def test_get_trade_events_does_not_use_v1(reqmock, client: BrokerClient):
    # The v1 trades endpoint returns 404, so the SDK must never request it.
    client._api_version = "v1"
    reqmock.get(f"{BASE}/v2/events/trades", text=V2_BODY)

    next(client.get_trade_events())

    assert all("/v1/events/trades" not in r.url for r in reqmock.request_history)


@pytest.mark.filterwarnings("ignore::DeprecationWarning")
@pytest.mark.parametrize("method, path, body", EVENT_ROUTES)
def test_events_methods_yield_data_by_default(reqmock, client, method, path, body):
    reqmock.get(f"{BASE}{path}", text=body)

    events = list(getattr(client, method)())

    assert [json.loads(e)["event_id"] for e in events] in ([101, 102], [ULID_1, ULID_2])
    assert reqmock.request_history[0].path == path
    assert reqmock.request_history[0].headers["Accept"] == "text/event-stream"


def test_events_stream_is_lazy(reqmock, client: BrokerClient):
    reqmock.get(f"{BASE}/v2/events/trades", text=V2_BODY)

    stream = client.get_trade_events()

    assert reqmock.call_count == 0
    next(stream)
    assert reqmock.call_count == 1


# ############################## StreamEvent cursor ################################# #


@pytest.mark.filterwarnings("ignore::DeprecationWarning")
@pytest.mark.parametrize("method, path, body", EVENT_ROUTES)
def test_include_event_id_reads_cursor_from_payload(
    reqmock, client, method, path, body
):
    reqmock.get(f"{BASE}{path}", text=body)

    events = list(getattr(client, method)(include_event_id=True))

    assert all(isinstance(event, StreamEvent) for event in events)
    assert [event.cursor for event in events] == [ULID_1, ULID_2]
    assert [event.event for event in events] == ["message", "message"]


def test_stream_event_has_no_id_attribute(reqmock, client: BrokerClient):
    # Documented frames carry no SSE id. Resuming from an ``id`` attribute would
    # silently send no cursor, so it does not exist: using it fails loudly.
    reqmock.get(f"{BASE}/v2/events/trades", text=V2_BODY)

    event = next(client.get_trade_events(include_event_id=True))

    assert "id" not in StreamEvent.model_fields
    with pytest.raises(AttributeError):
        event.id  # noqa: B018


@pytest.mark.parametrize(
    "body, cursor",
    [
        # Legacy integer event_id alone is not a cursor.
        (frames({"event_id": 101}), None),
        # Falls back to the SSE id when the payload has no ULID.
        (f'id: {ULID_3}\ndata: {{"status": "ACTIVE"}}\n\n', ULID_3),
        # Payload ULID wins over the SSE id.
        (f'id: other\ndata: {{"event_ulid": "{ULID_1}"}}\n\n', ULID_1),
        # Non-JSON data falls back to the SSE id.
        (f"id: {ULID_2}\ndata: not json\n\n", ULID_2),
        (frames({"status": "ACTIVE"}), None),
    ],
)
def test_include_event_id_cursor_fallbacks(reqmock, client, body, cursor):
    reqmock.get(f"{BASE}/v1/events/accounts/status", text=body)

    event = next(client.get_account_status_events(include_event_id=True))

    assert event.cursor == cursor


def test_resume_replays_from_requested_cursor(reqmock, client: BrokerClient):
    # The server returns events from the cursor onwards. A restarted stream can
    # deliver events again, so the cursor event itself is served once more.
    reqmock.get(
        f"{BASE}/v2/events/trades",
        [
            {"text": V2_BODY},
            {
                "text": frames(
                    {"event_id": ULID_2, "event": "fill"},
                    {"event_id": ULID_3, "event": "canceled"},
                )
            },
        ],
    )

    first = list(client.get_trade_events(include_event_id=True))
    cursor = first[-1].cursor
    seen = {event.cursor for event in first}

    resumed = list(
        client.get_trade_events(
            GetEventsRequest(since_ulid=cursor), include_event_id=True
        )
    )

    assert query(reqmock) == {"since_id": [ULID_2]}
    assert all(event.cursor >= cursor for event in resumed)
    assert [e.cursor for e in resumed if e.cursor not in seen] == [ULID_3]


# ############################## Cursor params ################################# #


def test_v2_events_rename_ulid_cursor_params(reqmock, client: BrokerClient):
    reqmock.get(f"{BASE}/v2/events/trades", text=V2_BODY)

    next(
        client.get_trade_events(GetEventsRequest(since_ulid=ULID_1, until_ulid=ULID_2))
    )

    assert query(reqmock) == {"since_id": [ULID_1], "until_id": [ULID_2]}


def test_v1_events_keep_ulid_cursor_params(reqmock, client: BrokerClient):
    reqmock.get(f"{BASE}/v1/events/accounts/status", text=V1_BODY)

    next(client.get_account_status_events(GetEventsRequest(since_ulid=ULID_1)))

    assert query(reqmock) == {"since_ulid": [ULID_1]}


@pytest.mark.filterwarnings("ignore::DeprecationWarning")
@pytest.mark.parametrize(
    "fields, match",
    [
        ({"since_id": 5}, "since_id.*not supported by v2"),
        ({"until_id": 5}, "until_id.*not supported by v2"),
        ({"since_id": 5, "since_ulid": ULID_1}, "since_id.*not supported by v2"),
        ({"since": date(2024, 3, 1), "since_ulid": ULID_1}, "since and since_ulid"),
        ({"until": date(2024, 3, 8), "until_ulid": ULID_2}, "until and until_ulid"),
    ],
)
def test_trade_events_reject_filters_v2_cannot_accept(reqmock, client, fields, match):
    reqmock.get(f"{BASE}/v2/events/trades", text=V2_BODY)

    with pytest.raises(ValueError, match=match):
        next(client.get_trade_events(GetEventsRequest(**fields)))

    assert reqmock.call_count == 0


@pytest.mark.filterwarnings("ignore::DeprecationWarning")
def test_opt_in_v2_journals_reject_integer_ids(reqmock, client: BrokerClient):
    reqmock.get(f"{BASE}/v2/events/journals/status", text=V2_BODY)

    with pytest.raises(ValueError, match="since_id"):
        next(client.get_journal_events(GetEventsRequest(since_id=5), api_version="v2"))

    assert reqmock.call_count == 0


# ############################## Backward compatibility ################################# #

# Every filter shape a caller could send before include_event_id/api_version existed.
LEGACY_FILTERS = {
    "none": {},
    "dates": {"since": date(2024, 3, 1), "until": date(2024, 3, 8)},
    "ulid": {"since_ulid": ULID_1},
    "until_ulid": {"until_ulid": ULID_1},
    "int_id": {"since_id": 5},
    "int_until": {"until_id": 9},
    "int+ulid": {"since_id": 5, "since_ulid": ULID_1},
    "date+ulid": {"since": date(2024, 3, 1), "since_ulid": ULID_1},
    "id": {"id": "abc"},
}
# What the SDK sent for each shape before: the filter fields, unchanged.
LEGACY_QUERIES = {
    "none": {},
    "dates": {"since": ["2024-03-01"], "until": ["2024-03-08"]},
    "ulid": {"since_ulid": [ULID_1]},
    "until_ulid": {"until_ulid": [ULID_1]},
    "int_id": {"since_id": ["5"]},
    "int_until": {"until_id": ["9"]},
    "int+ulid": {"since_id": ["5"], "since_ulid": [ULID_1]},
    "date+ulid": {"since": ["2024-03-01"], "since_ulid": [ULID_1]},
    "id": {"id": ["abc"]},
}
LEGACY_PATHS = {
    "get_account_status_events": "events/accounts/status",
    "get_trade_events": "events/trades",
    "get_journal_events": "events/journals/status",
    "get_transfer_events": "events/transfers/status",
    "get_non_trading_activity_events": "events/nta",
}


@pytest.mark.filterwarnings("ignore::DeprecationWarning")
@pytest.mark.parametrize("version", ["v2", "v2beta1"])
@pytest.mark.parametrize("method", list(LEGACY_PATHS))
@pytest.mark.parametrize("shape", list(LEGACY_FILTERS))
def test_non_v1_clients_send_legacy_requests_unchanged(
    reqmock, client, version, method, shape
):
    # A client built with api_version="v2"/"v2beta1" reached these endpoints
    # before this change. Without the new options, it sends the same URL and
    # query as before: no renaming, no validation.
    client._api_version = version
    reqmock.get(requests_mock.ANY, text=V2_BODY)

    filter = (
        GetEventsRequest(**LEGACY_FILTERS[shape]) if LEGACY_FILTERS[shape] else None
    )
    next(getattr(client, method)(filter))

    assert reqmock.request_history[0].path == f"/{version}/{LEGACY_PATHS[method]}"
    assert query(reqmock) == LEGACY_QUERIES[shape]


@pytest.mark.filterwarnings("ignore::DeprecationWarning")
@pytest.mark.parametrize("version", ["v2", "v2beta1"])
@pytest.mark.parametrize("method", list(LEGACY_PATHS))
@pytest.mark.parametrize("status", [401, 404, 422])
def test_non_v1_clients_keep_ending_silently_on_errors(
    reqmock, client, version, method, status
):
    client._api_version = version
    reqmock.get(requests_mock.ANY, status_code=status, json={"message": "error"})

    assert list(getattr(client, method)()) == []


@pytest.mark.parametrize("version", ["v2", "v2beta1"])
def test_non_v1_clients_get_strict_trades_with_include_event_id(
    reqmock, client, version
):
    client._api_version = version
    reqmock.get(f"{BASE}/{version}/events/trades", text=V2_BODY)

    event = next(
        client.get_trade_events(
            GetEventsRequest(since_ulid=ULID_1), include_event_id=True
        )
    )

    assert event.cursor == ULID_1
    assert query(reqmock) == {"since_id": [ULID_1]}

    with pytest.raises(ValueError, match="since_id"):
        next(
            client.get_trade_events(GetEventsRequest(since_id=5), include_event_id=True)
        )


# ############################## Journal version ################################# #


def test_journal_events_default_to_client_api_version(reqmock, client):
    reqmock.get(f"{BASE}/v1/events/journals/status", text=V1_BODY)

    next(client.get_journal_events())

    assert reqmock.request_history[0].path == "/v1/events/journals/status"


@pytest.mark.parametrize("version", ["v2", "v2beta1"])
def test_journal_events_opt_in_to_v2(reqmock, client: BrokerClient, version):
    reqmock.get(f"{BASE}/{version}/events/journals/status", text=V2_BODY)

    event = next(
        client.get_journal_events(
            GetEventsRequest(since_ulid=ULID_1),
            include_event_id=True,
            api_version=version,
        )
    )

    assert event.cursor == ULID_1
    assert reqmock.request_history[0].path == f"/{version}/events/journals/status"
    # v2beta1 is the original name of the v2 endpoint and takes the same params.
    assert query(reqmock) == {"since_id": [ULID_1]}


@pytest.mark.parametrize("version", ["V2", "v3", "2", ""])
def test_journal_events_reject_unknown_api_version(reqmock, client, version):
    with pytest.raises(ValueError, match="api_version"):
        next(client.get_journal_events(api_version=version))

    assert reqmock.call_count == 0


# ############################## Errors ################################# #


ERROR = {"status_code": 422, "json": {"code": 42210000, "message": "invalid since"}}


@pytest.mark.parametrize(
    "call",
    [
        lambda c: c.get_trade_events(),
        lambda c: c.get_account_status_events(include_event_id=True),
        lambda c: c.get_journal_events(api_version="v2"),
    ],
    ids=["trades", "include_event_id", "explicit_api_version"],
)
def test_strict_paths_raise_api_error(reqmock, client: BrokerClient, call):
    reqmock.get(requests_mock.ANY, **ERROR)

    with pytest.raises(APIError) as error:
        next(call(client))

    assert error.value.status_code == 422
    assert error.value.code == 42210000


@pytest.mark.filterwarnings("ignore::DeprecationWarning")
@pytest.mark.parametrize(
    "method", [m for m, _, _ in EVENT_ROUTES if m != "get_trade_events"]
)
def test_legacy_calls_keep_ending_silently_on_errors(reqmock, client, method):
    # Backward compatibility: these calls ended the stream on an error before
    # this change, and still do. Opt in with include_event_id to get APIError.
    reqmock.get(requests_mock.ANY, **ERROR)

    assert list(getattr(client, method)()) == []


# ############################## Signatures ################################# #


@pytest.mark.filterwarnings("ignore::DeprecationWarning")
@pytest.mark.parametrize("method, _path, _body", EVENT_ROUTES)
def test_events_methods_remain_generator_functions(method, _path, _body):
    assert inspect.isgeneratorfunction(inspect.unwrap(getattr(BrokerClient, method)))


@pytest.mark.filterwarnings("ignore::DeprecationWarning")
@pytest.mark.parametrize("method, path, body", EVENT_ROUTES)
def test_events_methods_accept_filter_positionally(reqmock, client, method, path, body):
    reqmock.get(f"{BASE}{path}", text=body)

    next(getattr(client, method)(GetEventsRequest(since=date(2024, 3, 1))))

    assert query(reqmock) == {"since": ["2024-03-01"]}


@pytest.mark.parametrize("method, _path, _body", EVENT_ROUTES)
def test_events_new_params_are_keyword_only(method, _path, _body):
    params = inspect.signature(getattr(BrokerClient, method)).parameters

    assert params["include_event_id"].kind is inspect.Parameter.KEYWORD_ONLY
    assert params["include_event_id"].default is False
