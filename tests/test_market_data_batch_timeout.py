import asyncio
import logging
from unittest.mock import AsyncMock, Mock

import msgpack

from alpaca.common.utils import RunState
from alpaca.data.live.stock import StockDataStream


def test_market_data_callback_timeout_preserves_remaining_batch(caplog):
    stream = StockDataStream("test-key", "test-secret", raw_data=True)
    batch = [{"T": "t", "S": "AAPL"}, {"T": "t", "S": "MSFT"}]
    received = []

    async def on_trade(trade):
        received.append(trade["S"])
        if trade["S"] == "AAPL":
            raise asyncio.TimeoutError("callback timeout")

    async def receive():
        count = stream._ws.recv.await_count
        if count == 1:
            raise asyncio.TimeoutError("idle socket")
        if count == 2:
            return msgpack.packb(batch)
        stream._run.request_stop()
        return msgpack.packb([])

    stream.subscribe_trades(on_trade, "AAPL", "MSFT")

    async def consume():
        run = RunState(asyncio.get_running_loop())
        stream._run = run
        stream._ws = Mock(recv=AsyncMock(side_effect=receive), close=AsyncMock())
        await stream._consume(run)

    with caplog.at_level(logging.ERROR):
        asyncio.run(consume())

    assert received == ["AAPL", "MSFT"]
    assert caplog.text.count("market data callback timed out") == 1
