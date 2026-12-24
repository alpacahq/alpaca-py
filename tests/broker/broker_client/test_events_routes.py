import inspect
import json
import warnings
from contextlib import closing
from datetime import date
from typing import Any, Dict, List
from urllib.parse import parse_qs, urlparse

import pytest
import requests
import requests_mock

from alpaca.broker.client import BrokerClient, _EventStreamWatcher
from alpaca.broker.models import StreamEvent
from alpaca.broker.requests import GetEventsRequest
from alpaca.common.enums import BaseURL
from alpaca.common.exceptions import APIError, EventStreamError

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
    ("get_trade_events", "/v1/events/trades", V1_BODY),
    ("get_journal_events", "/v1/events/journals/status", V1_BODY),
    ("get_transfer_events", "/v1/events/transfers/status", V1_BODY),
    ("get_non_trading_activity_events", "/v1/events/nta", V1_BODY),
]


def query(reqmock, index: int = -1) -> Dict[str, List[str]]:
    return parse_qs(urlparse(reqmock.request_history[index].url).query)


# ############################## Routing ################################# #


def test_get_trade_events_opts_in_to_v2(reqmock, client: BrokerClient):
    reqmock.get(f"{BASE}/v2/events/trades", text=V2_BODY)

    event = next(
        client.get_trade_events(
            GetEventsRequest(since=date(2024, 3, 1), until=date(2024, 3, 8)),
            api_version="v2",
        )
    )

    assert json.loads(event)["event_id"] == ULID_1
    assert reqmock.request_history[0].path == "/v2/events/trades"
    assert query(reqmock) == {"since": ["2024-03-01"], "until": ["2024-03-08"]}


def test_get_trade_events_on_v1_warns_and_keeps_v1_request(reqmock, client):
    # The default stays on the client's version, so nothing moves to a stream
    # with a different schema and no end without the caller choosing it.
    reqmock.get(f"{BASE}/v1/events/trades", status_code=404, json={"code": 40410000})

    with pytest.warns(FutureWarning, match=r"api_version='v2'"):
        events = list(client.get_trade_events(GetEventsRequest(since_ulid=ULID_1)))

    assert events == []
    assert reqmock.request_history[0].path == "/v1/events/trades"
    assert query(reqmock) == {"since_ulid": [ULID_1]}


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_get_trade_events_warns_for_explicit_v1_only(reqmock, client, version):
    reqmock.get(requests_mock.ANY, text=V2_BODY)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        next(client.get_trade_events(api_version=version))

    future = [w for w in caught if issubclass(w.category, FutureWarning)]
    assert len(future) == (1 if version == "v1" else 0)


def test_get_trade_events_v2_client_does_not_warn(reqmock, client: BrokerClient):
    client._api_version = "v2"
    reqmock.get(f"{BASE}/v2/events/trades", text=V2_BODY)

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        next(client.get_trade_events())


@pytest.mark.parametrize("version", ["v2beta1", "V2", "v3", "2", ""])
def test_trade_events_reject_unknown_api_version(reqmock, client, version):
    with pytest.raises(ValueError, match="api_version"):
        next(client.get_trade_events(api_version=version))

    assert reqmock.call_count == 0


@pytest.mark.filterwarnings("ignore::DeprecationWarning", "ignore::FutureWarning")
@pytest.mark.parametrize("method, path, body", EVENT_ROUTES)
def test_events_methods_yield_data_by_default(reqmock, client, method, path, body):
    reqmock.get(f"{BASE}{path}", text=body)

    events = list(getattr(client, method)())

    assert [json.loads(e)["event_id"] for e in events] in ([101, 102], [ULID_1, ULID_2])
    assert reqmock.request_history[0].path == path
    assert reqmock.request_history[0].headers["Accept"] == "text/event-stream"


def test_events_stream_is_lazy(reqmock, client: BrokerClient):
    reqmock.get(f"{BASE}/v2/events/trades", text=V2_BODY)

    stream = client.get_trade_events(api_version="v2")

    assert reqmock.call_count == 0
    next(stream)
    assert reqmock.call_count == 1


# ############################## StreamEvent cursor ################################# #


@pytest.mark.filterwarnings("ignore::DeprecationWarning", "ignore::FutureWarning")
@pytest.mark.parametrize("method, path, body", EVENT_ROUTES)
def test_include_event_id_reads_cursor_from_payload(
    reqmock, client, method, path, body
):
    reqmock.get(f"{BASE}{path}", text=body)

    events = list(getattr(client, method)(include_event_id=True))

    assert all(isinstance(event, StreamEvent) for event in events)
    assert [event.cursor for event in events] == [ULID_1, ULID_2]


def test_stream_event_has_no_id_attribute(reqmock, client: BrokerClient):
    # Documented frames carry no SSE id. Resuming from an ``id`` attribute would
    # silently send no cursor, so it does not exist: using it fails loudly.
    reqmock.get(f"{BASE}/v2/events/trades", text=V2_BODY)

    event = next(client.get_trade_events(include_event_id=True, api_version="v2"))

    assert "id" not in StreamEvent.model_fields
    with pytest.raises(AttributeError):
        event.id  # noqa: B018


def test_cursor_ignores_sse_id(reqmock, client: BrokerClient):
    # The events service never sends an SSE id; if one shows up, the payload
    # ULID is still the cursor.
    reqmock.get(
        f"{BASE}/v1/events/accounts/status",
        text=f'id: other\ndata: {{"event_ulid": "{ULID_1}"}}\n\n',
    )

    event = next(client.get_account_status_events(include_event_id=True))

    assert event.cursor == ULID_1


@pytest.mark.parametrize(
    "body",
    [
        # Legacy integer event_id alone is not a cursor.
        pytest.param(frames({"event_id": 101}), id="integer-event-id"),
        pytest.param(frames({"status": "ACTIVE"}), id="no-ulid"),
        pytest.param(frames({"event_ulid": ""}), id="empty-ulid"),
        pytest.param("data: not json\n\n", id="not-json"),
        pytest.param("data: [1, 2]\n\n", id="not-an-object"),
        # An SSE id is not used as a fallback.
        pytest.param(f'id: {ULID_3}\ndata: {{"status": "ACTIVE"}}\n\n', id="sse-id"),
    ],
)
def test_event_without_ulid_raises(reqmock, client: BrokerClient, body):
    reqmock.get(f"{BASE}/v1/events/accounts/status", text=body)

    events = client.get_account_status_events(include_event_id=True)

    with pytest.raises(ValueError, match="without a ULID"):
        next(events)


def test_event_without_ulid_closes_response(reqmock, client: BrokerClient, monkeypatch):
    reqmock.get(f"{BASE}/v2/events/trades", text=frames({"event": "new"}))
    closed = []
    original_close = requests.Response.close

    def close(self):
        closed.append(self.url)
        original_close(self)

    monkeypatch.setattr(requests.Response, "close", close)

    with pytest.raises(ValueError):
        next(client.get_trade_events(include_event_id=True, api_version="v2"))

    assert closed == [f"{BASE}/v2/events/trades"]


def test_event_without_ulid_still_yields_raw_data_by_default(
    reqmock, client: BrokerClient
):
    # Without include_event_id the payload is not parsed, so nothing is checked.
    reqmock.get(f"{BASE}/v1/events/accounts/status", text="data: not json\n\n")

    assert list(client.get_account_status_events()) == ["not json"]


def test_stream_event_requires_cursor():
    with pytest.raises(ValueError):
        StreamEvent(data="{}")  # type: ignore[call-arg]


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

    first = list(client.get_trade_events(include_event_id=True, api_version="v2"))
    cursor = first[-1].cursor
    seen = {event.cursor for event in first}

    resumed = list(
        client.get_trade_events(
            GetEventsRequest(since_ulid=cursor),
            include_event_id=True,
            api_version="v2",
        )
    )

    assert query(reqmock) == {"since_id": [ULID_2]}
    assert all(event.cursor >= cursor for event in resumed)
    assert [e.cursor for e in resumed if e.cursor not in seen] == [ULID_3]


# ############################## Cursor params ################################# #


def test_v2_events_rename_ulid_cursor_params(reqmock, client: BrokerClient):
    reqmock.get(f"{BASE}/v2/events/trades", text=V2_BODY)

    next(
        client.get_trade_events(
            GetEventsRequest(since_ulid=ULID_1, until_ulid=ULID_2), api_version="v2"
        )
    )

    assert query(reqmock) == {"since_id": [ULID_1], "until_id": [ULID_2]}


def test_v1_opt_in_sends_end_bound_without_start_bound(reqmock, client):
    # v1 takes since_ulid/until_ulid as they are, and its own error for a missing
    # start bound names since_ulid, so the v2-only check does not apply.
    reqmock.get(f"{BASE}/v1/events/accounts/status", text=V1_BODY)

    next(
        client.get_account_status_events(
            GetEventsRequest(until_ulid=ULID_2), include_event_id=True
        )
    )

    assert query(reqmock) == {"until_ulid": [ULID_2]}


def test_v1_events_keep_ulid_cursor_params(reqmock, client: BrokerClient):
    reqmock.get(f"{BASE}/v1/events/accounts/status", text=V1_BODY)

    next(client.get_account_status_events(GetEventsRequest(since_ulid=ULID_1)))

    assert query(reqmock) == {"since_ulid": [ULID_1]}


@pytest.mark.filterwarnings("ignore::DeprecationWarning", "ignore::FutureWarning")
@pytest.mark.parametrize(
    "fields, match",
    [
        ({"since_id": 5}, "since_id.*not supported by v2"),
        ({"until_id": 5}, "until_id.*not supported by v2"),
        ({"since_id": 5, "since_ulid": ULID_1}, "since_id.*not supported by v2"),
        ({"since": date(2024, 3, 1), "since_ulid": ULID_1}, "since and since_ulid"),
        ({"until": date(2024, 3, 8)}, "until requires since"),
        ({"until_ulid": ULID_2}, "until_ulid requires since_ulid"),
        (
            {"since": date(2024, 3, 1), "until_ulid": ULID_2},
            "until_ulid requires since_ulid",
        ),
        ({"since_ulid": ULID_1, "until": date(2024, 3, 8)}, "until requires since"),
        ({"until": date(2024, 3, 8), "until_ulid": ULID_2}, "until and until_ulid"),
        ({"id": ULID_1}, "id is not supported by v2"),
        ({"since": ""}, "since cannot be blank"),
        ({"since": date(2024, 3, 1), "until": " "}, "until cannot be blank"),
        ({"since_ulid": ""}, "since_ulid cannot be blank"),
        ({"since_ulid": ULID_1, "until_ulid": ""}, "until_ulid cannot be blank"),
    ],
)
def test_trade_events_reject_filters_v2_cannot_accept(reqmock, client, fields, match):
    reqmock.get(f"{BASE}/v2/events/trades", text=V2_BODY)

    with pytest.raises(ValueError, match=match):
        next(client.get_trade_events(GetEventsRequest(**fields), api_version="v2"))

    assert reqmock.call_count == 0


@pytest.mark.filterwarnings("ignore::DeprecationWarning", "ignore::FutureWarning")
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


@pytest.mark.filterwarnings("ignore::DeprecationWarning", "ignore::FutureWarning")
@pytest.mark.parametrize("version", ["v1", "v2", "v2beta1"])
@pytest.mark.parametrize("method", list(LEGACY_PATHS))
@pytest.mark.parametrize("shape", list(LEGACY_FILTERS))
def test_legacy_calls_send_requests_unchanged(reqmock, client, version, method, shape):
    # Without the opt-in options, every events method sends the URL and query
    # it sent before they existed, on any client API version: no renaming, no
    # validation, no change of endpoint.
    client._api_version = version
    reqmock.get(requests_mock.ANY, text=V2_BODY)

    filter = (
        GetEventsRequest(**LEGACY_FILTERS[shape]) if LEGACY_FILTERS[shape] else None
    )
    next(getattr(client, method)(filter))

    assert reqmock.request_history[0].path == f"/{version}/{LEGACY_PATHS[method]}"
    assert query(reqmock) == LEGACY_QUERIES[shape]


@pytest.mark.filterwarnings("ignore::DeprecationWarning", "ignore::FutureWarning")
@pytest.mark.parametrize("version", ["v1", "v2", "v2beta1"])
@pytest.mark.parametrize("method", list(LEGACY_PATHS))
@pytest.mark.parametrize("status", [401, 404, 422])
def test_legacy_calls_keep_ending_silently_on_errors_on_any_version(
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


def test_journal_events_opt_in_to_v2(reqmock, client: BrokerClient):
    reqmock.get(f"{BASE}/v2/events/journals/status", text=V2_BODY)

    event = next(
        client.get_journal_events(
            GetEventsRequest(since_ulid=ULID_1),
            include_event_id=True,
            api_version="v2",
        )
    )

    assert event.cursor == ULID_1
    assert reqmock.request_history[0].path == "/v2/events/journals/status"
    assert query(reqmock) == {"since_id": [ULID_1]}


# v2beta1 was the interim name of the v2 journals endpoint and is being retired.
@pytest.mark.parametrize("version", ["v2beta1", "V2", "v3", "2", ""])
def test_journal_events_reject_unknown_api_version(reqmock, client, version):
    with pytest.raises(ValueError, match="api_version"):
        next(client.get_journal_events(api_version=version))

    assert reqmock.call_count == 0


# ############################## Errors ################################# #


# What the events service returns for a request it rejects: HTTP 400 with only a
# message (echo's default error body), no ``code``.
ERROR = {
    "status_code": 400,
    "json": {"message": "since_id is required if until_id is specified"},
}


@pytest.mark.parametrize(
    "call",
    [
        lambda c: c.get_trade_events(api_version="v2"),
        lambda c: c.get_account_status_events(include_event_id=True),
        lambda c: c.get_journal_events(api_version="v2"),
    ],
    ids=[
        "trades_explicit_api_version",
        "include_event_id",
        "journals_explicit_api_version",
    ],
)
def test_strict_paths_raise_api_error(
    reqmock, client: BrokerClient, call, closed_responses
):
    reqmock.get(requests_mock.ANY, **ERROR)

    with pytest.raises(APIError) as error:
        next(call(client))

    assert error.value.status_code == 400
    assert error.value.message == "since_id is required if until_id is specified"
    assert closed_responses == [reqmock.last_request.url]


def test_response_closed_when_reading_http_error_body_fails(
    reqmock, client: BrokerClient, monkeypatch, closed_responses
):
    url = f"{BASE}/v2/events/trades"
    reqmock.get(url, status_code=502)

    def interrupted_body(response):
        raise requests.exceptions.ChunkedEncodingError("truncated error response")

    monkeypatch.setattr(requests.Response, "text", property(interrupted_body))

    with pytest.raises(requests.exceptions.ChunkedEncodingError):
        next(client.get_trade_events(api_version="v2"))

    assert closed_responses == [url]


@pytest.mark.filterwarnings("ignore::DeprecationWarning", "ignore::FutureWarning")
@pytest.mark.parametrize("method", [m for m, _, _ in EVENT_ROUTES])
def test_legacy_calls_keep_ending_silently_on_errors(reqmock, client, method):
    # Backward compatibility: these calls ended the stream on an error before
    # this change, and still do. Opt in with include_event_id to get APIError.
    reqmock.get(requests_mock.ANY, **ERROR)

    assert list(getattr(client, method)()) == []


# ############################## Signatures ################################# #


@pytest.mark.filterwarnings("ignore::DeprecationWarning", "ignore::FutureWarning")
@pytest.mark.parametrize("method, _path, _body", EVENT_ROUTES)
def test_events_methods_remain_generator_functions(method, _path, _body):
    assert inspect.isgeneratorfunction(inspect.unwrap(getattr(BrokerClient, method)))


@pytest.mark.filterwarnings("ignore::DeprecationWarning", "ignore::FutureWarning")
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


@pytest.mark.parametrize("method", ["get_trade_events", "get_journal_events"])
def test_api_version_is_keyword_only(method):
    param = inspect.signature(getattr(BrokerClient, method)).parameters["api_version"]

    assert param.kind is inspect.Parameter.KEYWORD_ONLY
    assert param.default is None


# ############################## Stream reports ################################# #

DROPPED = ": you are reading too slowly, dropped 10000 messages\n\n"
SERVER_ERROR = ": internal server error\n\n"
EVENT_1 = f'data: {{"event_id": "{ULID_1}"}}\n\n'
EVENT_2 = f'data: {{"event_id": "{ULID_2}"}}\n\n'

STRICT_CALLS = [
    pytest.param(
        lambda c: c.get_trade_events(include_event_id=True, api_version="v2"),
        id="include_event_id",
    ),
    pytest.param(lambda c: c.get_trade_events(api_version="v2"), id="api_version"),
]


@pytest.mark.parametrize("call", STRICT_CALLS)
def test_dropped_events_comment_raises(reqmock, client: BrokerClient, call):
    # Padding puts the report in a later 128-byte read than the first event.
    padding = ":heartbeat\n\n" * 12
    reqmock.get(f"{BASE}/v2/events/trades", text=EVENT_1 + padding + DROPPED + EVENT_2)
    stream = call(client)

    first = next(stream)
    with pytest.raises(EventStreamError, match="dropped") as error:
        next(stream)

    assert error.value.dropped == 10000
    assert ULID_1 in (first if isinstance(first, str) else first.data)


def test_events_read_with_the_report_are_not_yielded(reqmock, client):
    # An event read in the same chunk as the report is not yielded either, so a
    # stored cursor never moves past it; resuming delivers it again.
    reqmock.get(f"{BASE}/v2/events/trades", text=EVENT_1 + DROPPED + EVENT_2)

    with pytest.raises(EventStreamError):
        next(client.get_trade_events(include_event_id=True, api_version="v2"))


@pytest.mark.parametrize("call", STRICT_CALLS)
def test_server_error_comment_raises(reqmock, client: BrokerClient, call):
    padding = ":heartbeat\n\n" * 12
    reqmock.get(f"{BASE}/v2/events/trades", text=EVENT_1 + padding + SERVER_ERROR)
    stream = call(client)

    next(stream)
    with pytest.raises(EventStreamError, match="internal server error") as error:
        next(stream)

    assert error.value.dropped is None


@pytest.mark.parametrize(
    "report, match, dropped",
    [
        (DROPPED, "dropped", 10000),
        (SERVER_ERROR, "internal server error", None),
    ],
)
def test_final_comment_without_newline_raises(
    reqmock, client: BrokerClient, closed_responses, report, match, dropped
):
    url = f"{BASE}/v2/events/trades"
    reqmock.get(url, text=EVENT_1 + report.rstrip("\n"))
    stream = client.get_trade_events(include_event_id=True, api_version="v2")

    assert next(stream).cursor == ULID_1
    with pytest.raises(EventStreamError, match=match) as error:
        next(stream)

    assert error.value.dropped == dropped
    assert closed_responses == [url]


def test_other_comments_are_ignored(reqmock, client: BrokerClient):
    body = (
        ": welcome to the Alpaca events\n\n:heartbeat\n\n: heartbeat\n\n"
        + EVENT_1
        + ": something else\n\n"
        + EVENT_2
    )
    reqmock.get(f"{BASE}/v2/events/trades", text=body)

    events = list(client.get_trade_events(include_event_id=True, api_version="v2"))

    assert [e.cursor for e in events] == [ULID_1, ULID_2]


@pytest.mark.filterwarnings("ignore::FutureWarning")
@pytest.mark.parametrize(
    "call",
    [
        lambda c: c.get_trade_events(),
        lambda c: c.get_account_status_events(),
        lambda c: c.get_journal_events(),
    ],
    ids=["trades", "account_status", "journals"],
)
def test_legacy_calls_still_skip_comments(reqmock, client: BrokerClient, call):
    # Without the opt-in options, comments are skipped as they always were.
    reqmock.get(requests_mock.ANY, text=DROPPED + EVENT_1 + SERVER_ERROR)

    assert len(list(call(client))) == 1


def test_stream_report_closes_response(reqmock, client: BrokerClient, monkeypatch):
    reqmock.get(f"{BASE}/v2/events/trades", text=DROPPED)
    closed = []
    original_close = requests.Response.close

    def close(self):
        closed.append(self.url)
        original_close(self)

    monkeypatch.setattr(requests.Response, "close", close)

    with pytest.raises(EventStreamError):
        next(client.get_trade_events(api_version="v2"))

    assert closed == [f"{BASE}/v2/events/trades"]


def test_watcher_finds_reports_split_across_chunks():
    chunks = [b": you are reading too slow", b"ly, dropped 7 mess", b"ages\r\n\r\n"]
    watcher = _EventStreamWatcher(iter(chunks))
    passed = []

    with pytest.raises(EventStreamError) as error:
        for chunk in watcher:
            passed.append(chunk)

    assert error.value.dropped == 7
    # The chunk that completes the report is not handed on.
    assert passed == chunks[:2]


def test_watcher_passes_chunks_through_unchanged():
    chunks = [EVENT_1.encode()[:10], EVENT_1.encode()[10:], b":heartbeat\n\n"]

    assert list(_EventStreamWatcher(iter(chunks))) == chunks


def test_stream_event_has_only_cursor_and_data():
    # The SSE event type is always "message" from Alpaca and would be easy to
    # mistake for a trade event's own "event" field, so it is not exposed.
    assert list(StreamEvent.model_fields) == ["cursor", "data"]


# ############################## Connection release ################################# #


@pytest.fixture
def closed_responses(monkeypatch) -> List[str]:
    closed: List[str] = []
    original_close = requests.Response.close

    def close(self):
        closed.append(self.url)
        original_close(self)

    monkeypatch.setattr(requests.Response, "close", close)
    return closed


@pytest.mark.filterwarnings("ignore::FutureWarning")
@pytest.mark.parametrize("strict", [False, True], ids=["legacy", "opt_in"])
def test_response_closed_when_leaving_closing_context_after_break(
    reqmock, client: BrokerClient, closed_responses, strict
):
    reqmock.get(requests_mock.ANY, text=V2_BODY)
    stream = client.get_trade_events(**({"api_version": "v2"} if strict else {}))

    with closing(stream) as events:
        for _ in events:
            break
        assert not closed_responses

    assert len(closed_responses) == 1


@pytest.mark.filterwarnings("ignore::FutureWarning")
@pytest.mark.parametrize("strict", [False, True], ids=["legacy", "opt_in"])
def test_response_closed_when_stream_ends(
    reqmock, client: BrokerClient, closed_responses, strict
):
    reqmock.get(requests_mock.ANY, text=V2_BODY)

    list(client.get_trade_events(**({"api_version": "v2"} if strict else {})))

    assert len(closed_responses) == 1
