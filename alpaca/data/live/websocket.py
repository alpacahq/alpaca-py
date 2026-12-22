import asyncio
import inspect
import logging
import threading
from collections import defaultdict
from datetime import timedelta
from enum import Enum
from typing import Any, Callable, Coroutine, Dict, List, Optional, Tuple, Union

import msgpack
import websockets
from pydantic import BaseModel

from alpaca.common._streaming import send_subscription
from alpaca.common.types import RawData
from alpaca.common.utils import (
    RunState,
    get_default_user_agent,
    reconnect_delay,
)
from alpaca.data.models import (
    Bar,
    News,
    Orderbook,
    Quote,
    Trade,
    TradeCancel,
    TradeCorrection,
    TradingStatus,
)

log = logging.getLogger(__name__)


class _MsgType(str, Enum):
    """Wire ``T`` values for market-data and control frames."""

    TRADE = "t"
    QUOTE = "q"
    ORDERBOOK = "o"
    BAR = "b"
    UPDATED_BAR = "u"
    DAILY_BAR = "d"
    STATUS = "s"
    LULD = "l"
    NEWS = "n"
    CORRECTION = "c"
    CANCEL_ERROR = "x"
    SUBSCRIPTION = "subscription"
    ERROR = "error"


# Recognized market-data frames. Control, unknown, and malformed frames must not
# reset the staleness clock because they aren't dispatched as market data.
_CHANNEL_TYPES = {
    _MsgType.TRADE: "trades",
    _MsgType.QUOTE: "quotes",
    _MsgType.ORDERBOOK: "orderbooks",
    _MsgType.BAR: "bars",
    _MsgType.UPDATED_BAR: "updatedBars",
    _MsgType.DAILY_BAR: "dailyBars",
    _MsgType.STATUS: "statuses",
    _MsgType.LULD: "lulds",
    _MsgType.NEWS: "news",
    _MsgType.CORRECTION: "corrections",
    _MsgType.CANCEL_ERROR: "cancelErrors",
}

# Channels delivered alongside trades; they are never subscribed on their own.
_NON_MARKET_DATA_CHANNELS = ("cancelErrors", "corrections")


def _is_market_data(msg: Dict) -> bool:
    msg_type = msg.get("T")
    if msg_type == _MsgType.NEWS:
        return True
    return msg_type in _CHANNEL_TYPES and "S" in msg


class DataStream:
    """
    A base class for extracting out common functionality for data websockets
    """

    def __init__(
        self,
        endpoint: str,
        api_key: str,
        secret_key: str,
        raw_data: bool = False,
        websocket_params: Optional[Dict] = None,
        data_timeout: Optional[float] = None,
    ) -> None:
        """Creates a new DataStream instance.

        Args:
            endpoint (str): The websocket endpoint to connect to
            api_key (str): Alpaca API key.
            secret_key (str): Alpaca API secret key.
            raw_data (bool, optional): Whether to return raw API data or parsed data. Defaults to False.
            websocket_params (Optional[Dict], optional): Any websocket connection configuration parameters
                passed to ``websockets.connect()`` (e.g. ``additional_headers``, ``ping_interval``,
                ``ping_timeout``, ``max_queue``, ``write_limit``, ``create_connection``, and ``proxy``).
                Environment proxies are honored by default via ``websockets`` (pass ``proxy=None`` to
                disable). Legacy ``extra_headers`` is translated to ``additional_headers`` automatically.
                When migrating from legacy ``websockets`` (< 14), remove ``read_limit``, replace
                ``create_protocol`` with ``create_connection``, and note that ``write_limit`` now
                defaults to 32 KiB instead of 64 KiB. Defaults to None.
            data_timeout (Optional[float], optional): Maximum number of seconds to wait without
                receiving market data before treating the connection as stale and forcing a
                reconnect. This detects "connected-but-mute" sockets that the transport-level
                ping/pong keepalive cannot catch. Defaults to ``None`` (disabled), since a
                legitimately quiet subscription (for example news or infrequent bars) would
                otherwise trigger periodic reconnects. Pass a positive number of seconds to
                opt in for subscriptions that are expected to receive frequent data.
        """
        self._endpoint = endpoint
        self._api_key = api_key
        self._secret_key = secret_key
        self._ws = None
        self._running = False
        self._loop = None
        if data_timeout is not None and data_timeout <= 0:
            raise ValueError("data_timeout must be a positive number of seconds")
        self._raw_data = raw_data
        self._data_timeout = data_timeout
        self._data_received = False
        self._reconnect_min_backoff = 1.0
        self._reconnect_max_backoff = 30.0
        # The run reserved by the latest _run_forever() call, or None when no
        # run is reserved or live. Each run owns its stop/wakeup state, so a
        # stop can never leak into a later run (see RunState).
        self._run: Optional[RunState] = None
        # Makes the stop-versus-reservation check atomic with a reservation;
        # it is reentrant so a stop() from a signal handler that interrupts
        # this thread while it holds the lock can't deadlock.
        self._run_lock = threading.RLock()
        # Once any run has been reserved, a stop with no run means the stream
        # is already stopped, so it is dropped instead of aborting whichever
        # run starts next.
        self._started_once = False
        # Before the first run is reserved, a stop means "don't start": it is
        # remembered so a stop() racing the thread that calls run() is not
        # lost.
        self._stop_before_first_run = False
        self._handlers = {channel: {} for channel in _CHANNEL_TYPES.values()}
        self._name = "data"
        self._max_frame_size = 32768
        self._subscription_tasks: set[asyncio.Task] = set()

        self._websocket_params = {
            "ping_interval": 10,
            "ping_timeout": 180,
            "max_queue": 1024,
        }

        if websocket_params:
            self._websocket_params = websocket_params

    def _reconnect_delay(self, retries: int) -> float:
        """Computes the delay before the next reconnection attempt.

        Args:
            retries (int): The number of consecutive failed attempts (>= 1).

        Returns:
            float: The number of seconds to wait before retrying.
        """
        return reconnect_delay(
            retries, self._reconnect_min_backoff, self._reconnect_max_backoff
        )

    async def _wait_before_reconnect(self, retries: int, run: RunState) -> None:
        if run.stopping:
            return
        await run.sleep(self._reconnect_delay(retries))

    async def _connect(self) -> None:
        """Attempts to connect to the websocket endpoint.
        If the connection attempt fails a value error is thrown.

        Raises:
            ValueError: Raised if there is an unsuccessful connection
        """

        params = dict(self._websocket_params or {})
        extra_headers = {
            **dict(params.pop("extra_headers", {}) or {}),
            **dict(params.pop("additional_headers", {}) or {}),
            # Protocol/SDK headers always win over caller-supplied values.
            "Content-Type": "application/msgpack",
            "User-Agent": get_default_user_agent(),
        }

        connect_kwargs = {
            "additional_headers": extra_headers,
            **params,
        }

        log.info(f"connecting to {self._endpoint}")
        self._ws = await websockets.connect(
            self._endpoint,
            **connect_kwargs,
        )
        r = await self._ws.recv()
        msg = msgpack.unpackb(r)
        if msg[0]["T"] != "success" or msg[0]["msg"] != "connected":
            raise ValueError("connected message not received")

    async def _auth(self) -> None:
        """Authenticates with API keys after a successful connection is established.

        Raises:
            ValueError: Raised if authentication is unsuccessful
        """
        await self._ws.send(
            msgpack.packb(
                {
                    "action": "auth",
                    "key": self._api_key,
                    "secret": self._secret_key,
                }
            )
        )
        r = await self._ws.recv()
        msg = msgpack.unpackb(r)
        if msg[0]["T"] == "error":
            raise ValueError(msg[0].get("msg", "auth failed"))
        if msg[0]["T"] != "success" or msg[0]["msg"] != "authenticated":
            raise ValueError("failed to authenticate")

    async def _start_ws(self) -> None:
        """Starts up the websocket connection. Attempts to connect to wss endpoint
        and then authenticates with API keys.
        """
        await self._connect()
        await self._auth()
        log.info(f"connected to {self._endpoint}")

    async def close(self) -> None:
        """Closes the websocket connection."""
        tasks = tuple(self._subscription_tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if self._ws:
            try:
                await self._ws.close()
            finally:
                self._ws = None
                self._running = False
        else:
            self._running = False

    async def stop_ws(self) -> None:
        """Signals the websocket connection should close."""
        self.stop()
        await asyncio.sleep(0)

    async def _consume(self, run: Optional[RunState] = None) -> bool:
        """Distributes data from websocket connection to appropriate callbacks.

        Args:
            run (Optional[RunState]): The calling run, as created by
                ``_run_forever()``. Defaults to the live run, or to a fresh
                one for callers that invoke this outside of an actual run.

        Returns:
            bool: True if the loop exited because the connection went stale (no
            market data received within ``data_timeout``) and should be reconnected;
            False if it exited because a stop was requested.
        """
        loop = asyncio.get_running_loop()
        if run is None:
            run = self._run or RunState(loop)
        last_data_time = loop.time()
        self._data_received = False
        while True:
            if run.stopping:
                await self.close()
                return False
            else:
                receive_timeout = 5.0
                if self._data_timeout is not None:
                    elapsed = loop.time() - last_data_time
                    if elapsed >= self._data_timeout:
                        log.warning(
                            "no data received on %s stream for %.1fs, reconnecting",
                            self._name,
                            self._data_timeout,
                        )
                        await self.close()
                        return True
                    receive_timeout = min(receive_timeout, self._data_timeout - elapsed)
                try:
                    r = await asyncio.wait_for(self._ws.recv(), receive_timeout)
                    msgs = msgpack.unpackb(r)
                    for msg in msgs:
                        # Only actual market data resets the staleness clock and
                        # counts toward recovery; control frames (subscription
                        # acks, errors) must not, otherwise a subscribed-but-mute
                        # stream would look healthy and the escalating backoff
                        # would never engage.
                        is_market_data = _is_market_data(msg)
                        if msg.get("T") in _CHANNEL_TYPES and not is_market_data:
                            continue
                        if is_market_data:
                            self._data_received = True
                        await self._dispatch(msg)
                        if is_market_data:
                            last_data_time = loop.time()
                except asyncio.TimeoutError:
                    # ws.recv is hanging when no data is received. by using
                    # wait_for we break when no data is received, allowing us
                    # to break the loop when needed
                    pass

    def _cast(self, msg: Dict) -> Union[BaseModel, RawData]:
        """Parses data from websocket message if raw_data is False, otherwise
        returns the raw websocket message.

        Args:
            msg (Dict): The message containing market data

        Returns:
            Union[BaseModel, RawData]: The raw or parsed message
        """
        if self._raw_data:
            return msg
        msg_type = msg.get("T")
        if "t" in msg:
            msg["t"] = msg["t"].to_datetime()
        if msg_type == _MsgType.NEWS:
            msg["created_at"] = msg["created_at"].to_datetime()
            msg["updated_at"] = msg["updated_at"].to_datetime()
            # The API always sends "symbols" (possibly []), but normalize
            # defensively here rather than loosening the shared News model,
            # which is also used by the strict historical REST client.
            msg.setdefault("symbols", [])
            return News(msg)
        if "S" not in msg:
            return msg
        if msg_type == _MsgType.TRADE:
            return Trade(msg["S"], msg)
        if msg_type == _MsgType.QUOTE:
            return Quote(msg["S"], msg)
        if msg_type == _MsgType.ORDERBOOK:
            return Orderbook(msg["S"], msg)
        if msg_type in (_MsgType.BAR, _MsgType.UPDATED_BAR, _MsgType.DAILY_BAR):
            return Bar(msg["S"], msg)
        if msg_type == _MsgType.STATUS:
            return TradingStatus(msg["S"], msg)
        if msg_type == _MsgType.CORRECTION:
            return TradeCorrection(msg["S"], msg)
        if msg_type == _MsgType.CANCEL_ERROR:
            return TradeCancel(msg["S"], msg)
        return msg

    async def _dispatch(self, msg: Dict) -> None:
        """Distributes the message from websocket connection to the appropriate handler.

        Args:
            msg (Dict): The message from the websocket connection
        """
        msg_type = msg.get("T")
        if msg_type == _MsgType.SUBSCRIPTION:
            sub = [f"{k}: {msg.get(k, [])}" for k in self._handlers if msg.get(k)]
            log.info(f'subscribed to {", ".join(sub)}')
            return

        if msg_type == _MsgType.ERROR:
            log.error(f'error: {msg.get("msg")} ({msg.get("code")})')
            return

        if msg_type == _MsgType.NEWS:
            # Missing or empty symbols -> wildcard so unsymbolized/global news
            # still reaches the "*" handler under both raw and parsed modes.
            symbols = msg.get("symbols") or ["*"]
            star_handler_called = False
            handlers_to_call = []
            news = self._cast(msg)
            news_handlers = self._handlers[_CHANNEL_TYPES[_MsgType.NEWS]]
            for symbol in set(symbols):
                if symbol in news_handlers:
                    handler = news_handlers.get(symbol)
                elif not star_handler_called:
                    handler = news_handlers.get("*")
                    star_handler_called = True
                else:
                    handler = None
                if handler:
                    handlers_to_call.append(handler(news))
            if handlers_to_call:
                await asyncio.gather(*handlers_to_call)
            return

        channel = _CHANNEL_TYPES.get(msg_type)
        if not channel:
            return
        symbol = msg.get("S")
        handler = self._handlers[channel].get(symbol, self._handlers[channel].get("*"))
        if handler:
            await handler(self._cast(msg))

    def _subscribe(
        self, handler: Callable, symbols: Tuple[str], handlers: Dict
    ) -> None:
        """Subscribes a coroutine callback function to receive data for a tuple of symbols

        Args:
            handler (Callable): The coroutine callback function to receive data
            symbols (Tuple[str]): The tuple containing the symbols to be subscribed to
            handlers (Dict): The dictionary of coroutine callback functions keyed by symbol
        """
        self._ensure_coroutine(handler)
        for symbol in symbols:
            handlers[symbol] = handler
        self._wake_subscription_wait()
        if self._running:
            send_subscription(
                self._send_subscribe_msg(), self._loop, self._subscription_tasks, log
            )

    async def _send_subscribe_msg(self) -> None:
        msg = defaultdict(list)
        for k, v in self._handlers.items():
            if k not in _NON_MARKET_DATA_CHANNELS and v:
                for s in v.keys():
                    msg[k].append(s)
        msg["action"] = "subscribe"
        bs = msgpack.packb(msg)
        frames = (
            bs[i : i + self._max_frame_size]
            for i in range(0, len(bs), self._max_frame_size)
        )
        await self._ws.send(frames)

    def _unsubscribe(self, channel: str, symbols: List[str]) -> None:
        # Remove handlers even when close() cancels this send. Leaving them
        # would make the next connect subscribe to symbols the caller dropped.
        try:
            if self._running:
                send_subscription(
                    self._send_unsubscribe_msg(channel, symbols),
                    self._loop,
                    self._subscription_tasks,
                    log,
                )
        finally:
            for symbol in symbols:
                self._handlers[channel].pop(symbol, None)

    async def _send_unsubscribe_msg(self, channel: str, symbols: List[str]) -> None:
        if symbols:
            await self._ws.send(
                msgpack.packb(
                    {
                        "action": "unsubscribe",
                        channel: symbols,
                    }
                )
            )

    def _has_market_subscription(self) -> bool:
        return any(
            handlers
            for channel, handlers in self._handlers.items()
            if channel not in _NON_MARKET_DATA_CHANNELS
        )

    def _wake_subscription_wait(self) -> None:
        """Wake the startup wait from this thread or another one."""
        run = self._run
        if run is not None:
            run.wake()

    async def _wait_for_market_subscription(self, run: RunState) -> bool:
        """Block until a market-data subscription exists.

        Args:
            run (RunState): The calling run, as created by ``_run_forever()``.

        Returns False when stop was requested first. The wait is an event,
        not a polling sleep, so an idle stream does not stay runnable.
        """
        while True:
            run.changed.clear()
            if run.stopping:
                return False
            if self._has_market_subscription():
                return True
            await run.changed.wait()

    def _run_forever(self) -> Coroutine[Any, Any, None]:
        """Starts event loop for receiving data from websocket connection and handles
        distributing messages

        Returns the coroutine to await. Not itself a coroutine function so the
        run is reserved as soon as this is called: a stop() issued right after
        ``create_task(stream._run_forever())``, before the task has run its
        first line, then stops this run instead of being dropped as a stop
        between runs.
        """
        return self._drive_run(self._reserve_run())

    def _reserve_run(self) -> RunState:
        run = RunState()
        with self._run_lock:
            # Publish the run before consuming the pre-start flag, so a stop()
            # that re-enters from a signal handler partway through this block
            # either sets the flag before it is read or finds the run.
            self._run = run
            if self._stop_before_first_run:
                run.request_stop()
                self._stop_before_first_run = False
            self._started_once = True
        return run

    async def _drive_run(self, run: RunState) -> None:
        loop = asyncio.get_running_loop()
        # Binding the loop lets stop() wake this run's waiters; a stop issued
        # before this point is still seen, as every wait checks stopping first.
        run.loop = loop
        self._loop = loop
        try:
            # do not start the websocket connection until we subscribe to something
            if not await self._wait_for_market_subscription(run):
                return
            log.info(f"started {self._name} stream")
            self._running = False
            retries = 0
            while True:
                try:
                    if run.stopping:
                        # when signaling to stop, this is how we break run_forever
                        log.info("{} stream stopped".format(self._name))
                        return
                    if not self._running:
                        log.info("starting {} websocket connection".format(self._name))
                        self._data_received = False
                        await self._start_ws()
                        await self._send_subscribe_msg()
                        self._running = True
                    stale = await self._consume(run)
                    if stale:
                        if self._data_received:
                            retries = 0
                        retries += 1
                        # A reconnect forced by data-staleness hits the same
                        # single-connection / slow-reap window as an error reconnect,
                        # so back off here too instead of reconnecting immediately.
                        # All consecutive reconnect failures share this counter;
                        # actual market data resets it.
                        await self._wait_before_reconnect(retries, run)
                except websockets.WebSocketException as wse:
                    await self.close()
                    self._running = False
                    if self._data_received:
                        retries = 0
                    retries += 1
                    log.warning(
                        "data websocket error, restarting connection: " + str(wse)
                    )
                    await self._wait_before_reconnect(retries, run)
                except (asyncio.TimeoutError, OSError) as e:
                    if self._running:
                        # Once the session is up an OSError or timeout comes from
                        # user code (a handler writing to a file, for example), not
                        # from the connection, so report it and keep the socket.
                        log.exception(f"error during websocket communication: {str(e)}")
                        if self._data_received:
                            retries = 0
                    else:
                        # Handshake timeouts, DNS failures, refused or reset
                        # connections are transient and retried below. Reporting
                        # them through the catch-all branch printed a traceback
                        # (with the chained asyncio.CancelledError of the abandoned
                        # handshake) on every retry, so treat them like any other
                        # reconnectable error.
                        await self.close()
                        retries += 1
                        log.warning(
                            "websocket connection error, restarting connection: "
                            + str(e)
                        )
                        await self._wait_before_reconnect(retries, run)
                except Exception as e:
                    if isinstance(e, ValueError) and "insufficient subscription" in str(
                        e
                    ):
                        await self.close()
                        log.exception(f"error during websocket communication: {str(e)}")
                        return
                    log.exception(f"error during websocket communication: {str(e)}")
                    if not self._running:
                        # Close any half-open socket from a failed connect/auth so
                        # abandoned sessions do not keep consuming the
                        # single-connection slot and cause HTTP 429s.
                        await self.close()
                        retries += 1
                        await self._wait_before_reconnect(retries, run)
                    elif self._data_received:
                        retries = 0
                finally:
                    await asyncio.sleep(0)
        finally:
            # A stop() that already picked up this run only ever touches this
            # run's state, so nothing can leak into the next run.
            if self._run is run:
                self._run = None

    async def _run_with_duration(self, duration: timedelta) -> None:
        async def _stop_after_duration() -> None:
            await asyncio.sleep(duration.total_seconds())
            self.stop()

        timer_task = asyncio.create_task(_stop_after_duration())
        try:
            await self._run_forever()
        finally:
            timer_task.cancel()
            try:
                await timer_task
            except asyncio.CancelledError:
                pass

    def run(self, duration: Optional[timedelta] = None) -> None:
        """Starts up the websocket connection's event loop.

        Args:
            duration (Optional[timedelta]): Optional maximum duration to run the
                stream before stopping gracefully. If None, runs until stopped.
        """
        if duration is not None and duration.total_seconds() <= 0:
            raise ValueError("duration must be positive")
        try:
            if duration is not None:
                asyncio.run(self._run_with_duration(duration))
            else:
                asyncio.run(self._run_forever())
        except KeyboardInterrupt:
            print("keyboard interrupt, bye")
            pass

    def stop(self) -> None:
        """Stops the websocket connection.

        Safe to call from any thread, including from a handler running on the
        stream's own loop: it never blocks. It stops the run from the latest
        ``_run_forever()`` call even if that run hasn't begun yet. Called before
        the stream has ever run, it keeps the first run from starting; called
        between runs, it is a no-op, since the stream is already stopped.
        """
        with self._run_lock:
            run = self._run
            if run is None:
                if not self._started_once:
                    self._stop_before_first_run = True
                return
        # The stop is visible as soon as request_stop() returns, so a waiter
        # woken by an earlier subscribe() already sees it when it resumes.
        run.request_stop()
        run.wake()

    def _ensure_coroutine(self, handler: Callable) -> None:
        """Checks if a method is an asyncio coroutine method

        Args:
            handler (Callable): A method to be checked for coroutineness

        Raises:
            ValueError: Raised if the input method is not a coroutine
        """
        if not inspect.iscoroutinefunction(handler):
            raise ValueError("handler must be a coroutine function")
