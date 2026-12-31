import asyncio
from enum import Enum
import random
import threading
from dataclasses import dataclass, field
from typing import Union, Optional
from urllib.parse import quote, unquote
from uuid import UUID
from datetime import datetime
import platform

from alpaca import __version__


def get_default_user_agent() -> str:
    """
    Builds the default `User-Agent` header value sent with every request.

    The format follows `APCA-<PLATFORM>/<sdk-version> <Runtime>/<runtime-version>`,
    eg: `APCA-PY/0.43.5 Python/3.12.4`

    Returns:
        str: The formatted User-Agent string
    """
    return f"APCA-PY/{__version__} Python/{platform.python_version()}"


def get_websocket_headers_key() -> str:
    """Returns the header keyword argument name ('additional_headers')
    accepted by websockets.connect. Retained for backward compatibility.
    """
    return "additional_headers"


def reconnect_delay(
    retries: int,
    min_backoff: float,
    max_backoff: float,
) -> float:
    """Computes the delay before the next websocket reconnection attempt.

    Uses exponential backoff with equal jitter so repeated failures (e.g. a
    stream that only allows a single connection and is being rejected while a
    stale connection is reaped) do not turn into a tight reconnect/HTTP 429 storm.

    Args:
        retries (int): The number of consecutive failed attempts (>= 1).
        min_backoff (float): The base delay in seconds for the first retry.
        max_backoff (float): The maximum delay in seconds to cap the backoff at.

    Returns:
        float: The number of seconds to wait before retrying, in the range
        [capped / 2, capped] where ``capped`` is the exponentially-grown,
        max-capped delay.
    """
    capped = min_backoff
    for _ in range(max(0, retries - 1)):
        if capped >= max_backoff / 2:
            capped = max_backoff
            break
        capped *= 2
    capped = min(max_backoff, capped)
    # equal jitter: wait between half and the full computed delay
    return capped / 2 + random.uniform(0, capped / 2)


@dataclass
class RunState:
    """The stop/wakeup state of a single websocket stream run.

    Each ``_run_forever()`` call creates its own instance, so a stop can only
    ever reach the run it was issued against: a late stop that picks up a run
    which is already exiting lands on that run's object, never on the next one.
    ``loop`` is None while the run is reserved but has not started yet.

    ``stop_requested`` is a ``threading.Event`` so a stop is visible the moment
    ``request_stop()`` returns, from any thread. ``changed`` only wakes the
    run's waiters so they re-check their conditions; it carries no state.
    """

    loop: Optional[asyncio.AbstractEventLoop] = None
    stop_requested: threading.Event = field(default_factory=threading.Event)
    changed: asyncio.Event = field(default_factory=asyncio.Event)

    @property
    def stopping(self) -> bool:
        return self.stop_requested.is_set()

    def request_stop(self) -> None:
        self.stop_requested.set()

    def wake(self) -> bool:
        """Wakes the run's waiters from this thread or another one.

        Fire and forget: never blocks. Returns False if the run's loop has
        already closed, in which case there is nothing left to wake.
        """
        loop = self.loop
        if loop is None:
            # Not started: the run checks stopping before it first waits.
            return False
        try:
            loop.call_soon_threadsafe(self.changed.set)
            return True
        except RuntimeError:
            return False

    async def sleep(self, delay: float) -> None:
        """Sleeps for ``delay`` seconds, returning early once a stop is requested."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + delay
        while True:
            # Clear before checking: request_stop() happens before wake(), so
            # a stop either is already visible here or sets the event after
            # this clear and ends the wait below.
            self.changed.clear()
            remaining = deadline - loop.time()
            if self.stopping or remaining <= 0:
                return
            try:
                await asyncio.wait_for(self.changed.wait(), remaining)
            except asyncio.TimeoutError:
                return


def validate_uuid_id_param(
    id: Union[UUID, str],
    var_name: Optional[str] = None,
) -> UUID:
    """
    A small helper function to eliminate duplicate checks of various id parameters to ensure they are
    valid UUIDs. Upcasts str instances that are valid UUIDs into UUID instances.

    Args:
        id (Union[UUID, str]): The parameter to be validated
        var_name (Optional[str]): the name of the parameter you'd like to generate in the error message. Defaults to
          using `account_id` due to it being the most commonly needed case

    Returns:
        UUID: The valid UUID instance
    """

    if var_name is None:
        var_name = "account_id"

    # should raise ValueError
    if type(id) == str:
        id = UUID(id)
    elif type(id) != UUID:
        raise ValueError(f"{var_name} must be a UUID or a UUID str")

    return id


def validate_symbol_or_asset_id(
    symbol_or_asset_id: Union[UUID, str],
) -> Union[UUID, str]:
    """
    A helper function to eliminate duplicate checks of symbols or asset ids.

    If the argument given is a string, assumed to be a symbol name. If a UUID object, assumed to be an asset id.
    ValueError if neither type.

    Args:
        symbol_or_asset_id: String representing a symbol name or a UUID representing an asset id.

    Returns:
        String if symbol, UUID if asset id.
    """
    if isinstance(symbol_or_asset_id, (UUID, str)):
        return symbol_or_asset_id
    raise ValueError(
        "symbol_or_asset_id must be a UUID of an asset id or a string of a symbol."
    )


def validate_symbol_or_contract_id(
    symbol_or_contract_id: Union[UUID, str],
) -> Union[UUID, str]:
    """
    A helper function to eliminate duplicate checks of symbols or contract id.

    If the argument given is a string, assumed to be a symbol name. If a UUID object, assumed to be a contract id.
    ValueError if neither type.

    Args:
        symbol_or_contract_id: String representing a symbol name or a UUID representing a contract id.

    Returns:
        String if symbol, UUID if contract id.
    """
    if isinstance(symbol_or_contract_id, (UUID, str)):
        return symbol_or_contract_id
    raise ValueError(
        "symbol_or_contract_id must be a UUID of a contract id or a string of a symbol."
    )


_MAX_DECODE_ROUNDS = 4


def _check_path_value(text: str, allow_empty_parts: bool) -> None:
    """Reject a path value that a decoding server could resolve to another route.

    The value is checked as given and after each round of percent-decoding, so
    double-encoded dots and separators (``%252e``) are caught too. ``\\`` counts
    as a separator because some servers treat it as one.

    Args:
        text: The value to check.
        allow_empty_parts: Accept an empty part between separators, as long as the
          whole value is not empty.

    Raises:
        ValueError: If the value is empty, has a ``.`` or ``..`` part (or an empty
          one, unless allowed), contains a control character, or is still changing
          after ``_MAX_DECODE_ROUNDS`` rounds of decoding.
    """
    if not text:
        raise ValueError(f"invalid path segment: {text!r}")
    bad_parts = (".", "..") if allow_empty_parts else ("", ".", "..")
    decoded = text
    for _ in range(_MAX_DECODE_ROUNDS):
        if any(ord(char) < 0x20 or char == "\x7f" for char in decoded) or any(
            part in bad_parts for part in decoded.replace("\\", "/").split("/")
        ):
            raise ValueError(f"invalid path segment: {text!r}")
        next_decoded = unquote(decoded)
        if next_decoded == decoded:
            return
        decoded = next_decoded
    raise ValueError(f"invalid path segment: {text!r}")


def encode_path_symbol(symbol: Union[UUID, str]) -> str:
    """
    Encodes a symbol or id so it stays a single segment of a URL path. Crypto symbols
    contain a slash, so BTC/USD becomes BTC%2FUSD. Symbols that are already encoded
    are left as they are.

    Args:
        symbol: The symbol name or id to place in a URL path.

    Raises:
        ValueError: If the symbol, at any level of percent-decoding and split on
          ``/`` or ``\\``, has an empty, ``.`` or ``..`` part (for example ``..``,
          ``%2e%2e``, ``..%2F``, ``%252e%252e`` or ``..%5C``), or contains a
          control character such as ``%00``. Escapes are sent as they are, so a
          server or gateway that decodes them, possibly more than once, could
          otherwise drop a segment or resolve a different endpoint.

    Returns:
        The encoded symbol or id.
    """
    text = str(symbol)
    _check_path_value(text, allow_empty_parts=False)
    return quote(text, safe="%")


def path_segment(value: Union[UUID, str, Enum], allow_slash: bool = False) -> str:
    """Render a caller-supplied value as a URL path segment.

    Enum members are sent as their value (``str()`` on a ``(str, Enum)`` member
    yields ``ClassName.MEMBER``). The result is percent-encoded so it stays inside
    its segment. ``allow_slash`` keeps ``/`` for symbols such as ``BTC/USD``.

    Args:
        value: The id, symbol, or enum member to place in the path.
        allow_slash: Leave ``/`` unencoded.

    Raises:
        ValueError: If the value is empty, or, at any level of percent-decoding and
          split on ``/`` or ``\\``, has a ``.`` or ``..`` part (for example
          ``../x`` or ``%2e%2e``) or contains a control character, which a
          decoding server could resolve to a different endpoint. With
          ``allow_slash``, also if a leading, trailing, or doubled ``/`` leaves
          an empty segment.

    Returns:
        str: The encoded path segment.
    """
    if isinstance(value, Enum):
        value = value.value
    text = str(value)
    # Even with every slash encoded, a server that decodes %2F before resolving
    # dot segments would read ../x as "../x", so dot parts are rejected here too.
    _check_path_value(text, allow_empty_parts=not allow_slash)
    return quote(text, safe="/" if allow_slash else "")


def tz_aware(dt: datetime) -> bool:
    """
    Returns if a given datetime is timezone aware

    Args:
        dt: the datetime to bo checked

    Returns: timezone awareness

    """
    return dt.tzinfo is not None and dt.tzinfo.utcoffset(dt) is not None
