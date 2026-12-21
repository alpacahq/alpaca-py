from typing import Optional

from alpaca.common.models import ValidateBaseModel as BaseModel

__all__ = ["StreamEvent"]


class StreamEvent(BaseModel):
    """
    A single event received from a Broker API events SSE stream.

    Returned by the ``get_*_events`` methods of ``BrokerClient`` when they are called
    with ``include_event_id=True``.

    To resume a stream after a disconnect, pass the ``cursor`` of the last event you
    processed as ``GetEventsRequest.since_ulid`` and call the same method with
    ``include_event_id=True`` again: that is what makes the client send it under the
    v2 name (``since_id``) on v2 endpoints. Alpaca documents that a restarted
    stream can deliver some events again, so skip events whose cursor you have
    already handled.

    Attributes:
        cursor (Optional[str]): The event ULID to resume from. Read from the event
          payload (``event_ulid``, or a string ``event_id`` on v2 endpoints), falling
          back to the SSE ``id`` field. ``None`` when the event carries no ULID; some
          v1 streams do not send one yet.
        id (Optional[str]): The raw SSE ``id`` field, or ``None`` when the server does
          not send one. Alpaca's documented frames do not include it, so use
          ``cursor`` to resume.
        event (str): The SSE event type. Defaults to ``"message"`` when the server does not
          send one.
        data (str): The raw event payload, usually a JSON document.
    """

    cursor: Optional[str] = None
    id: Optional[str] = None
    event: str = "message"
    data: str
