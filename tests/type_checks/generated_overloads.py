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

from typing import List, Union

from typing_extensions import assert_type

from alpaca.broker.client import BrokerClient

# Imported as a module: mypy checks `from ... import Asset as BrokerAsset` against the
# deprecated Trading `Asset` this module also imports, and flags it.
from alpaca.broker import models as broker_models
from alpaca.common import RawData
from alpaca.trading.client import TradingClient
from alpaca.trading.models import (
    Assets,
    LegacyCalendarDay,
    LegacyClock,
)

# The deprecated models the default calls return; importing them is flagged too.
from alpaca.trading.models import Asset  # type: ignore[deprecated]
from alpaca.trading.models import Calendar  # type: ignore[deprecated]
from alpaca.trading.models import Clock  # type: ignore[deprecated]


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
