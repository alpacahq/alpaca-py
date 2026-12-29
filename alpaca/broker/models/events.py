from alpaca.common.models import ValidateBaseModel as BaseModel

__all__ = ["StreamEvent"]


class StreamEvent(BaseModel):
    """
    A single event received from a Broker API events SSE stream.

    Returned by the ``get_*_events`` methods of ``BrokerClient`` when they are called
    with ``include_event_id=True``. The event itself is in ``data``, as JSON: for
    example, a trade event's lifecycle step (``new``, ``fill``, ...) is
    ``json.loads(event.data)["event"]``.

    To resume a stream after a disconnect, call the same method again with
    ``include_event_id=True`` and a ``GetEventsRequest`` that starts a little before
    the last event you handled, then skip events whose ``cursor`` you have already
    handled. Starting exactly at the last cursor (``since_ulid=cursor``) can miss
    events: ULIDs of events created in the same millisecond can sort either way, so
    an event you have not received yet can sort before the cursor. Alpaca recommends
    starting a few minutes earlier: use an RFC3339 ``since`` where the endpoint
    accepts one, or otherwise ``since`` set to the day of the last event. Passing
    ``include_event_id=True`` is what makes the client send ``since_ulid`` under the
    v2 name (``since_id``) on v2 endpoints.

    There is deliberately no ``id`` attribute: Alpaca's events service does not send
    an SSE ``id:`` field, so resuming from it would silently send no cursor.

    Attributes:
        cursor (str): The event ULID, read from the event payload (``event_ulid``, or
          a string ``event_id`` on v2 endpoints). Every event Alpaca sends carries
          one; the client raises ``ValueError`` on an event that does not, instead of
          yielding it without a cursor.
        data (str): The raw event payload, a JSON document.
    """

    cursor: str
    data: str
