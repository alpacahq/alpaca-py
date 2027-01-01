============
BrokerClient
============

.. autoclass:: alpaca.broker.client.BrokerClient
   :members: __init__

Event stream overrides
----------------------

If you override a ``BrokerClient.get_*_events`` method in a typed subclass,
return a closeable generator and keep the inherited keyword arguments and
overloads. Replace ``Iterator`` return annotations with the matching type
from ``typing``:

* ``Generator[str, None, None]`` when ``include_event_id`` is omitted or false.
* ``Generator[StreamEvent, None, None]`` when ``include_event_id`` is true.
* ``Generator[str | StreamEvent, None, None]`` when ``include_event_id`` is
  a runtime boolean.

``StreamEvent`` is available from ``alpaca.broker.models``. Callers can iterate
normally or use ``contextlib.closing()`` to release the connection when they
leave the stream early.
