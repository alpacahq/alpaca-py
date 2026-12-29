import asyncio
import threading
import time
from unittest.mock import AsyncMock, patch

import pytest

from alpaca.common.utils import get_default_user_agent
from alpaca.trading.stream import TradingStream


@pytest.fixture
def trading_stream() -> TradingStream:
    return TradingStream("key-id", "secret-key", paper=True)


@pytest.mark.asyncio
async def test_connect_sets_user_agent_header(trading_stream: TradingStream):
    """TradingStream should send the same User-Agent format as REST/DataStream."""
    mock_ws = AsyncMock()

    with patch(
        "alpaca.trading.stream.websockets.connect",
        new=AsyncMock(return_value=mock_ws),
    ) as mock_connect:
        await trading_stream._connect()

    _, kwargs = mock_connect.call_args
    assert "additional_headers" in kwargs
    assert "extra_headers" not in kwargs
    headers = kwargs["additional_headers"]
    assert headers["User-Agent"] == get_default_user_agent()


@pytest.mark.asyncio
async def test_connect_preserves_user_agent_when_extra_headers_overridden():
    stream = TradingStream(
        "key-id",
        "secret-key",
        paper=True,
        websocket_params={
            "ping_interval": 10,
            "extra_headers": {"X-Test": "1", "User-Agent": "custom-agent"},
        },
    )
    mock_ws = AsyncMock()

    with patch(
        "alpaca.trading.stream.websockets.connect",
        new=AsyncMock(return_value=mock_ws),
    ) as mock_connect:
        await stream._connect()

    _, kwargs = mock_connect.call_args
    headers = kwargs["additional_headers"]
    assert headers["X-Test"] == "1"
    assert headers["User-Agent"] == get_default_user_agent()


@pytest.mark.asyncio
async def test_websocket_params_merges_defaults_and_does_not_alias():
    """Passing partial websocket_params should keep tuned defaults and avoid aliasing caller dict."""
    caller_params = {"proxy": None}
    stream = TradingStream(
        "key-id", "secret-key", paper=True, websocket_params=caller_params
    )

    assert stream._websocket_params == {
        "ping_interval": 10,
        "ping_timeout": 180,
        "max_queue": 1024,
        "proxy": None,
    }
    assert stream._websocket_params is not caller_params

    caller_params["ping_interval"] = 99
    caller_params["open_timeout"] = 5
    assert stream._websocket_params["ping_interval"] == 10
    assert "open_timeout" not in stream._websocket_params

    mock_ws = AsyncMock()
    with patch(
        "alpaca.trading.stream.websockets.connect",
        new=AsyncMock(return_value=mock_ws),
    ) as mock_connect:
        await stream._connect()

    _, kwargs = mock_connect.call_args
    assert kwargs["ping_interval"] == 10
    assert kwargs["ping_timeout"] == 180
    assert kwargs["max_queue"] == 1024
    assert kwargs["proxy"] is None


@pytest.mark.asyncio
async def test_websocket_params_allows_overriding_defaults_including_none():
    """Callers can override individual default websocket_params, including setting them to None."""
    stream = TradingStream(
        "key-id",
        "secret-key",
        paper=True,
        websocket_params={"ping_interval": None, "ping_timeout": 60, "max_queue": None},
    )

    assert stream._websocket_params == {
        "ping_interval": None,
        "ping_timeout": 60,
        "max_queue": None,
    }

    mock_ws = AsyncMock()
    with patch(
        "alpaca.trading.stream.websockets.connect",
        new=AsyncMock(return_value=mock_ws),
    ) as mock_connect:
        await stream._connect()

    _, kwargs = mock_connect.call_args
    assert kwargs["ping_interval"] is None
    assert kwargs["ping_timeout"] == 60
    assert kwargs["max_queue"] is None


def test_websocket_params_empty_dict_preserves_defaults():
    """Passing an empty dict should keep default websocket_params without aliasing."""
    caller_params = {}
    stream = TradingStream(
        "key-id", "secret-key", paper=True, websocket_params=caller_params
    )

    assert stream._websocket_params == {
        "ping_interval": 10,
        "ping_timeout": 180,
        "max_queue": 1024,
    }
    assert stream._websocket_params is not caller_params
    caller_params["proxy"] = None
    assert "proxy" not in stream._websocket_params


@pytest.mark.asyncio
async def test_run_forever_unblocks_on_subscribe(trading_stream: TradingStream):
    async def mock_handler(data):
        pass

    async def mock_consume_side_effect(_run=None):
        await trading_stream.stop_ws()

    with (
        patch.object(trading_stream, "_start_ws", new_callable=AsyncMock) as mock_start,
        patch.object(
            trading_stream, "_consume", new_callable=AsyncMock
        ) as mock_consume,
    ):
        mock_consume.side_effect = mock_consume_side_effect

        task = asyncio.create_task(trading_stream._run_forever())
        await asyncio.sleep(0.05)
        assert not mock_start.called

        trading_stream.subscribe_trade_updates(mock_handler)
        await asyncio.wait_for(task, timeout=2.0)
        assert mock_start.called


@pytest.mark.asyncio
async def test_run_forever_stops_cleanly_when_no_subscriptions(
    trading_stream: TradingStream,
):
    task = asyncio.create_task(trading_stream._run_forever())
    await asyncio.sleep(0.05)
    await trading_stream.stop_ws()
    await asyncio.wait_for(task, timeout=2.0)


def test_run_forever_unblocks_on_subscribe_cross_thread(trading_stream: TradingStream):
    loop = asyncio.new_event_loop()
    started_event = threading.Event()
    unblocked_event = threading.Event()

    async def mock_start_ws():
        unblocked_event.set()
        await trading_stream.stop_ws()

    async def runner():
        with (
            patch.object(trading_stream, "_start_ws", side_effect=mock_start_ws),
            patch.object(trading_stream, "_consume", new_callable=AsyncMock),
        ):
            started_event.set()
            await trading_stream._run_forever()

    thread = threading.Thread(target=lambda: loop.run_until_complete(runner()))
    thread.start()

    try:
        assert started_event.wait(timeout=2.0)
        for _ in range(100):
            if (
                trading_stream._loop is not None
                and trading_stream._loop.is_running()
                and trading_stream._run is not None
            ):
                break
            time.sleep(0.01)
        else:
            raise AssertionError("stream did not reach the idle wait")
        assert not unblocked_event.is_set()

        async def dummy_handler(data):
            pass

        trading_stream.subscribe_trade_updates(dummy_handler)
        assert unblocked_event.wait(timeout=2.0)
    finally:
        thread.join(timeout=2.0)
        loop.close()


def test_run_forever_stops_cleanly_cross_thread_when_no_subscriptions(
    trading_stream: TradingStream,
):
    loop = asyncio.new_event_loop()
    started_event = threading.Event()

    async def runner():
        with patch.object(
            trading_stream, "_start_ws", new_callable=AsyncMock
        ) as mock_start:
            started_event.set()
            await trading_stream._run_forever()
            assert not mock_start.called

    thread = threading.Thread(target=lambda: loop.run_until_complete(runner()))
    thread.start()

    try:
        assert started_event.wait(timeout=2.0)
        for _ in range(100):
            if (
                trading_stream._loop is not None
                and trading_stream._loop.is_running()
                and trading_stream._run is not None
            ):
                break
            time.sleep(0.01)
        else:
            raise AssertionError("stream did not reach the idle wait")
        asyncio.run(trading_stream.stop_ws())
        thread.join(timeout=2.0)
        assert not thread.is_alive()
    finally:
        if thread.is_alive():
            thread.join(timeout=1.0)
        loop.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        '{"stream": "error", "message": "invalid credentials"}',
        '{"stream": "authorization", "data": null}',
        '{"stream": "authorization", "data": "unauthorized"}',
        "[]",
    ],
)
async def test_auth_raises_value_error_when_data_missing_or_malformed(
    trading_stream: TradingStream, payload: str
):
    mock_ws = AsyncMock()
    mock_ws.recv = AsyncMock(return_value=payload)
    trading_stream._ws = mock_ws

    with pytest.raises(ValueError, match="failed to authenticate"):
        await trading_stream._auth()
