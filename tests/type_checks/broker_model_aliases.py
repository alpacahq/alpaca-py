"""Verify that Broker responses still fit annotations using Trading model names."""

from alpaca.broker.client import BrokerClient
from alpaca.trading.models import Asset, Position


def mutable_assets(client: BrokerClient) -> list[Asset]:
    assets = client.get_all_assets()
    assert isinstance(assets, list)
    return assets


def mutable_positions(client: BrokerClient, account_id: str) -> list[Position]:
    positions = client.get_all_positions_for_account(account_id)
    assert isinstance(positions, list)
    return positions
