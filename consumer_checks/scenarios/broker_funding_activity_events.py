"""Broker funding status and activities event streams, ``since="0.46.0"``.

Freezes what a user of the two v2 streams depends on:

* ``get_funding_status_events`` calls ``/v2/events/funding/status`` and
  ``get_activity_events`` calls ``/v2beta1/events/activities``, whatever
  ``api_version`` the client was built with;
* ``GetEventsRequest.since_ulid``/``until_ulid`` are sent as
  ``since_id``/``until_id``, the names these endpoints use, and dates
  (RFC3339 timestamps for activities) are sent unchanged;
* by default each event is the SSE ``data`` string; with
  ``include_event_id=True`` it is a ``StreamEvent`` whose ``cursor`` is the
  payload's ``event_id``;
* an error status raises ``APIError``.

Stubbed like ``broker_events_v2``: the streams do not end, so each serves fixed
events in the shape the Broker API spec documents (``StatusFundingEvent`` and
``ActivityEventV2``). Recorded with this checkout's SDK until BASELINE reaches
0.46.0.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any, Dict

from alpaca.broker.requests import GetEventsRequest
from alpaca.common.exceptions import APIError

from . import Context, scenario

SINCE = "0.46.0"
BROKER = "broker"
ULID_1 = "01K66Z3M4X8Q2R7T9V1W3Y5A6B"
ULID_2 = "01K66Z3M4X8Q2R7T9V1W3Y5A6C"
UNTIL = "01K66Z3M4X8Q2R7T9V1W3Y5A6Z"
ACCOUNT_ID = "8f8c8cee-2591-4f83-be12-82c659b5e748"


def _frames(*payloads: Dict[str, Any]) -> Dict[str, Any]:
    body = ":heartbeat\n\n"
    for payload in payloads:
        body += f"data: {json.dumps(payload)}\n\n:heartbeat\n\n"
    return {"status": 200, "text": body}


def _funding(event_id: str, status_from: str, status_to: str) -> Dict[str, Any]:
    return {
        "event_id": event_id,
        "at": "2025-01-21T21:04:25.000000Z",
        "account_id": ACCOUNT_ID,
        "correspondent": "LPCA",
        "entity_id": "1b44a2a6-1b0c-4c29-8a8a-6a0f7b2a3c4d",
        "entity_type": "transfer",
        "status_from": status_from,
        "status_to": status_to,
    }


def _activity(event_id: str, activity_type: str) -> Dict[str, Any]:
    return {
        "event_id": event_id,
        "account_id": ACCOUNT_ID,
        "at": "2025-01-21T21:04:25.000000Z",
        "activity_type": activity_type,
        "executed_at": "2025-01-21T21:04:25.000000Z",
        "status": "executed",
        "settle_date": "2025-01-22",
        "currency": "USD",
        "ref_id": "4f3c1d2e-0000-4000-8000-000000000001",
        "details": {"net_amount": "-1.00"},
    }


FUNDING = _frames(
    _funding(ULID_1, "QUEUED", "SUBMITTED"), _funding(ULID_2, "SUBMITTED", "COMPLETE")
)
ACTIVITIES = _frames(_activity(ULID_1, "FEE"), _activity(ULID_2, "FILL"))
ERROR = {"status": 422, "json": {"code": 42210000, "message": "invalid since_id"}}


@scenario(
    covers=["BrokerClient.get_funding_status_events"],
    since=SINCE,
    credentials=BROKER,
    stub_responses=[FUNDING, FUNDING, ERROR],
)
def funding_status_events(ctx: Context) -> Dict[str, Any]:
    from alpaca.broker.models import StreamEvent

    # Dates are sent unchanged; the default yields the SSE data strings.
    window = GetEventsRequest(since=date(2025, 1, 1), until=date(2025, 1, 31))
    stream = ctx.broker.get_funding_status_events(window)
    by_date = [next(stream), next(stream)]
    assert [json.loads(e)["status_to"] for e in by_date] == ["SUBMITTED", "COMPLETE"]

    # ULID cursors are sent as since_id/until_id.
    cursors = GetEventsRequest(since_ulid=ULID_1, until_ulid=UNTIL)
    events = ctx.broker.get_funding_status_events(cursors, include_event_id=True)
    by_cursor = [next(events), next(events)]
    assert all(isinstance(e, StreamEvent) for e in by_cursor)
    assert [e.cursor for e in by_cursor] == [ULID_1, ULID_2]

    try:
        next(ctx.broker.get_funding_status_events(cursors))
    except APIError as error:
        failure = {"status_code": error.status_code, "code": error.code}
    else:
        raise AssertionError("get_funding_status_events did not raise APIError")

    return {"by_date": by_date, "by_cursor": by_cursor, "error": failure}


@scenario(
    covers=["BrokerClient.get_activity_events"],
    since=SINCE,
    credentials=BROKER,
    stub_responses=[ACTIVITIES, ACTIVITIES, ERROR],
)
def activity_events(ctx: Context) -> Dict[str, Any]:
    from alpaca.broker.models import StreamEvent

    # Activities also take RFC3339 timestamps, passed as strings.
    window = GetEventsRequest(since="2025-01-21T21:00:00Z")
    stream = ctx.broker.get_activity_events(window)
    by_time = [next(stream), next(stream)]
    assert [json.loads(e)["activity_type"] for e in by_time] == ["FEE", "FILL"]

    cursors = GetEventsRequest(since_ulid=ULID_1, until_ulid=UNTIL)
    events = ctx.broker.get_activity_events(cursors, include_event_id=True)
    by_cursor = [next(events), next(events)]
    assert all(isinstance(e, StreamEvent) for e in by_cursor)
    assert [e.cursor for e in by_cursor] == [ULID_1, ULID_2]

    try:
        next(ctx.broker.get_activity_events(cursors))
    except APIError as error:
        failure = {"status_code": error.status_code, "code": error.code}
    else:
        raise AssertionError("get_activity_events did not raise APIError")

    return {"by_time": by_time, "by_cursor": by_cursor, "error": failure}
