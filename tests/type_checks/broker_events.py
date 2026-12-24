"""Static regression checks for closing Broker event streams early."""

from contextlib import closing

from typing_extensions import assert_type

from alpaca.broker.client import BrokerClient
from alpaca.broker.models import StreamEvent


def close_event_streams(client: BrokerClient, include_event_id: bool) -> None:
    with closing(client.get_trade_events(api_version="v2")) as trades:
        for trade in trades:
            assert_type(trade, str)
            break

    with closing(
        client.get_trade_events(include_event_id=True, api_version="v2")
    ) as trades_with_cursors:
        assert_type(next(trades_with_cursors), StreamEvent)

    with closing(
        client.get_journal_events(include_event_id=include_event_id)
    ) as journals:
        assert_type(next(journals), str | StreamEvent)

    with closing(client.get_account_status_events()) as accounts:
        assert_type(next(accounts), str)

    with closing(client.get_transfer_events(include_event_id=True)) as transfers:
        assert_type(next(transfers), StreamEvent)

    with closing(client.get_non_trading_activity_events()) as activities:
        assert_type(next(activities), str)
