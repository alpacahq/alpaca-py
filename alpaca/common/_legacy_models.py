"""Shared compatibility models for the Broker and Trading clients.

The Trading models module re-exports these classes. Their fields retain the
original enum and model types.
"""

from datetime import date, datetime
from importlib import import_module as _import_module
from sys import modules as _modules
from typing import Any, Dict, List, Optional, Union
from uuid import UUID

from pydantic import Field, model_validator
from typing_extensions import deprecated as _deprecated

from alpaca.common._deprecation import (
    _BUILDING_FROM_RESPONSE,
    _DEFER_SHARED_MODEL_MODULE,
    warn_on_direct_instantiation as _warn_on_direct_instantiation,
)
from alpaca.common.models import ModelWithID
from alpaca.common.models import ValidateBaseModel as BaseModel

# The deprecated models subclass these, so the objects the clients return are
# already the generated class.
from alpaca.trading._generated.models import Account as _Account
from alpaca.trading._generated.models import (
    AccountConfigurations as _AccountConfigurations,
)
from alpaca.trading._generated.models import LegacyClock as _LegacyClock
from alpaca.trading.enums import (
    AccountStatus,
    ActivityType,
    AssetBorrowStatus,
    AssetClass,
    AssetExchange,
    AssetStatus,
    ContractType,
    CorporateActionSubType,
    CorporateActionType,
    DTBPCheck,
    EventOutcome,
    Exchange,
    ExerciseStyle,
    NonTradeActivityStatus,
    OptionDeliverableSettlementMethod,
    OptionDeliverableSettlementType,
    OptionDeliverableType,
    OrderClass,
    OrderGroupRole,
    OrderSide,
    OrderStatus,
    OrderType,
    PDTCheck,
    PositionIntent,
    PositionSide,
    TimeInForce,
    TradeActivityType,
    TradeConfirmationEmail,
    TradeEvent,
)

# Keep the original class paths for existing pickles and model schema references.
_PUBLIC_MODEL_MODULE = "alpaca.trading.models"


_models_defined = False


class _PublicModulePath(str):
    # Keep the stored name a string for class repr, and return the plain
    # historical name for pickle and inspect. A descriptor leaves the
    # Pydantic metaclass available for consumers to extend.
    def __get__(self, instance: object, owner: type) -> str:
        if (
            instance is None
            and _models_defined
            and not _DEFER_SHARED_MODEL_MODULE.get()
            and not _BUILDING_FROM_RESPONSE.get()
        ):
            public_module = _modules.get(_PUBLIC_MODEL_MODULE)
            if getattr(public_module, "__file__", None) != __file__:
                # The import lock waits for the public module to forward its
                # source path if another thread is still initializing it.
                _import_module(_PUBLIC_MODEL_MODULE)
        return _PUBLIC_MODEL_MODULE


_public_module_path = _PublicModulePath(_PUBLIC_MODEL_MODULE)


@_deprecated(
    "Asset is deprecated and will be removed in a future version. Please use `Assets` "
    "instead, or `alpaca.broker.models.Asset` with BrokerClient: pass generated=True "
    "to the client methods that return Asset. The replacement has no easy_to_borrow "
    "(read borrow_status, which is None when the API omits it, as it does for crypto), "
    "and its min_order_size, min_trade_increment and price_increment are decimal "
    "strings, not floats.",
    category=None,
)
@_warn_on_direct_instantiation(
    "Asset is deprecated and will be removed in a future version. Please use `Assets` "
    "instead, or `alpaca.broker.models.Asset` with BrokerClient: pass generated=True "
    "to the client methods that return Asset. The replacement has no easy_to_borrow "
    "(read borrow_status, which is None when the API omits it, as it does for crypto), "
    "and its min_order_size, min_trade_increment and price_increment are decimal "
    "strings, not floats."
)
class Asset(ModelWithID):
    """
    Represents a security. Some Assets are not tradable with Alpaca. These Assets are
    marked with the flag `tradable=false`.

    For more info, visit https://alpaca.markets/docs/api-references/trading-api/assets/

    .. deprecated:: 0.50.0
        Please use `Assets` instead. ``TradingClient.get_asset`` and ``get_all_assets``
        return it with ``generated=True``; ``BrokerClient`` returns the Broker API's
        ``alpaca.broker.models.Asset``. The replacement has no ``easy_to_borrow``:
        read ``borrow_status``, which is ``None`` when the API omits it, as it does
        for crypto. Its ``min_order_size``, ``min_trade_increment`` and
        ``price_increment`` are decimal strings, not floats.

    Attributes:
        id (UUID): Unique id of asset
        asset_class (AssetClass): The name of the asset class.
        exchange (Union[AssetExchange, Exchange]): Which exchange this asset is available through. Exchanges
          AssetExchange lacks, such as INDEX, parse into Exchange.
        symbol (str): The symbol identifier of the asset.
        name (Optional[str]): The name of the asset.
        status (AssetStatus): The active status of the asset.
        tradable (bool): Whether the asset can be traded.
        marginable (bool): Whether the asset can be traded on margin.
        shortable (bool): Whether the asset can be shorted.
        easy_to_borrow (bool): When shorting, whether the asset is easy to borrow.
          Deprecated and will be removed in the next release. Use borrow_status instead.
          A missing or null value is False, unless borrow_status is easy_to_borrow.
        fractionable (bool): Whether fractional shares are available
        maintenance_margin_requirement (Optional[float]): Margin requirement percentage for the asset (equities only).
          Deprecated and will be removed in the next release. Use margin_requirement_long or
          margin_requirement_short instead. Those fields are decimal strings.
        attributes (Optional[List[str]]): One of ptp_no_exception or ptp_with_exception. It will include unique characteristics of the asset here.
        borrow_status (Optional[AssetBorrowStatus]): Borrow status for US equity assets. Omitted for other asset classes.
        cusip (Optional[str]): The CUSIP identifier for the asset. US equities only.
        margin_requirement_long (Optional[str]): Margin requirement percentage for long positions, as a decimal string.
        margin_requirement_short (Optional[str]): Margin requirement percentage for short positions, as a decimal string.
    """

    __module__ = _public_module_path

    asset_class: AssetClass = Field(
        alias="class"
    )  # using a pydantic alias to allow parsing data with the `class` keyword field
    exchange: Union[AssetExchange, Exchange]
    symbol: str
    name: Optional[str] = None
    status: AssetStatus
    tradable: bool
    marginable: bool
    shortable: bool
    easy_to_borrow: bool = Field(
        default=False,
        deprecated=(
            "Asset.easy_to_borrow is deprecated and will be removed in the next release. "
            "Use borrow_status instead."
        ),
    )
    fractionable: bool
    min_order_size: Optional[float] = None
    min_trade_increment: Optional[float] = None
    price_increment: Optional[float] = None
    maintenance_margin_requirement: Optional[float] = Field(
        default=None,
        deprecated=(
            "Asset.maintenance_margin_requirement is deprecated and will be removed in the next release. "
            "Use margin_requirement_long or margin_requirement_short instead. "
            "Those fields are decimal strings."
        ),
    )
    attributes: Optional[List[str]] = None
    borrow_status: Optional[AssetBorrowStatus] = None
    cusip: Optional[str] = None
    margin_requirement_long: Optional[str] = None
    margin_requirement_short: Optional[str] = None

    @model_validator(mode="before")
    def _fill_easy_to_borrow(cls, data: Any) -> Any:
        """Keep easy_to_borrow a bool when the payload omits the old field."""
        if not isinstance(data, dict):
            return data
        if data.get("easy_to_borrow") is not None:
            return data
        if "easy_to_borrow" not in data and data.get("borrow_status") is None:
            return data

        filled = dict(data)
        filled["easy_to_borrow"] = (
            data.get("borrow_status") == AssetBorrowStatus.EASY_TO_BORROW
        )
        return filled


@_deprecated(
    "USDPositionValues is a temporary compatibility shape and will be replaced by the "
    "OpenAPI-generated USDPositionValues in a future release.",
    category=None,
)
@_warn_on_direct_instantiation(
    "USDPositionValues is a temporary compatibility shape and will be replaced by the "
    "OpenAPI-generated USDPositionValues in a future release."
)
class USDPositionValues(BaseModel):
    """
    Represents an open long or short holding in an asset in USD.

    .. deprecated:: 0.50.0
        Will be replaced by the OpenAPI-generated ``USDPositionValues`` in a future release.

    Attributes:
        avg_entry_price (str): The average entry price of the position.
        market_value (str): Total dollar amount of the position.
        cost_basis (str): Total cost basis in dollars.
        unrealized_pl (str): Unrealized profit/loss in dollars.
        unrealized_plpc (str): Unrealized profit/loss percent.
        unrealized_intraday_pl (str): Unrealized profit/loss in dollars for the day.
        unrealized_intraday_plpc (str): Unrealized profit/loss percent for the day.
        current_price (str): Current asset price per share.
        lastday_price (str): Last day’s asset price per share based on the closing value of the last trading day.
        change_today (str): Percent change from last day's price.

    """

    __module__ = _public_module_path

    avg_entry_price: str
    market_value: str
    cost_basis: str
    unrealized_pl: str
    unrealized_plpc: str
    unrealized_intraday_pl: str
    unrealized_intraday_plpc: str
    current_price: str
    lastday_price: str
    change_today: str


@_deprecated(
    "Position is a temporary compatibility shape and will be replaced by the "
    "OpenAPI-generated Position in a future release.",
    category=None,
)
@_warn_on_direct_instantiation(
    "Position is a temporary compatibility shape and will be replaced by the "
    "OpenAPI-generated Position in a future release."
)
class Position(BaseModel):
    """
    Represents an open long or short holding in an asset.

    .. deprecated:: 0.50.0
        Will be replaced by the OpenAPI-generated ``Position`` in a future release.

    Attributes:
        asset_id (UUID): ID of the asset.
        symbol (str): Symbol of the asset.
        exchange (Union[AssetExchange, Exchange]): Exchange name of the asset. Exchanges AssetExchange lacks,
          such as INDEX, parse into Exchange.
        asset_class (AssetClass): Name of the asset's asset class.
        asset_marginable (Optional[bool]): Indicates if this asset is marginable.
        avg_entry_price (str): The average entry price of the position.
        qty (str): The number of shares of the position.
        side (PositionSide): "long" or "short" representing the side of the position.
        market_value (Optional[str]): Total dollar amount of the position.
        cost_basis (str): Total cost basis in dollars.
        unrealized_pl (Optional[str]): Unrealized profit/loss in dollars.
        unrealized_plpc (Optional[str]): Unrealized profit/loss percent.
        unrealized_intraday_pl (Optional[str]): Unrealized profit/loss in dollars for the day.
        unrealized_intraday_plpc (Optional[str]): Unrealized profit/loss percent for the day.
        current_price (Optional[str]): Current asset price per share.
        lastday_price (Optional[str]): Last day’s asset price per share based on the closing value of the last trading day.
        change_today (Optional[str]): Percent change from last day's price.
        swap_rate (Optional[str]): Swap rate is the exchange rate (without mark-up) used to convert the price into local currency or crypto asset.
        avg_entry_swap_rate (Optional[str]): The average exchange rate the price was converted into the local currency at.
        prev_swap_rate (Optional[str]): The exchange rate as of the previous close.
        usd (USDPositionValues): Represents the position in USD values.
        qty_available (Optional[str]): Total number of shares available minus open orders.
        event_outcome (Optional[EventOutcome]): For event contracts, whether the holding is Yes or No. Both are
          returned with side "long". Omitted for other asset classes.

    """

    __module__ = _public_module_path

    asset_id: UUID
    symbol: str
    exchange: Union[AssetExchange, Exchange]
    asset_class: AssetClass
    asset_marginable: Optional[bool] = None
    avg_entry_price: str
    qty: str
    side: PositionSide
    market_value: Optional[str] = None
    cost_basis: str
    unrealized_pl: Optional[str] = None
    unrealized_plpc: Optional[str] = None
    unrealized_intraday_pl: Optional[str] = None
    unrealized_intraday_plpc: Optional[str] = None
    current_price: Optional[str] = None
    lastday_price: Optional[str] = None
    change_today: Optional[str] = None
    swap_rate: Optional[str] = None
    avg_entry_swap_rate: Optional[str] = None
    prev_swap_rate: Optional[str] = None
    usd: Optional[USDPositionValues] = None
    qty_available: Optional[str] = None
    event_outcome: Optional[EventOutcome] = None


class AllAccountsPositions(BaseModel):
    """
    Represents the positions of every account as of last market close.

    Attributes:
        as_of (datetime): Timestamp for which the positions are returned.
        positions (Dict[str, List[Position]]): Positions held by an account, keyed by account_id.
    """

    __module__ = _public_module_path

    as_of: datetime
    positions: Dict[str, List[Position]]


@_deprecated(
    "Order is a temporary compatibility shape and will be replaced by the "
    "OpenAPI-generated Order in a future release.",
    category=None,
)
@_warn_on_direct_instantiation(
    "Order is a temporary compatibility shape and will be replaced by the "
    "OpenAPI-generated Order in a future release."
)
class Order(ModelWithID):
    """
    Represents a request for the sale or purchase of an asset.

    .. deprecated:: 0.50.0
        Will be replaced by the OpenAPI-generated ``Order`` in a future release.

    Attributes:
        id (UUID): order ID generated by Alpaca.
        client_order_id (str): Client unique order ID
        created_at (datetime): Timestamp when the order was created.
        updated_at (datetime): Timestamp when the order was last updated.
        submitted_at (datetime): Timestamp when the order was submitted.
        filled_at (Optional[datetime]): Timestamp when the order was filled.
        expired_at (Optional[datetime]): Timestamp when the order expired at.
        expires_at (Optional[datetime]): An auto cancel request will be triggered after this timestamp.
        canceled_at (Optional[datetime]): Timestamp when the order was canceled.
        failed_at (Optional[datetime]): Timestamp when the order failed at.
        replaced_at (Optional[datetime]): Timestamp when the order was replaced by a new order.
        replaced_by (Optional[UUID]): ID of order that replaces this order.
        replaces (Optional[UUID]): ID of order which this order replaces.
        asset_id (Optional[UUID]): ID of the asset. Omitted from top-level of response if the order is of mleg class.
        symbol (Optional[str]): Symbol of the asset. Omitted from top-level of response if the order is of mleg class.
        asset_class (Optional[AssetClass]): Asset class of the asset. Omitted from top-level of response if the order is of mleg class.
        notional (Optional[str]): Ordered notional amount. If entered, qty will be null. Can take up to 9 decimal
          points.
        qty (Optional[str]): Ordered quantity. If entered, notional will be null. Can take up to 9 decimal points.
        filled_qty (Optional[str]): Filled quantity.
        filled_avg_price (Optional[str]): Filled average price. Can be 0 until order is processed in case order is
          passed outside of market hours.
        order_class (OrderClass): Valid values: simple, bracket, oco or oto.
        group_id (Optional[UUID]): The opaque UUID shared by every order in the group, including its legs and
          replacement orders. Omitted for orders outside a bracket, oto, or oco group.
        group_role (Optional[OrderGroupRole]): The role of this order within the group. Valid values: entry,
          take_profit, or stop_loss. Omitted whenever group_id is omitted.
        order_type (Optional[OrderType]): Deprecated with just type field below. Omitted from legs of mleg orders.
        type (Optional[OrderType]): Valid values: market, limit, stop, stop_limit, trailing_stop. Omitted from legs of mleg orders.
        side (Optional[OrderSide]): Valid values: buy and sell. Omitted from top-level of response if the order is of mleg class.
        time_in_force (TimeInForce): Length of time the order is in force.
        limit_price (Optional[str]): Limit price of the order.
        stop_price (Optional[str]): Stop price of the order.
        status (OrderStatus): The status of the order.
        extended_hours (bool): If true, eligible for execution outside regular trading hours.
        legs (Optional[List[alpaca.trading.models.Order]]): When querying non-simple order_class orders in a nested style,
          an array of order entities associated with this order. Otherwise, null.
        trail_percent (Optional[str]): The percent value away from the high water mark for trailing stop orders.
        trail_price (Optional[str]): The dollar value away from the high water mark for trailing stop orders.
        hwm (Optional[str]): The highest (lowest) market price seen since the trailing stop order was submitted.
        position_intent  (Optional[PositionIntent]): Represents the desired position strategy.
        ratio_qty (Optional[str]): The proportional quantity of this leg in relation to the overall multi-leg order quantity.
        event_outcome (Optional[EventOutcome]): For event contracts, which outcome (yes or no) the order is for.
          Omitted for other asset classes.
    """

    __module__ = _public_module_path

    client_order_id: str
    created_at: datetime
    updated_at: datetime
    submitted_at: datetime
    filled_at: Optional[datetime] = None
    expired_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    canceled_at: Optional[datetime] = None
    failed_at: Optional[datetime] = None
    replaced_at: Optional[datetime] = None
    replaced_by: Optional[UUID] = None
    replaces: Optional[UUID] = None
    asset_id: Optional[UUID] = None
    symbol: Optional[str] = None
    asset_class: Optional[AssetClass] = None
    notional: Optional[str] = None
    qty: Optional[Union[str, float]] = None
    filled_qty: Optional[Union[str, float]] = None
    filled_avg_price: Optional[Union[str, float]] = None
    order_class: OrderClass
    order_type: Optional[OrderType] = Field(
        default=None,
        deprecated="Order.order_type is deprecated. Use type instead.",
    )
    type: Optional[OrderType] = None
    side: Optional[OrderSide] = None
    time_in_force: TimeInForce
    limit_price: Optional[Union[str, float]] = None
    stop_price: Optional[Union[str, float]] = None
    status: OrderStatus
    extended_hours: bool
    legs: Optional[List["Order"]] = None
    trail_percent: Optional[str] = None
    trail_price: Optional[str] = None
    hwm: Optional[str] = None
    position_intent: Optional[PositionIntent] = None
    ratio_qty: Optional[Union[str, float]] = None
    group_id: Optional[UUID] = None
    group_role: Optional[Union[OrderGroupRole, str]] = Field(
        default=None, union_mode="left_to_right"
    )
    event_outcome: Optional[EventOutcome] = None

    def __init__(self, **data: Any) -> None:
        if "order_class" not in data or data["order_class"] == "":
            data["order_class"] = OrderClass.SIMPLE

        # mleg responses will give ''s that will need to be converted to None
        # to avoid validation errors from pydantic
        for k in [
            "asset_id",
            "symbol",
            "asset_class",
            "side",
            "position_intent",
            "type",
            "order_type",
        ]:
            if k in data and data[k] == "":
                data[k] = None

        super().__init__(**data)


class FailedClosePositionDetails(BaseModel):
    """API response for failed close position request.

    Attributes:
        available (float): The qty available.
        code (int): The status code.
        existing_qty (float): The total qty in account.
        held_for_orders (float): The qty locked up in existing orders.
        message (str): Message for failed request.
        symbol (str): The symbol for the request.
    """

    __module__ = _public_module_path

    code: int
    message: str
    available: Optional[float] = None
    existing_qty: Optional[float] = None
    held_for_orders: Optional[float] = None
    symbol: Optional[str] = None


@_deprecated(
    "ClosePositionResponse is deprecated and will be removed in a future version. "
    "Please use `PositionClosedResponse` instead.",
    category=None,
)
@_warn_on_direct_instantiation(
    "ClosePositionResponse is deprecated and will be removed in a future version. "
    "Please use `PositionClosedResponse` instead."
)
class ClosePositionResponse(BaseModel):
    """API response for a close position request.

    .. deprecated:: 0.50.0
        Please use `PositionClosedResponse` instead.

    Attributes:
        order_id (Optional[UUID]): ID of order that was created to liquidate the position.
        status (Optional[int]): Status code corresponding to the request to liquidate the position.
        symbol (Optional[str]): The symbol of the position being closed.
        body (Optional[dict]): Information relating to the successful or unsuccessful closing of the position.
    """

    __module__ = _public_module_path

    order_id: Optional[UUID] = None
    status: Optional[int] = None
    symbol: Optional[str] = None
    body: Union[FailedClosePositionDetails, Order]


@_deprecated(
    "PortfolioHistory is a temporary compatibility shape and will be replaced by the "
    "OpenAPI-generated PortfolioHistory in a future release.",
    category=None,
)
@_warn_on_direct_instantiation(
    "PortfolioHistory is a temporary compatibility shape and will be replaced by the "
    "OpenAPI-generated PortfolioHistory in a future release."
)
class PortfolioHistory(BaseModel):
    """
    Contains information about the value of a portfolio over time.

    .. deprecated:: 0.50.0
        Will be replaced by the OpenAPI-generated ``PortfolioHistory`` in a future release.

    Attributes:
        timestamp (List[int]): Time of each data element, left-labeled (the beginning of time window).
        equity (List[float]): Equity value of the account in dollar amount as of the end of each time window.
        profit_loss (List[float]): Profit/loss in dollar from the base value.
        profit_loss_pct (List[Optional[float]]): Profit/loss in percentage from the base value.
        base_value (Optional[float]): Basis in dollar of the profit loss calculation.
        base_value_asof (Optional[date]): Trading date of the closing equity used as base_value, when the baseline is a prior close.
        timeframe (str): Time window size of each data element.
        cashflow (Dict[ActivityType, List[float]]): Cash flow amounts per activity type, if any.
    """

    __module__ = _public_module_path

    timestamp: List[int]
    equity: List[float]
    profit_loss: List[float]
    profit_loss_pct: List[Optional[float]]
    base_value: Optional[float] = None
    base_value_asof: Optional[date] = None
    timeframe: str
    cashflow: Dict[ActivityType, List[float]] = {}


@_deprecated(
    "Watchlist is a temporary compatibility shape and will be replaced by the "
    "OpenAPI-generated Watchlist in a future release.",
    category=None,
)
@_warn_on_direct_instantiation(
    "Watchlist is a temporary compatibility shape and will be replaced by the "
    "OpenAPI-generated Watchlist in a future release."
)
class Watchlist(ModelWithID):
    """
    A watchlist is an ordered list of assets. An account can have multiple watchlists.
    Learn more about watchlists in the documentation. https://alpaca.markets/docs/api-references/trading-api/watchlist/

    .. deprecated:: 0.50.0
        Will be replaced by the OpenAPI-generated ``Watchlist`` in a future release.

    Attributes:
        account_id (UUID): The uuid identifying the account the watchlist belongs to
        id (UUID): The unique identifier for the watchlist
        name (str): An arbitrary string up to 64 characters identifying the watchlist
        created_at (datetime): When the watchlist was created
        updated_at (datetime): When the watchlist was last updated
        assets (Optional[List[Asset]]): The assets in the watchlist, not returned from all endpoints
    """

    __module__ = _public_module_path

    account_id: UUID
    name: str
    created_at: datetime
    updated_at: datetime
    assets: Optional[List[Asset]] = None


@_deprecated(
    "Clock is deprecated and will be removed in a future version. Please use "
    "`LegacyClock` instead, or `alpaca.broker.models.LegacyClock` with BrokerClient: "
    "every Clock the client returns is already one. The fields are unchanged.",
    category=None,
)
@_warn_on_direct_instantiation(
    "Clock is deprecated and will be removed in a future version. Please use "
    "`LegacyClock` instead, or `alpaca.broker.models.LegacyClock` with BrokerClient: "
    "every Clock the client returns is already one. The fields are unchanged."
)
class Clock(_LegacyClock):
    """
    The market clock for US equity markets. Timestamps are in eastern time.

    .. deprecated:: 0.50.0
        Please use `LegacyClock` instead. Clock is a subclass of LegacyClock with the
        same fields, so the Clock that ``TradingClient.get_clock`` returns can be
        annotated and used as a LegacyClock. ``BrokerClient.get_clock`` returns one that
        is also an ``alpaca.broker.models.LegacyClock``. A future version returns the
        generated class itself.

    Attributes:
        timestamp (datetime): The current timestamp.
        is_open (bool): Whether the market is currently open.
        next_open (datetime): The timestamp when the market will next open.
        next_close (datetime): The timestamp when the market will next close.
    """

    __module__ = _public_module_path

    timestamp: datetime
    is_open: bool
    next_open: datetime
    next_close: datetime


@_deprecated(
    "Calendar is deprecated and will be removed in a future version. Please use "
    "`LegacyCalendarDay` instead, or `alpaca.broker.models.LegacyCalendarDay` with "
    "BrokerClient: pass generated=True to the client methods that return Calendar. "
    "The replacement names the date var_date, keeps open and close as 'HH:MM' "
    "strings instead of datetimes, and requires session_open, session_close and "
    "settlement_date.",
    category=None,
)
@_warn_on_direct_instantiation(
    "Calendar is deprecated and will be removed in a future version. Please use "
    "`LegacyCalendarDay` instead, or `alpaca.broker.models.LegacyCalendarDay` with "
    "BrokerClient: pass generated=True to the client methods that return Calendar. "
    "The replacement names the date var_date, keeps open and close as 'HH:MM' "
    "strings instead of datetimes, and requires session_open, session_close and "
    "settlement_date."
)
class Calendar(BaseModel):
    """
    The market calendar for equity markets. Describes the market open and close time on a given day.

    .. deprecated:: 0.50.0
        Please use `LegacyCalendarDay` instead. ``TradingClient.get_calendar`` returns
        it with ``generated=True``; ``BrokerClient.get_calendar`` returns the Broker
        API's ``alpaca.broker.models.LegacyCalendarDay``. The replacement names the
        date ``var_date`` (``date`` is only its JSON alias), keeps ``open`` and
        ``close`` as ``"HH:MM"`` strings instead of datetimes, and requires
        ``session_open``, ``session_close`` and ``settlement_date``. ``CalendarDay``
        is the v3 per-market calendar, returned by ``get_v3_calendar``.

    Attributes:
        date (date): The trading date.
        open (datetime): The time the market opens on this date.
        close (datetime): The time the market closes on this date.
        session_open (Optional[str]): The time the session opens, in HHMM format.
        session_close (Optional[str]): The time the session closes, in HHMM format.
        settlement_date (Optional[date]): Settlement date for trades made on this date.
    """

    __module__ = _public_module_path

    date: date
    open: datetime
    close: datetime
    # Session times stay HHMM strings. open and close are HH:MM and are combined
    # with date below; these two must not go through that parser.
    session_open: Optional[str] = None
    session_close: Optional[str] = None
    settlement_date: Optional[date] = None

    def __init__(self, **data: Any) -> None:
        """
            Converts open and close time strings from %H:%M to a datetime
        Args:
            **data: The raw calendar data from API
        """
        if "date" in data and "open" in data:
            start_datetime_str = data["date"] + " " + data["open"]
            data["open"] = datetime.strptime(start_datetime_str, "%Y-%m-%d %H:%M")

        if "date" in data and "close" in data:
            start_datetime_str = data["date"] + " " + data["close"]
            data["close"] = datetime.strptime(start_datetime_str, "%Y-%m-%d %H:%M")

        super().__init__(**data)


class BaseActivity(BaseModel):
    """
    Represents Base information for an event/activity for a specific Account.

    You most likely will want an instance of one of the child classes TradeActivity and NonTradeActivity

    Attributes:
        id (str): Unique ID of this Activity. Note that IDs for Activity instances are formatted like
          `20220203000000000::045b3b8d-c566-4bef-b741-2bf598dd6ae7` the first part before the `::` is a date string
          while the part after is a UUID
        account_id (UUID): id of the Account this activity relates too
        activity_type (ActivityType): What specific kind of Activity this was
    """

    __module__ = _public_module_path

    id: str
    account_id: UUID
    activity_type: ActivityType

    def __init__(self, *args, **data):
        if "account_id" in data and type(data["account_id"]) == str:
            data["account_id"] = UUID(data["account_id"])

        super().__init__(*args, **data)


@_deprecated(
    "NonTradeActivity is deprecated and will be removed in a future version. Please "
    "use `NonTradeActivities` instead.",
    category=None,
)
@_warn_on_direct_instantiation(
    "NonTradeActivity is deprecated and will be removed in a future version. Please "
    "use `NonTradeActivities` instead."
)
class NonTradeActivity(BaseActivity):
    """
    A NonTradeActivity represents an Activity that happened for an account that doesn't have to do with orders or trades.

    .. deprecated:: 0.50.0
        Please use `NonTradeActivities` instead.

    Attributes:
        date (date): The date on which the activity occurred or on which the transaction associated with the
          activity settled.
        net_amount (float): The net amount of money (positive or negative) associated with the activity.
        description (str): Extra description of the NTA if needed. Can be empty string ""
        status (NonTradeActivityStatus): Status of the activity. Not present for all activity types.
        symbol (Optional[str]): The symbol of the security involved with the activity. Not present for all activity
          types.
        qty (Optional[float]): For dividend activities, the number of shares that contributed to the payment. Not
          present for other activity types.
        price (Optional[float]) Not present for all activity types.
        per_share_amount (Optional[float]): For dividend activities, the average amount paid per share. Not present for
          other activity types.
    """

    __module__ = _public_module_path

    date: date
    net_amount: float
    description: str
    status: Optional[NonTradeActivityStatus] = None
    symbol: Optional[str] = None
    qty: Optional[float] = None
    price: Optional[float] = None
    per_share_amount: Optional[float] = None


@_deprecated(
    "TradeActivity is deprecated and will be removed in a future version. Please use "
    "`TradingActivities` instead.",
    category=None,
)
@_warn_on_direct_instantiation(
    "TradeActivity is deprecated and will be removed in a future version. Please use "
    "`TradingActivities` instead."
)
class TradeActivity(BaseActivity):
    """
    Represents information for TradeActivities. TradeActivities are Activities that pertain to trades that happened for
    an account. IE Fills or partial fills for orders.

    .. deprecated:: 0.50.0
        Please use `TradingActivities` instead.

    Attributes:
        transaction_time (datetime): The time and date of when this trade was processed
        type (TradeActivityType): What kind of trade this TradeActivity represents. See TradeActivityType for more
          details
        price (float): The per-share price that the trade was executed at.
        qty (float): The number of shares involved in the trade execution.
        side (OrderSide): What side the trade this TradeActivity represents was on. See OrderSide for more information
        symbol (str): The symbol of the asset that was traded
        leaves_qty (float): For partially filled orders, the quantity of shares that are left to be filled. Will be 0 if
          order was not a partially filled order
        order_id (UUID): The ID for the order filled
        cum_qty (float): The cumulative quantity of shares involved in the execution.
        order_status (OrderStatus): The status of the order that executed the trade. See OrderStatus for more details
    """

    __module__ = _public_module_path

    transaction_time: datetime
    type: TradeActivityType
    price: float
    qty: float
    side: OrderSide
    symbol: str
    leaves_qty: float
    order_id: UUID
    cum_qty: float
    order_status: OrderStatus


@_deprecated(
    "TradeAccount is deprecated and will be removed in a future version. Please use "
    "`Account` instead: every TradeAccount the client returns is already an "
    "Account.",
    category=None,
)
@_warn_on_direct_instantiation(
    "TradeAccount is deprecated and will be removed in a future version. Please use "
    "`Account` instead: every TradeAccount the client returns is already an "
    "Account."
)
class TradeAccount(_Account):
    """
    Represents trading account information for an Account.

    .. deprecated:: 0.50.0
        Please use `Account` instead. TradeAccount is a subclass of Account, so the
        TradeAccount that ``TradingClient.get_account`` returns can be annotated and
        used as an Account. A future version returns Account itself. Until then the
        fields keep the types listed below: ``status`` and ``crypto_status`` use
        ``alpaca.trading.enums.AccountStatus``, and the options levels are ``int``.
        The fields Account lacks are deprecated individually.

    Attributes:
        id (UUID): The account ID
        account_number (str): The account number
        status (AccountStatus): The current status of the account
        crypto_status (Optional[AccountStatus]): The status of the account in regards to trading crypto. Only present if
          crypto trading is enabled for your brokerage account.
        crypto_tier (Optional[int]): The crypto trading tier assigned to the account. Only present if crypto trading is
          enabled.
        currency (Optional[str]): Currently will always be the value "USD".
        buying_power (Optional[str]): Current available cash buying power. If multiplier = 2 then
          buying_power = max(equity-initial_margin(0) * 2). If multiplier = 1 then buying_power = cash.
        effective_buying_power (Optional[str]): Buying power available for new orders after current requirements.
        regt_buying_power (Optional[str]): User’s buying power under Regulation T
          ((excess equity - (equity - margin value)) * margin multiplier)
        daytrading_buying_power (Optional[str]): The buying power for day trades for the account.
          Deprecated; removed from Alpaca responses on 2026-07-06 (FINRA intraday-margin migration) and defaults to None.
        non_marginable_buying_power (Optional[str]): The non marginable buying power for the account
        cash (Optional[str]): Cash balance in the account
        accrued_fees (Optional[str]): Fees accrued in this account
        pending_transfer_out (Optional[str]): Cash pending transfer out of this account
        pending_transfer_in (Optional[str]): Cash pending transfer into this account
        portfolio_value (str): Total value of cash + holding positions.
          (This field is deprecated. It is equivalent to the equity field.)
        pattern_day_trader (Optional[bool]): Whether the account is flagged as pattern day trader or not.
          Deprecated; removed from Alpaca responses on 2026-07-06 (FINRA intraday-margin migration) and defaults to None.
        trading_blocked (Optional[bool]): If true, the account is not allowed to place orders.
        transfers_blocked (Optional[bool]): If true, the account is not allowed to request money transfers.
        account_blocked (Optional[bool]): If true, the account activity by user is prohibited.
        created_at (Optional[datetime]): Timestamp this account was created at
        trade_suspended_by_user (Optional[bool]): If true, the account is not allowed to place orders.
        multiplier (Optional[str]): Multiplier value for this account.
        shorting_enabled (Optional[bool]): Flag to denote whether or not the account is permitted to short
        equity (Optional[str]): This value is cash + long_market_value + short_market_value. This value isn't calculated in the
          SDK it is computed on the server and we return the raw value here.
        last_equity (Optional[str]): Equity as of previous trading day at 16:00:00 ET
        long_market_value (Optional[str]): Real-time MtM value of all long positions held in the account
        short_market_value (Optional[str]): Real-time MtM value of all short positions held in the account
        position_market_value (Optional[str]): Real-time market value of the positions held in the account.
        initial_margin (Optional[str]): Reg T initial margin requirement
        maintenance_margin (Optional[str]): Maintenance margin requirement
        last_maintenance_margin (Optional[str]): Maintenance margin requirement on the previous trading day
        sma (Optional[str]): Value of Special Memorandum Account (will be used at a later date to provide additional buying_power)
        daytrade_count (Optional[int]): The current number of daytrades that have been made in the last 5 trading days
          (inclusive of today).
          Deprecated; removed from Alpaca responses on 2026-07-06 (FINRA intraday-margin migration) and defaults to None.
        options_buying_power (Optional[str]): Your buying power for options trading
        options_approved_level (Optional[int]): The options trading level that was approved for this account.
          0=disabled, 1=Covered Call/Cash-Secured Put, 2=Long Call/Put, 3=Spreads/Straddles.
        options_trading_level (Optional[int]): The effective options trading level of the account. This is the minimum between account options_approved_level and account configurations max_options_trading_level.
          0=disabled, 1=Covered Call/Cash-Secured Put, 2=Long, 3=Spreads/Straddles.
        balance_asof (Optional[str]): The date of the snapshot for last_* fields.
        intraday_adjustments (Optional[str]): Intraday adjustment from non-trade activities such as deposits and withdrawals.
        pending_reg_taf_fees (Optional[str]): Pending regulatory fees for the account.
    """

    __module__ = _public_module_path

    account_number: str
    status: AccountStatus
    crypto_status: Optional[AccountStatus] = None
    crypto_tier: Optional[int] = None
    currency: Optional[str] = None
    buying_power: Optional[str] = None
    effective_buying_power: Optional[str] = None
    regt_buying_power: Optional[str] = None
    daytrading_buying_power: Optional[str] = Field(
        default=None,
        deprecated=(
            "TradeAccount.daytrading_buying_power is deprecated. "
            "Removed from Alpaca responses on 2026-07-06 following the FINRA intraday-margin migration."
        ),
    )
    non_marginable_buying_power: Optional[str] = None
    cash: Optional[str] = None
    accrued_fees: Optional[str] = None
    pending_transfer_out: Optional[str] = None
    pending_transfer_in: Optional[str] = None
    portfolio_value: Optional[str] = Field(
        default=None,
        deprecated="TradeAccount.portfolio_value is deprecated. Use equity instead.",
    )
    pattern_day_trader: Optional[bool] = Field(
        default=None,
        deprecated=(
            "TradeAccount.pattern_day_trader is deprecated. "
            "Removed from Alpaca responses on 2026-07-06 following the FINRA intraday-margin migration."
        ),
    )
    trading_blocked: Optional[bool] = None
    transfers_blocked: Optional[bool] = None
    account_blocked: Optional[bool] = None
    created_at: Optional[datetime] = None
    trade_suspended_by_user: Optional[bool] = None
    multiplier: Optional[str] = None
    shorting_enabled: Optional[bool] = None
    equity: Optional[str] = None
    last_equity: Optional[str] = None
    long_market_value: Optional[str] = None
    short_market_value: Optional[str] = None
    position_market_value: Optional[str] = None
    initial_margin: Optional[str] = None
    maintenance_margin: Optional[str] = None
    last_maintenance_margin: Optional[str] = None
    sma: Optional[str] = None
    daytrade_count: Optional[int] = Field(
        default=None,
        deprecated=(
            "TradeAccount.daytrade_count is deprecated. "
            "Removed from Alpaca responses on 2026-07-06 following the FINRA intraday-margin migration."
        ),
    )
    options_buying_power: Optional[str] = None
    options_approved_level: Optional[int] = None
    options_trading_level: Optional[int] = None
    balance_asof: Optional[str] = None
    intraday_adjustments: Optional[str] = None
    pending_reg_taf_fees: Optional[str] = None


@_deprecated(
    "AccountConfiguration is deprecated and will be removed in a future version. "
    "Please use `AccountConfigurations` instead: every AccountConfiguration the "
    "client returns is already an AccountConfigurations.",
    category=None,
)
@_warn_on_direct_instantiation(
    "AccountConfiguration is deprecated and will be removed in a future version. "
    "Please use `AccountConfigurations` instead: every AccountConfiguration the "
    "client returns is already an AccountConfigurations."
)
class AccountConfiguration(_AccountConfigurations):
    """
    Represents configuration options for a TradeAccount.

    .. deprecated:: 0.50.0
        Please use `AccountConfigurations` instead. AccountConfiguration is a subclass of
        AccountConfigurations, so the AccountConfiguration that
        ``TradingClient.get_account_configurations`` and ``set_account_configurations``
        return can be annotated and used as an AccountConfigurations. The ``BrokerClient``
        configuration methods return one that is also an
        ``alpaca.broker.models.AccountConfigurations``. A future version returns the
        generated class itself. Until then the fields keep the types listed below, and
        the fields AccountConfigurations lacks are deprecated individually.

    Attributes:
        dtbp_check (Optional[DTBPCheck]): Day Trade Buying Power Check. Controls Day Trading Margin Call (DTMC) checks.
          Deprecated; removed from Alpaca responses on 2026-07-06 (FINRA intraday-margin migration) and defaults to None.
        fractional_trading (bool): If true, account is able to participate in fractional trading
        max_margin_multiplier (str): A number between 1-4 that represents your max margin multiplier
        no_shorting (bool): If true then Account becomes long-only mode.
        pdt_check (Optional[PDTCheck]): Controls Pattern Day Trader (PDT) checks.
          Deprecated; removed from Alpaca responses on 2026-07-06 (FINRA intraday-margin migration) and defaults to None.
        suspend_trade (bool): If true Account becomes unable to submit new orders
        trade_confirm_email (TradeConfirmationEmail): Controls whether Trade confirmation emails are sent.
        ptp_no_exception_entry (bool): If set to true then Alpaca will accept orders for PTP symbols with no exception. Default is false.
        max_options_trading_level (Optional[int]): The desired maximum options trading level. 0=disabled, 1=Covered Call/Cash-Secured Put, 2=Long Call/Put, 3=Spreads/Straddles.
        disable_overnight_trading (Optional[bool]): If true, overnight trading is disabled.
          Omitted from PATCH bodies when the caller did not set it, so a default null is not sent.
    """

    __module__ = _public_module_path

    dtbp_check: Optional[DTBPCheck] = Field(
        default=None,
        deprecated=(
            "AccountConfiguration.dtbp_check is deprecated. "
            "Removed from Alpaca responses on 2026-07-06 following the FINRA intraday-margin migration."
        ),
    )
    fractional_trading: bool
    max_margin_multiplier: str
    no_shorting: bool
    pdt_check: Optional[PDTCheck] = Field(
        default=None,
        deprecated=(
            "AccountConfiguration.pdt_check is deprecated. "
            "Removed from Alpaca responses on 2026-07-06 following the FINRA intraday-margin migration."
        ),
    )
    suspend_trade: bool
    trade_confirm_email: TradeConfirmationEmail
    ptp_no_exception_entry: bool
    max_options_trading_level: Optional[int] = None
    disable_overnight_trading: Optional[bool] = None

    def to_patch_payload(self) -> Dict[str, Any]:
        """Serialize this configuration for a PATCH.

        ``disable_overnight_trading`` defaults to None. Including that null in an
        update can reset overnight trading when the caller never set the flag.
        Explicit True and False are still sent.
        """
        payload = self.model_dump()
        if "disable_overnight_trading" not in self.model_fields_set:
            payload.pop("disable_overnight_trading", None)
        return payload

    to_patch_payload.__module__ = _PUBLIC_MODEL_MODULE


def _account_configuration_patch_payload(configuration: BaseModel) -> Dict[str, Any]:
    """Serialize an account configuration for a configurations PATCH.

    AccountConfiguration keeps its own rules (``to_patch_payload``). The generated
    AccountConfigurations classes send only the fields the caller set, so a PATCH does
    not reset the settings that were left out.
    """
    if isinstance(configuration, AccountConfiguration):
        return configuration.to_patch_payload()
    return configuration.model_dump(mode="json", exclude_unset=True)


@_deprecated(
    "CorporateActionAnnouncement is deprecated and will be removed in a future "
    "version. Please use `CorporateAnnouncement` instead.",
    category=None,
)
@_warn_on_direct_instantiation(
    "CorporateActionAnnouncement is deprecated and will be removed in a future "
    "version. Please use `CorporateAnnouncement` instead."
)
class CorporateActionAnnouncement(ModelWithID):
    """
    An announcement of a corporate action. Corporate actions are events like dividend payouts, mergers and stock splits.

    .. deprecated:: 0.50.0
        Please use `CorporateAnnouncement` instead.

    Attributes:
        id (UUID): The unique identifier for this single announcement.
        corporate_action_id (str): ID that remains consistent across all announcements for the same corporate action.
        ca_type (CorporateActionType): The type of corporate action that was announced.
        ca_sub_type (CorporateActionSubType): The specific subtype of corporate action that was announced.
        initiating_symbol (str): Symbol of the company initiating the announcement.
        initiating_original_cusip (str): CUSIP of the company initiating the announcement.
        target_symbol (Optional[str]): Symbol of the child company involved in the announcement.
        target_original_cusip (Optional[str]): CUSIP of the child company involved in the announcement.
        declaration_date (Optional[date]): Date the corporate action or subsequent terms update was announced.
        ex_date (Optional[date]): The first date that purchasing a security will not result in a corporate action entitlement.
        record_date (Optional[date]): The date an account must hold a settled position in the security in order to receive the
            corporate action entitlement.
        payable_date (Optional[date]): The date the announcement will take effect. On this date, account stock and cash
            balances are expected to be processed accordingly.
        cash (float): The amount of cash to be paid per share held by an account on the record date.
        old_rate (float): The denominator to determine any quantity change ratios in positions.
        new_rate (float): The numerator to determine any quantity change ratios in positions.
    """

    __module__ = _public_module_path

    corporate_action_id: str
    ca_type: CorporateActionType
    ca_sub_type: CorporateActionSubType
    initiating_symbol: str
    initiating_original_cusip: str
    target_symbol: Optional[str] = None
    target_original_cusip: Optional[str] = None
    declaration_date: Optional[date] = None
    ex_date: Optional[date] = None
    record_date: Optional[date] = None
    payable_date: Optional[date] = None
    cash: float
    old_rate: float
    new_rate: float


class TradeUpdate(BaseModel):
    """
    Represents a trade update.

    ref. https://docs.alpaca.markets/docs/websocket-streaming#example
    """

    __module__ = _public_module_path

    event: Union[TradeEvent, str]
    execution_id: Optional[UUID] = None
    order: Order
    timestamp: datetime
    position_qty: Optional[float] = None
    price: Optional[float] = None
    qty: Optional[float] = None


@_deprecated(
    "OptionDeliverable is a temporary compatibility shape and will be replaced by the "
    "OpenAPI-generated OptionDeliverable in a future release.",
    category=None,
)
@_warn_on_direct_instantiation(
    "OptionDeliverable is a temporary compatibility shape and will be replaced by the "
    "OpenAPI-generated OptionDeliverable in a future release."
)
class OptionDeliverable(BaseModel):
    """
    One cash or equity deliverable tied to an option contract.

    The generated model requires ``amount``. Delayed settlements omit it, so the
    public type stays handwritten until the spec allows null.

    .. deprecated:: 0.50.0
        Will be replaced by the OpenAPI-generated ``OptionDeliverable`` in a future release.

    Attributes:
        type (OptionDeliverableType): Whether the deliverable is cash or equity.
        symbol (str): Symbol of the deliverable asset.
        amount (Optional[str]): Deliverable amount. Null when settlement is delayed and the amount is not yet known.
        allocation_percentage (str): Cost allocation percentage used for the cost basis of shares received on exercise.
        settlement_type (OptionDeliverableSettlementType): When the deliverable settles.
        settlement_method (OptionDeliverableSettlementMethod): How the deliverable settles.
        delayed_settlement (bool): Whether settlement of this deliverable is delayed.
        asset_id (Optional[UUID]): Deliverable asset id. Omitted for cash deliverables.
    """

    __module__ = _public_module_path

    type: OptionDeliverableType
    symbol: str
    allocation_percentage: str
    settlement_type: OptionDeliverableSettlementType
    settlement_method: OptionDeliverableSettlementMethod
    delayed_settlement: bool
    amount: Optional[str] = None
    asset_id: Optional[UUID] = None


@_deprecated(
    "OptionContract is a temporary compatibility shape and will be replaced by the "
    "OpenAPI-generated OptionContract in a future release.",
    category=None,
)
@_warn_on_direct_instantiation(
    "OptionContract is a temporary compatibility shape and will be replaced by the "
    "OpenAPI-generated OptionContract in a future release."
)
class OptionContract(BaseModel):
    """
    Represents an option contract.

    .. deprecated:: 0.50.0
        Will be replaced by the OpenAPI-generated ``OptionContract`` in a future release.

    Attributes:
        id (str): The unique identifier of the option contract.
        symbol (str): The symbol representing the option contract.
        name (str): The name of the option contract.
        status (AssetStatus): The status of the option contract.
        tradable (bool): Indicates whether the option contract is tradable.
        ppind (Optional[bool]): Whether the contract is eligible for penny price increments.
        expiration_date (date): The expiration date of the option contract.
        root_symbol (str): The root symbol of the option contract.
        underlying_symbol (str): The underlying symbol of the option contract.
        underlying_asset_id (UUID): The unique identifier of the underlying asset.
        type (ContractType): The type of the option contract.
        style (ExerciseStyle): The style of the option contract.
        strike_price (float): The strike price of the option contract.
        multiplier (Optional[str]): Contract multiplier as a decimal string. Standard contracts use "100".
        size (str): The size of the option contract. Usually contracts have size=100.
        deliverables (Optional[List[OptionDeliverable]]): Deliverables for the contract. The list endpoint includes this only when show_deliverables is true.
        open_interest (Optional[str]): The open interest of the option contract.
        open_interest_date (Optional[date]): The date of the open interest data.
        close_price (Optional[str]): The close price of the option contract.
        close_price_date (Optional[date]): The date of the close price data.
    """

    __module__ = _public_module_path

    id: str
    symbol: str
    name: str
    status: AssetStatus
    tradable: bool
    ppind: Optional[bool] = None
    expiration_date: date
    root_symbol: str
    underlying_symbol: str
    underlying_asset_id: UUID
    type: ContractType
    style: ExerciseStyle
    strike_price: float
    multiplier: Optional[str] = None
    size: str
    deliverables: Optional[List[OptionDeliverable]] = None
    open_interest: Optional[str] = None
    open_interest_date: Optional[date] = None
    close_price: Optional[str] = None
    close_price_date: Optional[date] = None


@_deprecated(
    "OptionContractsResponse is a temporary compatibility shape and will be replaced by the "
    "OpenAPI-generated OptionContractsResponse in a future release.",
    category=None,
)
@_warn_on_direct_instantiation(
    "OptionContractsResponse is a temporary compatibility shape and will be replaced by the "
    "OpenAPI-generated OptionContractsResponse in a future release."
)
class OptionContractsResponse(BaseModel):
    """
    Represents a response from the option contracts endpoint.

    .. deprecated:: 0.50.0
        Will be replaced by the OpenAPI-generated ``OptionContractsResponse`` in a future release.

    Attributes:
        option_contracts (Optional[List[OptionContract]]): The list of option contracts.
        next_page_token (Optional[str]): Pagination token for next page.
    """

    __module__ = _public_module_path

    option_contracts: Optional[List[OptionContract]] = None
    next_page_token: Optional[str] = None


_models_defined = True
