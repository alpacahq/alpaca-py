import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import msgpack

import pytest

from alpaca.data.live.news import NewsDataStream


@pytest.mark.parametrize("raw_data", [True, False])
def test_news_dispatch_calls_each_handler_once_per_article(raw_data):
    stream = NewsDataStream("test-key", "test-secret", raw_data=raw_data)
    shared_handler = AsyncMock()
    other_handler = AsyncMock()
    stream.subscribe_news(shared_handler, "AAPL", "MSFT", "*")
    stream.subscribe_news(other_handler, "NVDA")
    timestamp = msgpack.Timestamp.from_datetime(datetime.now(timezone.utc))
    message = {
        "T": "n",
        "id": 1,
        "headline": "Market news",
        "summary": "",
        "author": "Test",
        "created_at": timestamp,
        "updated_at": timestamp,
        "content": "",
        "url": "https://example.com/news",
        "symbols": ["AAPL", "MSFT", "NVDA", "AMD"],
        "source": "test",
    }

    asyncio.run(stream._dispatch(message))

    shared_handler.assert_awaited_once()
    other_handler.assert_awaited_once()
