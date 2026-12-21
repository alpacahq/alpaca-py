"""Broker event streams with v2 cursors, ``since="0.46.0"``.

Freezes what a user resuming a stream depends on:

* ``include_event_id=True`` yields ``StreamEvent`` objects whose ``cursor`` is
  the event ULID, read from the payload (``event_ulid`` on v1 streams, a string
  ``event_id`` on v2), on every events method;
* passing that cursor back as ``GetEventsRequest.since_ulid`` resumes the stream
  from it. v2 endpoints take ULIDs as ``since_id``/``until_id``, so the SDK
  renames them there and leaves v1 requests as they were;
* ``get_journal_events(api_version="v2")`` opts in to
  ``/v2/events/journals/status``;
* ``get_trade_events`` calls ``/v2/events/trades`` (v1 returns 404), with the
  same date window ``broker_events.event_stream_requests`` uses, and raises
  ``APIError`` on an error status.

Stubbed like ``broker_events``: the streams do not end, so each serves fixed
events in the shape Alpaca documents (bare JSON ``data:`` lines, ``:heartbeat``
comments, no SSE ``id:`` line). The requests are still the ones the SDK builds.
Recorded with this checkout's SDK until BASELINE reaches 0.46.0.
"""

from __future__ import annotations

import json
from datetime import date
from typing import TYPE_CHECKING, Any, Dict, List

from alpaca.broker.requests import GetEventsRequest
from alpaca.common.exceptions import APIError

from . import Context, scenario

if TYPE_CHECKING:
    # StreamEvent is new in 0.46.0. Importing it at module level would break
    # loading every scenario under the BASELINE release (pass 1 of
    # `make consumer-record`), so the scenarios import it when they run.
    from alpaca.broker.models import StreamEvent

SINCE = "0.46.0"
BROKER = "broker"
ULID_1 = "01K66Z3M4X8Q2R7T9V1W3Y5A6B"
ULID_2 = "01K66Z3M4X8Q2R7T9V1W3Y5A6C"
ULID_3 = "01K66Z3M4X8Q2R7T9V1W3Y5A6D"
UNTIL = "01K66Z3M4X8Q2R7T9V1W3Y5A6Z"


def _frames(*payloads: Dict[str, Any]) -> Dict[str, Any]:
    body = ":heartbeat\n\n"
    for payload in payloads:
        body += f"data: {json.dumps(payload)}\n\n:heartbeat\n\n"
    return {"status": 200, "text": body}


# v1: ULID in event_ulid, legacy integer event_id alongside. v2: ULID in event_id.
V1 = _frames(
    {"event_id": 101, "event_ulid": ULID_1, "status_to": "ACTIVE"},
    {"event_id": 102, "event_ulid": ULID_2, "status_to": "CLOSED"},
)
V2 = _frames(
    {"event_id": ULID_1, "event": "new"}, {"event_id": ULID_2, "event": "fill"}
)
# Served for the resumed request: events from the cursor onwards. Alpaca
# documents that a restarted stream can repeat events, so ULID_2 comes again.
RESUMED = _frames(
    {"event_id": ULID_2, "event": "fill"}, {"event_id": ULID_3, "event": "canceled"}
)


def _read_two(stream: Any) -> List[StreamEvent]:
    from alpaca.broker.models import StreamEvent

    events = [next(stream), next(stream)]
    assert all(isinstance(event, StreamEvent) for event in events)
    assert [event.cursor for event in events] == [ULID_1, ULID_2]
    return events


@scenario(
    covers=[
        "BrokerClient.get_account_status_events",
        "BrokerClient.get_trade_events",
        "BrokerClient.get_journal_events",
        "BrokerClient.get_transfer_events",
        "BrokerClient.get_non_trading_activity_events",
    ],
    since=SINCE,
    credentials=BROKER,
    stub_responses=[V1, V1, V1, V1, V2, V2, RESUMED],
)
def event_streams_resume_from_event_id(ctx: Context) -> Dict[str, Any]:
    window = GetEventsRequest(since_ulid=ULID_1, until_ulid=UNTIL)

    # v1 streams: since_ulid/until_ulid are sent unchanged.
    account_status = _read_two(
        ctx.broker.get_account_status_events(window, include_event_id=True)
    )
    journals_v1 = _read_two(
        ctx.broker.get_journal_events(window, include_event_id=True)
    )
    transfers = _read_two(ctx.broker.get_transfer_events(window, include_event_id=True))
    nta = _read_two(
        ctx.broker.get_non_trading_activity_events(window, include_event_id=True)
    )

    # v2 streams: the same filter is sent as since_id/until_id.
    trades = _read_two(ctx.broker.get_trade_events(window, include_event_id=True))
    journals_v2 = _read_two(
        ctx.broker.get_journal_events(window, include_event_id=True, api_version="v2")
    )

    # Resume from the last event seen, the way a user reconnects, skipping
    # events already handled.
    cursor = trades[-1].cursor
    assert cursor is not None
    seen = {event.cursor for event in trades}
    stream = ctx.broker.get_trade_events(
        GetEventsRequest(since_ulid=cursor), include_event_id=True
    )
    resumed = [next(stream), next(stream)]
    assert all(event.cursor is not None and event.cursor >= cursor for event in resumed)
    new = [event for event in resumed if event.cursor not in seen]
    assert [event.cursor for event in new] == [ULID_3]

    return {
        "account_status": account_status,
        "journals_v1": journals_v1,
        "transfers": transfers,
        "nta": nta,
        "trades": trades,
        "journals_v2": journals_v2,
        "resumed": resumed,
        "new": new,
    }


@scenario(
    covers=["BrokerClient.get_trade_events"],
    since=SINCE,
    credentials=BROKER,
    stub_responses=[V2],
)
def trade_events_use_v2_endpoint(ctx: Context) -> Dict[str, Any]:
    window = GetEventsRequest(since=date(2024, 3, 1), until=date(2024, 3, 8))
    # The client yields the SSE ``data`` field, already a string.
    event = next(ctx.broker.get_trade_events(window))
    assert json.loads(event)["event_id"] == ULID_1
    return {"event": event}


@scenario(
    covers=["BrokerClient.get_trade_events"],
    since=SINCE,
    credentials=BROKER,
    stub_responses=[
        {"status": 422, "json": {"code": 42210000, "message": "invalid since_id"}}
    ],
)
def trade_events_raise_api_error(ctx: Context) -> Dict[str, Any]:
    # v2 trades raise APIError on an error status instead of ending silently.
    try:
        next(ctx.broker.get_trade_events(GetEventsRequest(since_ulid=ULID_1)))
    except APIError as error:
        assert error.status_code == 422
        return {"status_code": error.status_code, "code": error.code}
    raise AssertionError("get_trade_events did not raise APIError")
