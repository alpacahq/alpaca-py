import json
from typing import Optional


class APIError(Exception):
    """
    Represent API related error.
    error.status_code will have http status code.
    """

    def __init__(self, error, http_error=None):
        super().__init__(error)
        self._error = error
        self._http_error = http_error

    @property
    def code(self):
        error = json.loads(self._error)
        return error["code"]

    @property
    def message(self):
        error = json.loads(self._error)
        return error["message"]

    @property
    def status_code(self):
        http_error = self._http_error
        if http_error is not None and hasattr(http_error, "response"):
            return http_error.response.status_code

    @property
    def request(self):
        if self._http_error is not None:
            return self._http_error.request

    @property
    def response(self):
        if self._http_error is not None:
            return self._http_error.response


class RetryException(Exception):
    """
    Thrown by RESTClient's internally to represent a request that should be retried.
    """

    pass


class EventStreamError(Exception):
    """
    Raised when an events SSE stream reports that it lost events or failed.

    Alpaca sends these reports as SSE comment lines, inside a successful (HTTP 200)
    response, so they never surface as an ``APIError``:

    * ``: you are reading too slowly, dropped N messages``: the server skipped
      ``dropped`` events because the client read too slowly. Later events on the same
      connection would still arrive, so a stored cursor would move past the gap.
    * ``: internal server error``: the server is about to close the stream.

    In both cases, reconnect from the last event you handled (see
    ``alpaca.broker.models.StreamEvent``) to receive the missed events again.

    Attributes:
        dropped (Optional[int]): The number of events the server dropped, or None if
          the stream failed for another reason.
    """

    def __init__(self, message: str, dropped: Optional[int] = None):
        super().__init__(message)
        self.dropped = dropped
