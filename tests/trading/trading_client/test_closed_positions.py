from datetime import datetime, timezone

import pytest

from alpaca.common.enums import BaseURL
from alpaca.trading.client import TradingClient
from alpaca.trading.models import ClosedPosition
from alpaca.trading.requests import GetClosedPositionsRequest

URL = f"{BaseURL.TRADING_PAPER.value}/v2/account/activities"


def fill(side, qty, price, symbol="AAPL", time="2024-03-04T15:00:00Z"):
    return {
        "id": f"{time}::fill",
        "activity_type": "FILL",
        "transaction_time": time,
        "symbol": symbol,
        "side": side,
        "qty": str(qty),
        "price": str(price),
    }


def share_change(activity_type, qty, symbol="AAPL", date="2024-03-05", **extra):
    return {
        "id": f"{activity_type}::{qty}",
        "activity_type": activity_type,
        "date": date,
        "net_amount": "0",
        "symbol": symbol,
        "qty": str(qty),
        **extra,
    }


@pytest.fixture
def closed(reqmock, trading_client: TradingClient):
    """Serves the activities and returns {symbol: (realized_pl, is_complete)}."""

    def run(*activities, **filters):
        reqmock.get(URL, json=list(activities))
        result = trading_client.get_all_closed_positions(
            GetClosedPositionsRequest(**filters)
        )
        assert all(isinstance(position, ClosedPosition) for position in result)
        return {p.symbol: (p.realized_pl, p.is_complete) for p in result}

    return run


def test_profit_and_loss_per_symbol(closed):
    assert closed(
        fill("buy", 10, 100),
        fill("buy", 5, 20, symbol="AMC"),
        fill("sell", 10, 190),
        fill("sell", 5, 0.5, symbol="AMC"),
        fill("buy", 1, 50, symbol="HELD"),
    ) == {"AAPL": (900.0, True), "AMC": (-97.5, True)}


def test_no_activities(closed):
    assert closed() == {}


def test_partial_close_sells_the_oldest_shares_first(closed):
    assert closed(
        fill("buy", 10, 100), fill("buy", 10, 200), fill("sell", 15, 210)
    ) == {"AAPL": (1150.0, True)}


def test_fractional_shares_do_not_pick_up_float_errors(closed):
    assert closed(
        fill("buy", "0.1", 100),
        fill("buy", "0.2", 100),
        fill("sell", "0.3", "100.1"),
    ) == {"AAPL": (0.03, True)}


def test_short_position(closed):
    assert closed(
        fill("sell_short", 10, 50), fill("buy", 4, 40), fill("buy", 6, 55)
    ) == {"AAPL": (10.0, True)}


def test_buying_through_a_short_opens_a_long(closed):
    assert closed(
        fill("sell_short", 10, 50), fill("buy", 15, 40), fill("sell", 5, 42)
    ) == {"AAPL": (110.0, True)}


@pytest.mark.parametrize(
    "rows",
    [[30], [-10, 40], [40, -10]],
    ids=["added shares", "remove then add", "add then remove"],
)
def test_forward_split(closed, rows):
    assert closed(
        fill("buy", 10, 400),
        *[share_change("SPLIT", qty) for qty in rows],
        fill("sell", 40, 120),
    ) == {"AAPL": (800.0, True)}


def test_reverse_split(closed):
    assert closed(
        fill("buy", 33, 7),
        share_change("SPLIT", -33),
        share_change("SPLIT", "1.65"),
        fill("sell", "1.65", 150),
    ) == {"AAPL": (16.5, True)}


def test_split_with_a_repeating_ratio_leaves_no_shares_behind(closed):
    # 3 shares become 7, held in two lots
    result = closed(
        fill("buy", 1, 7),
        fill("buy", 2, 7),
        share_change("SPLIT", 4),
        fill("sell", 7, 3),
        fill("buy", 1, 10),
        fill("sell", 1, 12),
    )
    assert result["AAPL"] == (pytest.approx(2.0), True)


def test_split_of_a_short_position(closed):
    assert closed(
        fill("sell_short", 10, 400),
        share_change("SPLIT", 10),
        share_change("SPLIT", -40),
        fill("buy", 40, 90),
    ) == {"AAPL": (400.0, True)}


def test_cusip_change_keeps_the_cost(closed):
    assert closed(
        fill("buy", 10, 10),
        share_change("NC", -10),
        share_change("NC", 10),
        fill("sell", 10, 12),
    ) == {"AAPL": (20.0, True)}


def test_symbol_change_is_reported_as_incomplete(closed):
    assert closed(
        fill("buy", 10, 10, symbol="FB"),
        share_change("NC", -10, symbol="FB"),
        share_change("NC", 10, symbol="META"),
        fill("sell", 10, 12, symbol="META"),
    ) == {"META": (0.0, False)}


def test_transferred_shares_are_left_out(closed):
    assert closed(
        fill("buy", 10, 10), share_change("ACATS", 5), fill("sell", 15, 12)
    ) == {"AAPL": (20.0, False)}


def test_shares_moved_out_are_not_sold_later(closed):
    assert closed(
        fill("buy", 10, 10),
        share_change("JNLS", -10),
        fill("buy", 5, 20),
        fill("sell", 5, 21),
    ) == {"AAPL": (5.0, False)}


def test_separate_transfers_do_not_cancel_each_other(closed):
    assert closed(
        fill("buy", 10, 10),
        share_change("ACATS", -10),
        share_change("ACATS", 10, date="2024-04-05"),
        fill("sell", 10, 12),
    ) == {"AAPL": (0.0, False)}


@pytest.mark.parametrize(
    "first, second",
    [({"group_id": "a"}, {"group_id": "b"}), ({}, {"date": "2024-04-05"})],
    ids=["group_id", "date"],
)
def test_separate_symbol_changes_do_not_cancel_each_other(closed, first, second):
    assert closed(
        fill("buy", 10, 10),
        share_change("NC", -10, **first),
        share_change("NC", 10, **second),
        fill("sell", 10, 12),
    ) == {"AAPL": (0.0, False)}


def test_transferred_shares_are_sold_in_order(closed):
    # The transferred shares are the oldest, so the first sale has no known cost
    activities = [
        share_change("ACATS", 10),
        fill("buy", 10, 100),
        fill("sell", 10, 110),
    ]
    assert closed(*activities) == {"AAPL": (0.0, False)}
    assert closed(*activities, fill("sell", 10, 130)) == {"AAPL": (300.0, False)}


def test_split_counts_transferred_shares(closed):
    # 10 bought and 10 transferred, then 2:1
    assert closed(
        fill("buy", 10, 100),
        share_change("ACATS", 10),
        share_change("SPLIT", 20),
        fill("sell", 20, 60),
    ) == {"AAPL": (200.0, False)}


def test_transfer_after_the_last_fill_is_incomplete(closed):
    assert closed(
        fill("buy", 10, 10), fill("sell", 10, 12), share_change("ACATS", 5)
    ) == {"AAPL": (20.0, False)}


def test_symbol_change_after_the_last_fill_is_incomplete(closed):
    assert closed(fill("buy", 10, 10), fill("sell", 5, 12), share_change("NC", -5)) == {
        "AAPL": (10.0, False)
    }


def test_merger_with_cash_does_not_keep_the_cost(closed):
    assert closed(
        fill("buy", 10, 10),
        share_change("MA", 0),
        share_change("MA", -10),
        share_change("MA", 10),
        fill("sell", 10, 12),
    ) == {"AAPL": (0.0, False)}


def test_short_covered_by_a_transfer(closed):
    assert closed(
        fill("sell_short", 10, 50),
        share_change("JNLS", 15),
        fill("sell", 5, 60),
    ) == {"AAPL": (0.0, False)}


def test_sale_without_a_known_purchase_is_not_a_short(closed):
    assert closed(fill("sell", 10, 50), fill("buy", 1, 10), fill("sell", 1, 11)) == {
        "AAPL": (1.0, False)
    }


def test_option_contracts_are_left_out(closed):
    option = "AAPL240621C00190000"
    assert (
        closed(fill("buy", 1, 2, symbol=option), fill("sell", 1, 3, symbol=option))
        == {}
    )


def test_symbols_filter(closed):
    assert closed(
        fill("buy", 1, 1),
        fill("sell", 1, 2),
        fill("buy", 1, 1, symbol="AMC"),
        fill("sell", 1, 2, symbol="AMC"),
        symbols=["AMC"],
    ) == {"AMC": (1.0, True)}


@pytest.mark.parametrize("tzinfo", [None, timezone.utc])
def test_after_still_uses_the_cost_of_earlier_shares(closed, reqmock, tzinfo):
    assert closed(
        fill("buy", 10, 10, time="2023-01-03T15:00:00Z"),
        fill("sell", 5, 11, time="2023-06-01T15:00:00Z"),
        fill("sell", 5, 14, time="2024-06-01T15:00:00.123Z"),
        after=datetime(2024, 1, 1, tzinfo=tzinfo),
    ) == {"AAPL": (20.0, True)}
    assert "after" not in reqmock.last_request.qs


def test_until_is_sent_to_the_api(closed, reqmock):
    closed(until=datetime(2024, 1, 1))
    assert reqmock.last_request.qs["until"] == ["2024-01-01t00:00:00+00:00"]


def test_reads_every_page_once(reqmock, trading_client: TradingClient):
    first = [dict(fill("buy", 1, 10), id=f"id-{i}") for i in range(100)]
    reqmock.get(URL, [{"json": first}, {"json": [fill("sell", 100, 11)]}])

    result = trading_client.get_all_closed_positions()

    assert [p.realized_pl for p in result] == [100.0]
    assert reqmock.call_count == 2
    query = reqmock.request_history[0].qs
    assert query["direction"] == ["asc"]
    assert query["page_size"] == ["100"]
    assert query["activity_types"][0].startswith("fill,split,")
    assert "page_token" not in query
    assert reqmock.last_request.qs["page_token"] == ["id-99"]


def test_raw_data_returns_dicts(reqmock):
    reqmock.get(URL, json=[fill("buy", 1, 10), fill("sell", 1, 12)])
    client = TradingClient("key-id", "secret-key", raw_data=True)

    assert client.get_all_closed_positions() == [
        {"symbol": "AAPL", "realized_pl": 2.0, "is_complete": True}
    ]
