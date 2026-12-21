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

    There is deliberately no ``id`` attribute: Alpaca's documented frames do not send
    an SSE ``id:`` field, so resuming from it would silently send no cursor. The SSE
    ``id``, when a server sends one, is only used as a fallback for ``cursor``.

    Attributes:
        cursor (Optional[str]): The event ULID to resume from. Read from the event
          payload (``event_ulid``, or a string ``event_id`` on v2 endpoints), falling
          back to the SSE ``id`` field. Every documented event payload carries its
          ULID, so this is set for normal events. It is ``None`` only for a frame
          the client cannot read a ULID from, such as one whose ``data`` is not a
          JSON object; resuming from it would send no cursor.
        event (str): The SSE event type. Defaults to ``"message"`` when the server does not
          send one.
        data (str): The raw event payload, usually a JSON document.
    """

    cursor: Optional[str] = None
    event: str = "message"
    data: str
