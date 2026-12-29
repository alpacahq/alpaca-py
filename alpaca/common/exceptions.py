import json
from functools import cached_property


class APIError(Exception):
    """
    Represent API related error.
    error.status_code will have http status code.
    """

    def __init__(self, error, http_error=None):
        super().__init__(error)
        self._error = error
        self._http_error = http_error

    @cached_property
    def _error_payload(self):
        if isinstance(self._error, dict):
            return self._error
        if not isinstance(self._error, (str, bytes, bytearray)):
            return None
        try:
            payload = json.loads(self._error)
        except ValueError:
            return None
        return payload if isinstance(payload, dict) else None

    @property
    def code(self):
        payload = self._error_payload
        if payload is None:
            return None
        return payload.get("code")

    @property
    def message(self):
        payload = self._error_payload
        if payload is None:
            if isinstance(self._error, str):
                return self._error
            return None
        return payload.get("message")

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
