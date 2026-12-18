# mypy: enable-error-code="deprecated"
"""Static type-check fixture for the ``generated`` overloads and the subclass shapes.

This module is checked by mypy (``make typecheck`` and CI), never imported or
collected by pytest: the functions below are only type-checked, not executed.

Each client method that takes ``generated`` declares three overloads:

- no flag, or ``generated=False``: the deprecated model. The overload is marked
  ``@deprecated``, so type checkers flag the call. The
  ``# type: ignore[deprecated]`` comments below fail the run through
  ``warn_unused_ignores`` if that marker is dropped.
- ``generated=True``: the OpenAPI-generated model, not flagged.
- ``generated=<bool variable>``: the union of both, not flagged.
"""

from typing import List, Optional, Union

from typing_extensions import assert_type

from alpaca.broker.client import BrokerClient

# Imported as a module: mypy checks `from ... import Asset as BrokerAsset` against the
# deprecated Trading `Asset` this module also imports, and flags it.
from alpaca.broker import models as broker_models
from alpaca.common import RawData
from alpaca.trading.client import TradingClient
from alpaca.trading.models import (
    Account,
    AccountConfigurations,
    Assets,
    LegacyCalendarDay,
    LegacyClock,
)

# The deprecated models the default calls return; importing them is flagged too.
from alpaca.trading.models import AccountConfiguration  # type: ignore[deprecated]
from alpaca.trading.models import Asset  # type: ignore[deprecated]
from alpaca.trading.models import Calendar  # type: ignore[deprecated]
from alpaca.trading.models import Clock  # type: ignore[deprecated]
from alpaca.trading.models import TradeAccount  # type: ignore[deprecated]


def trading_account(client: TradingClient) -> None:
    # No flag: the deprecated TradeAccount is a subclass of Account, so code can
    # already be written against Account. Naming TradeAccount is what gets flagged.
    account = client.get_account()
    assert_type(account, Union[TradeAccount, RawData])
    if not isinstance(account, dict):
        migrated: Account = account
        assert_type(migrated.cash, Optional[str])


def trading_account_configurations(
    client: TradingClient, config: AccountConfigurations
) -> None:
    # No flag: the deprecated AccountConfiguration is a subclass of AccountConfigurations.
    fetched = client.get_account_configurations()
    assert_type(fetched, Union[AccountConfiguration, RawData])
    updated = client.set_account_configurations(config)
    assert_type(updated, Union[AccountConfiguration, RawData])
    if not isinstance(fetched, dict) and not isinstance(updated, dict):
        migrated: AccountConfigurations = fetched
        migrated = updated


def trading_assets_clock_calendar(client: TradingClient, flag: bool) -> None:
    assert_type(client.get_all_assets(), Union[List[Asset], RawData])  # type: ignore[deprecated]
    assert_type(client.get_all_assets(generated=True), Union[List[Assets], RawData])
    assert_type(
        client.get_all_assets(generated=flag),
        Union[List[Asset], List[Assets], RawData],
    )
    assert_type(client.get_asset("AAPL"), Union[Asset, RawData])  # type: ignore[deprecated]
    assert_type(client.get_asset("AAPL", generated=True), Union[Assets, RawData])
    assert_type(client.get_asset("AAPL", generated=flag), Union[Asset, Assets, RawData])
    # No flag: the deprecated Clock is a subclass of LegacyClock.
    clock = client.get_clock()
    assert_type(clock, Union[Clock, RawData])
    if not isinstance(clock, dict):
        migrated: LegacyClock = clock
        assert_type(migrated.is_open, bool)
    assert_type(client.get_calendar(), Union[List[Calendar], RawData])  # type: ignore[deprecated]
    assert_type(
        client.get_calendar(generated=True),
        Union[List[LegacyCalendarDay], RawData],
    )
    assert_type(
        client.get_calendar(generated=flag),
        Union[List[Calendar], List[LegacyCalendarDay], RawData],
    )


def broker_trade_configuration(
    client: BrokerClient, config: broker_models.AccountConfigurations
) -> None:
    # No flag: the result is the deprecated TradeAccountConfiguration and also the
    # Broker API's AccountConfigurations.
    account_id = "00000000-0000-0000-0000-000000000000"
    fetched = client.get_trade_configuration_for_account(account_id)
    updated = client.update_trade_configuration_for_account(account_id, config)
    if not isinstance(fetched, dict) and not isinstance(updated, dict):
        legacy: AccountConfiguration = fetched
        migrated: broker_models.AccountConfigurations = fetched
        migrated = updated


def broker_assets_clock_calendar(client: BrokerClient, flag: bool) -> None:
    assert_type(client.get_all_assets(), Union[List[Asset], RawData])  # type: ignore[deprecated]
    assert_type(
        client.get_all_assets(generated=True), Union[List[broker_models.Asset], RawData]
    )
    assert_type(
        client.get_all_assets(generated=flag),
        Union[List[Asset], List[broker_models.Asset], RawData],
    )
    assert_type(client.get_asset("AAPL"), Union[Asset, RawData])  # type: ignore[deprecated]
    assert_type(
        client.get_asset("AAPL", generated=True), Union[broker_models.Asset, RawData]
    )
    assert_type(
        client.get_asset("AAPL", generated=flag),
        Union[Asset, broker_models.Asset, RawData],
    )
    # No flag: the result is the deprecated Clock and also the Broker API's LegacyClock.
    clock = client.get_clock()
    if not isinstance(clock, dict):
        legacy: Clock = clock
        migrated: broker_models.LegacyClock = clock
    assert_type(client.get_calendar(), Union[List[Calendar], RawData])  # type: ignore[deprecated]
    assert_type(
        client.get_calendar(generated=True),
        Union[List[broker_models.LegacyCalendarDay], RawData],
    )
    assert_type(
        client.get_calendar(generated=flag),
        Union[List[Calendar], List[broker_models.LegacyCalendarDay], RawData],
    )
