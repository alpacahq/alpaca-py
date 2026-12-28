import asyncio
import threading
import time
from unittest.mock import AsyncMock, patch

import pytest

from alpaca.common.utils import get_default_user_agent
from alpaca.trading.models import TradeUpdate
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


@pytest.mark.parametrize(
    "msg",
    [
        {"stream": "trade_updates"},
        {"stream": "trade_updates", "data": None},
        {"stream": "trade_updates", "data": "invalid"},
        {"stream": "trade_updates", "data": []},
        {"stream": "trade_updates", "data": 123},
    ],
)
def test_cast_missing_or_non_dict_data_raises_value_error(
    trading_stream: TradingStream, msg: dict
):
    with pytest.raises(ValueError, match="trade_updates message missing data payload"):
        trading_stream._cast(msg)


@pytest.mark.asyncio
async def test_dispatch_malformed_trade_update_raises_value_error(
    trading_stream: TradingStream,
):
    handler = AsyncMock()
    trading_stream.subscribe_trade_updates(handler)

    with pytest.raises(ValueError, match="trade_updates message missing data payload"):
        await trading_stream._dispatch({"stream": "trade_updates", "data": None})

    handler.assert_not_called()


def test_cast_raw_data_returns_message_when_data_missing():
    stream = TradingStream("key-id", "secret-key", paper=True, raw_data=True)
    msg = {"stream": "trade_updates"}
    assert stream._cast(msg) is msg


def test_cast_valid_trade_update_returns_model(trading_stream: TradingStream):
    msg = {
        "stream": "trade_updates",
        "data": {
            "timestamp": "2025-01-01T11:11:11.123456Z",
            "event": "accepted",
            "order": {
                "id": "61e69015-8549-4bfd-b9c3-01e75843f47d",
                "client_order_id": "eb9e2aaa-f71a-4f51-b5b4-52a6c565dad4",
                "created_at": "2025-01-01T11:11:11.123456Z",
                "updated_at": "2025-01-01T11:11:11.123456Z",
                "submitted_at": "2025-01-01T11:11:11.123456Z",
                "order_class": "simple",
                "time_in_force": "day",
                "status": "accepted",
                "extended_hours": False,
            },
        },
    }
    result = trading_stream._cast(msg)
    assert isinstance(result, TradeUpdate)
    assert result.event == "accepted"
