from datetime import datetime, timezone

from alpaca.data.models.bars import BarSet
from alpaca.data.models.corporate_actions import CorporateActionsSet
from alpaca.data.models.news import NewsSet
from alpaca.data.models.quotes import QuoteSet
from alpaca.data.models.trades import TradeSet


def test_tradeset_with_news_symbol_uses_symbol_timestamp_index():
    trade_set = TradeSet(
        {
            "news": [
                {
                    "t": "2024-01-02T15:00:00Z",
                    "p": 100.5,
                    "s": 10,
                    "i": 12345,
                }
            ]
        }
    )

    df = trade_set.df

    assert df.index.names == ["symbol", "timestamp"]
    assert list(df.index) == [
        ("news", datetime(2024, 1, 2, 15, 0, tzinfo=timezone.utc))
    ]
    assert "id" in df.columns
    assert df["id"].iloc[0] == 12345


def test_newsset_df_uses_id_index():
    news_set = NewsSet(
        {
            "news": [
                {
                    "id": 40432158,
                    "headline": "headline",
                    "author": "John",
                    "created_at": "2024-08-18T20:15:44Z",
                    "updated_at": "2024-08-18T20:15:44Z",
                    "summary": "summary",
                    "content": "",
                    "url": "https://example.com",
                    "symbols": ["AAPL"],
                    "source": "source",
                }
            ]
        }
    )

    df = news_set.df

    assert df.index.names == ["id"]
    assert df.index.tolist() == [40432158]


def test_empty_newsset_df_is_empty():
    news_set = NewsSet({"news": []})
    assert news_set.df.empty


def test_other_datasets_df_index_unchanged():
    bar_set = BarSet(
        {
            "news": [
                {
                    "t": "2024-01-02T15:00:00Z",
                    "o": 10.0,
                    "h": 11.0,
                    "l": 9.5,
                    "c": 10.5,
                    "v": 100,
                    "n": 5,
                    "vw": 10.2,
                }
            ]
        }
    )
    assert bar_set.df.index.names == ["symbol", "timestamp"]

    quote_set = QuoteSet(
        {
            "news": [
                {
                    "t": "2024-01-02T15:00:00Z",
                    "bp": 10.0,
                    "bs": 1,
                    "ap": 10.5,
                    "as": 2,
                }
            ]
        }
    )
    assert quote_set.df.index.names == ["symbol", "timestamp"]

    ca_set = CorporateActionsSet(
        {
            "cash_dividends": [
                {
                    "id": "00000000-0000-0000-0000-000000000001",
                    "symbol": "AAPL",
                    "cusip": "037833100",
                    "rate": 0.25,
                    "special": False,
                    "foreign": False,
                    "process_date": "2024-01-02",
                    "ex_date": "2024-01-01",
                }
            ]
        }
    )
    assert ca_set.df.index.names == ["corporate_action_type"]


def test_base_dataset_dict_forwards_kwargs():
    trade_set = TradeSet(
        {
            "AAPL": [
                {
                    "t": "2024-01-02T15:00:00Z",
                    "p": 100.5,
                    "s": 10,
                    "i": 12345,
                }
            ]
        }
    )

    # Default dict() retains None-valued optional fields.
    default_dict = trade_set.dict()
    assert default_dict["AAPL"][0]["exchange"] is None
    assert default_dict["AAPL"][0]["conditions"] is None
    assert default_dict["AAPL"][0]["tape"] is None

    # exclude_none=True omits None-valued optional fields.
    no_none_dict = trade_set.dict(exclude_none=True)
    assert no_none_dict == {
        "AAPL": [
            {
                "symbol": "AAPL",
                "timestamp": datetime(2024, 1, 2, 15, 0, tzinfo=timezone.utc),
                "price": 100.5,
                "size": 10.0,
                "id": 12345,
            }
        ]
    }

    # include / exclude / mode kwargs are also forwarded to model_dump.
    assert trade_set.dict(include={"symbol", "price"}) == {
        "AAPL": [{"symbol": "AAPL", "price": 100.5}]
    }
    assert "id" not in trade_set.dict(exclude={"id"})["AAPL"][0]
    json_dict = trade_set.dict(mode="json", exclude_none=True)
    assert isinstance(json_dict["AAPL"][0]["timestamp"], str)


def test_newsset_dict_forwards_kwargs():
    news_set = NewsSet(
        {
            "news": [
                {
                    "id": 40432158,
                    "headline": "headline",
                    "author": "John",
                    "created_at": "2024-08-18T20:15:44Z",
                    "updated_at": "2024-08-18T20:15:44Z",
                    "summary": "summary",
                    "content": "",
                    "url": None,
                    "symbols": ["AAPL"],
                    "source": "source",
                }
            ]
        }
    )

    dumped = news_set.dict(exclude_none=True)
    assert "url" not in dumped["news"][0]
    assert "images" not in dumped["news"][0]
    assert dumped["news"][0]["id"] == 40432158
