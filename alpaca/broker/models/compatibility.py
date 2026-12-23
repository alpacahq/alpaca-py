"""Broker model exports that share identity with the existing SDK models."""

from typing import TypeAlias, Union

from alpaca.broker._generated.models import (
    AccountConfigurations as _BrokerConfigurations,
)
from alpaca.common._legacy_models import (
    AccountConfiguration as AccountConfiguration,
    AllAccountsPositions as AllAccountsPositions,
    Asset as Asset,
    BaseActivity as BaseActivity,
    Calendar as Calendar,
    Clock as Clock,
    ClosePositionResponse as ClosePositionResponse,
    CorporateActionAnnouncement as CorporateActionAnnouncement,
    NonTradeActivity as NonTradeActivity,
    PortfolioHistory as PortfolioHistory,
    Position as Position,
    TradeActivity as TradeActivity,
    Watchlist as Watchlist,
    _account_configuration_patch_payload as _account_configuration_patch_payload,
)
from alpaca.trading._generated.models import (
    AccountConfigurations as _TradingConfigurations,
)

_AccountConfigurationInput: TypeAlias = Union[
    AccountConfiguration, _BrokerConfigurations, _TradingConfigurations
]
