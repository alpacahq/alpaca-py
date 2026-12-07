import sys
import warnings
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Union

import pandas as pd
from pydantic import ValidationInfo, field_validator, model_validator
from typing_extensions import deprecated as _deprecated

from alpaca.common._deprecation import (
    warn_on_direct_instantiation as _warn_on_direct_instantiation,
)
from alpaca.common.enums import Sort
from alpaca.common.models import ModelWithID
from alpaca.common.requests import NonEmptyRequest, comma_separated
from alpaca.trading._generated.models import CanceledOrderResponse
from alpaca.trading._generated.requests import (
    AddAssetToWatchlistRequest,
    AdvancedInstructions,
    CreateLocateRequest,
    CreateOrderRequest,
    CreateOrderRequestStopLoss,
    CreateOrderRequestTakeProfit,
    CreateWhitelistedAddressRequest,
    MLegOrderLeg,
    PatchOrderRequest,
    TokenizationMintRequest,
    TravelRuleInfo,
    TravelRuleManualEntry,
    UpdateWhitelistedAddressTravelRuleInfoRequest,
)

# Pre-codegen public names kept as aliases of the OpenAPI-generated request types.
PostOrderRequest = CreateOrderRequest
PostOrderRequestStopLoss = CreateOrderRequestStopLoss
PostOrderRequestTakeProfit = CreateOrderRequestTakeProfit
from alpaca.trading.enums import (
    AssetClass,
    AssetExchange,
    AssetsStatus,
    AssetStatus,
    CalendarDateType,
    CalendarTimezoneParameter,
    ContractType,
    CorporateActionDateType,
    CorporateActionType,
    CryptoChain,
    Exchange,
    ExerciseStyle,
    GetAccountActivitiesCategoryParameter,
    GetAccountActivitiesDirectionParameter,
    GetAllOrdersStatusParameter,
    GetV2CorporateActionsAnnouncementsDateTypeParameter,
    LegacyCalendarDateTypeParameter,
    LocateStatus,
    OptionContractStyle,
    OptionContractType,
    OrderClass,
    OrderSide,
    OrderType,
    PositionIntent,
    QueryOrderStatus,
    TimeInForce,
    TokenizationIssuer,
    TokenizationNetwork,
    TokenizationRequestStatus,
    TokenizationRequestType,
    V2WalletsNetworkParameter,
)


class ClosePositionRequest(NonEmptyRequest):
    """
    Attributes:
        qty (str): The number of shares to liquidate.
        percentage (str): The percentage of shares to liquidate.
    """

    qty: Optional[str] = None
    percentage: Optional[str] = None

    @field_validator("qty", "percentage")
    @classmethod
    def _reject_blank_size(
        cls, value: Optional[str], info: ValidationInfo
    ) -> Optional[str]:
        if value is not None and not value.strip():
            raise ValueError(f"{info.field_name} must not be blank")
        return value

    @model_validator(mode="before")
    def root_validator(cls, values: dict) -> dict:
        qty = values.get("qty", None)
        percentage = values.get("percentage", None)
        if qty is None and percentage is None:
            raise ValueError(
                "qty or percentage must be given to the ClosePositionRequest, got None for both."
            )

        if qty is not None and percentage is not None:
            raise ValueError(
                "Only one of qty or percentage must be given to the ClosePositionRequest, got both."
            )

        return values


class GetPortfolioHistoryRequest(NonEmptyRequest):
    """
    Attributes:
        period (Optional[str]): The duration of the data in number + unit, such as 1D. unit can be D for day, W for
          week, M for month and A for year. Defaults to 1M.
        timeframe (Optional[str]): The resolution of time window. 1Min, 5Min, 15Min, 1H, or 1D. If omitted, 1Min for
          less than 7 days period, 15Min for less than 30 days, or otherwise 1D.
        intraday_reporting (Optional[str]): this specfies which timestamps to return data points
        start (Optional[datetime]): The timestamp the data is returned starting from in RFC3339 format (including timezone specification).
        pnl_reset (Optional[str]): efines how we are calculating the baseline values for Profit And Loss (pnl) for queries with timeframe less than 1D (intraday queries).
        end (Optional[datetime]): The timestamp the data is returned up to in RFC3339 format (including timezone specification).
        date_end (Optional[date]): The date the data is returned up to. Defaults to the current market date (rolls over
          at the market open if extended_hours is false, otherwise at 7am ET).
        extended_hours (Optional[bool]): If true, include extended hours in the result. This is effective only for
          timeframe less than 1D.
        cashflow_types (Optional[str]): The cashflow activities to include in the report
    """

    period: Optional[str] = None
    timeframe: Optional[str] = None
    intraday_reporting: Optional[str] = None
    start: Optional[datetime] = None
    pnl_reset: Optional[str] = None
    end: Optional[datetime] = None
    date_end: Optional[date] = None
    extended_hours: Optional[bool] = None
    cashflow_types: Optional[str] = None


class GetCalendarRequest(NonEmptyRequest):
    """
    Represents the optional filtering you can do when requesting a Calendar object.

    Attributes:
        start (Optional[date]): Inclusive range start. Date-time strings are accepted.
        end (Optional[date]): Inclusive range end. Date-time strings are accepted.
        date_type (Optional[CalendarDateType]): ``TRADING`` or ``SETTLEMENT``.
    """

    start: Optional[date] = None
    end: Optional[date] = None
    date_type: Optional[Union[CalendarDateType, LegacyCalendarDateTypeParameter]] = None


@_deprecated(
    "CreateWatchlistRequest is a temporary compatibility shape and will be replaced "
    "by the OpenAPI-generated CreateWatchlistRequest in a future release.",
    category=None,
)
@_warn_on_direct_instantiation(
    "CreateWatchlistRequest is a temporary compatibility shape and will be replaced "
    "by the OpenAPI-generated CreateWatchlistRequest in a future release."
)
class CreateWatchlistRequest(NonEmptyRequest):
    """
    Represents the fields you can specify when creating a Watchlist

    Attributes:
        name(str): Name of the Watchlist
        symbols(List[str]): Symbols of Assets to watch
    """

    name: str
    symbols: List[str]


@_deprecated(
    "UpdateWatchlistRequest is a temporary compatibility shape and will be replaced "
    "by the OpenAPI-generated UpdateWatchlistRequest in a future release.",
    category=None,
)
@_warn_on_direct_instantiation(
    "UpdateWatchlistRequest is a temporary compatibility shape and will be replaced "
    "by the OpenAPI-generated UpdateWatchlistRequest in a future release."
)
class UpdateWatchlistRequest(NonEmptyRequest):
    """
    Represents the fields you can specify when updating a Watchlist

    Attributes:
        name(Optional[str]): Name of the Watchlist
        symbols(Optional[List[str]]): Symbols of Assets to watch
    """

    name: Optional[str] = None
    symbols: Optional[List[str]] = None

    @model_validator(mode="before")
    def root_validator(cls, values: dict) -> dict:
        if ("name" not in values or values["name"] is None) and (
            "symbols" not in values or values["symbols"] is None
        ):
            raise ValueError("One of 'name' or 'symbols' must be defined")

        return values


class GetAssetsRequest(NonEmptyRequest):
    """
    When querying for available assets, this model provides the parameters that can be filtered by.

    Attributes:
        status (Optional[AssetStatus]): The active status of the asset.
        asset_class (Optional[AssetClass]): The type of asset (i.e. us_equity, crypto).
        exchange (Optional[AssetExchange]): The exchange the asset trades on.
        attributes (Optional[str]): Comma separated values to query for more than one attribute.
    """

    status: Optional[Union[AssetStatus, AssetsStatus]] = None
    asset_class: Optional[AssetClass] = None
    exchange: Optional[Union[AssetExchange, Exchange]] = None
    attributes: Optional[str] = None


@_deprecated(
    "TakeProfitRequest is deprecated; use CreateOrderRequestTakeProfit instead.",
    category=None,
)
@_warn_on_direct_instantiation(
    "TakeProfitRequest is deprecated; use CreateOrderRequestTakeProfit instead."
)
class TakeProfitRequest(NonEmptyRequest):
    """
    Used for providing take profit details for a bracket order.

    Attributes:
        limit_price (float): The execution price for exiting a profitable trade.
    """

    limit_price: float


@_deprecated(
    "StopLossRequest is deprecated; use CreateOrderRequestStopLoss instead.",
    category=None,
)
@_warn_on_direct_instantiation(
    "StopLossRequest is deprecated; use CreateOrderRequestStopLoss instead."
)
class StopLossRequest(NonEmptyRequest):
    """
    Used for providing stop loss details for a bracket order.

    Attributes:
        stop_price (float): The price at which the stop loss is triggered.
        limit_price (Optional[float]): The execution price for exiting a losing trade. If not provided, the
            stop loss will execute as a market order.
    """

    stop_price: float
    limit_price: Optional[float] = None


@_deprecated("OptionLegRequest is deprecated; use MLegOrderLeg instead.", category=None)
@_warn_on_direct_instantiation(
    "OptionLegRequest is deprecated; use MLegOrderLeg instead."
)
class OptionLegRequest(NonEmptyRequest):
    """
    Used for providing details for a leg of a multi-leg order.

    Attributes:
        symbol (str): The symbol identifier for the asset being traded.
        ratio_qty (float): The proportional quantity of this leg in relation to the overall multi-leg order quantity.
        side (Optional[OrderSide]): Represents the side this order was on.
        position_intent (Optional[PositionIntent]): Represents the position strategy for this leg.
    """

    symbol: str
    ratio_qty: float
    side: Optional[OrderSide] = None
    position_intent: Optional[PositionIntent] = None

    @model_validator(mode="before")
    def root_validator(cls, values: dict) -> dict:
        # Union fields may offer other models (e.g. MLegOrderLeg) to this validator.
        if not isinstance(values, dict):
            return values

        side = values.get("side", None)
        position_intent = values.get("position_intent", None)

        if side is None and position_intent is None:
            raise ValueError(
                "at least one of side or position_intent must be provided for OptionLegRequest"
            )

        return values


class GetOrdersRequest(NonEmptyRequest):
    """Contains data for submitting a request to retrieve orders.

    Attributes:
        status (Optional[QueryOrderStatus]): Order status to be queried. open, closed or all. Defaults to open. Not same as OrderStatus property of Order.
        limit (Optional[int]): The maximum number of orders in response. Defaults to 50 and max is 500.
        after (Optional[datetime]): The response will include only ones submitted after this timestamp.
        until (Optional[datetime]): The response will include only ones submitted until this timestamp.
        direction (Optional[Sort]): The chronological order of response based on the submission time. asc or desc. Defaults to desc.
        nested (Optional[bool]): If true, the legs of complex orders (such as :class:`~alpaca.trading.enums.OrderClass.OCO`, :class:`~alpaca.trading.enums.OrderClass.OTO`, or :class:`~alpaca.trading.enums.OrderClass.BRACKET`) are rolled up under the legs field of the primary order. Defaults to false.
        side (Optional[OrderSide]): Filters down to orders that have a matching side field set.
        symbols (Optional[List[str]]): List of symbols to filter by.
    """

    status: Optional[Union[QueryOrderStatus, GetAllOrdersStatusParameter]] = None
    limit: Optional[int] = None  # not pagination = None
    after: Optional[datetime] = None
    until: Optional[datetime] = None
    direction: Optional[Sort] = None
    nested: Optional[bool] = None
    side: Optional[OrderSide] = None
    symbols: Optional[List[str]] = None


class GetOrderByIdRequest(NonEmptyRequest):
    """Contains data for submitting a request to retrieve a single order by its order id.

    Attributes:
        nested (bool): If true, the legs of complex orders (such as :class:`~alpaca.trading.enums.OrderClass.OCO`, :class:`~alpaca.trading.enums.OrderClass.OTO`, or :class:`~alpaca.trading.enums.OrderClass.BRACKET`) are rolled up under the legs field of the primary order. Note that while the API endpoint defaults to false when omitted, this request model requires an explicit boolean value.
    """

    nested: bool


def _enum_value_matches(value: Any, expected: Union[OrderClass, OrderType]) -> bool:
    # OrderClass/OrderType are (str, Enum) subclasses, so plain `==` already treats a
    # raw string like "bracket" and OrderClass.BRACKET as equal. This wrapper exists
    # purely for readability at call sites, not because it adds extra matching logic.
    return value == expected


def _field_is_set(values: dict, field: str) -> bool:
    return values.get(field, None) is not None


def _validate_mleg_order_type(values: dict) -> None:
    if not _enum_value_matches(values.get("order_class"), OrderClass.MLEG):
        return

    order_type = values.get("type")
    if not (
        _enum_value_matches(order_type, OrderType.MARKET)
        or _enum_value_matches(order_type, OrderType.LIMIT)
    ):
        raise ValueError("mleg order class only supports market and limit orders.")


def _validate_advanced_order_class_requirements(values: dict) -> None:
    order_class = values.get("order_class")
    # Normalize to the plain string label (e.g. "bracket") whether the caller passed
    # the raw string or the OrderClass enum member, since formatting an enum member
    # directly would render as "OrderClass.BRACKET" instead of "bracket".
    order_class_label = (
        order_class.value if isinstance(order_class, OrderClass) else order_class
    )

    if _enum_value_matches(order_class, OrderClass.BRACKET) or _enum_value_matches(
        order_class, OrderClass.OCO
    ):
        if not _field_is_set(values, "take_profit"):
            raise ValueError(
                f"{order_class_label} orders require take_profit.limit_price."
            )
        if not _field_is_set(values, "stop_loss"):
            raise ValueError(
                f"{order_class_label} orders require stop_loss.stop_price."
            )

    elif _enum_value_matches(order_class, OrderClass.OTO):
        if not _field_is_set(values, "take_profit") and not _field_is_set(
            values, "stop_loss"
        ):
            raise ValueError("oto orders require either take_profit or stop_loss.")


def _reject_non_positive(value: Any, field_name: str) -> None:
    """Reject a value Pydantic can coerce to a non-positive number.

    This runs before coercion, so it has to parse numeric strings and numeric
    types such as Decimal and NumPy scalars. Values that cannot be parsed,
    including non-numeric strings, are left for Pydantic to reject.
    """
    if value is None:
        return
    try:
        number = float(value)
    except (TypeError, ValueError):
        return
    if number <= 0:
        raise ValueError(f"{field_name} must be greater than 0")


def validate_replace_order_bounds(
    order_data: Union["PatchOrderRequest", "ReplaceOrderRequest"],
) -> None:
    """Reject non-positive ``qty``, ``stop_price`` and ``trail`` on a replace request.

    ``ReplaceOrderRequest`` enforces this on construction. The generated
    ``PatchOrderRequest`` does not, so the client applies the same checks to both
    types before sending.
    """
    _reject_non_positive(getattr(order_data, "qty", None), "qty")
    _reject_non_positive(getattr(order_data, "stop_price", None), "stop_price")
    _reject_non_positive(getattr(order_data, "trail", None), "trail")


@_deprecated(
    "ReplaceOrderRequest is deprecated; use PatchOrderRequest instead.", category=None
)
@_warn_on_direct_instantiation(
    "ReplaceOrderRequest is deprecated; use PatchOrderRequest instead."
)
class ReplaceOrderRequest(NonEmptyRequest):
    """Contains data for submitting a request to replace an order.

    Attributes:
        qty (Optional[int]): Number of shares to trade
        time_in_force (Optional[TimeInForce]): The new expiration logic of the order.
        limit_price (Optional[float]): Required if type of order being replaced is limit or stop_limit
        stop_price (Optional[float]): Required if type of order being replaced is stop or stop_limit
        trail (Optional[float]): The new value of the trail_price or trail_percent value (works only for type=“trailing_stop”)
        client_order_id (Optional[str]): A unique identifier for the order.
    """

    qty: Optional[int] = None
    time_in_force: Optional[TimeInForce] = None
    limit_price: Optional[float] = None
    stop_price: Optional[float] = None
    trail: Optional[float] = None
    client_order_id: Optional[str] = None

    @model_validator(mode="before")
    def root_validator(cls, values: dict) -> dict:
        # Keep the pre-coercion signature. Compare numeric strings such as
        # qty="4" as numbers, and leave the raw values for Pydantic to coerce.
        if isinstance(values, dict):
            _reject_non_positive(values.get("qty"), "qty")
            _reject_non_positive(values.get("stop_price"), "stop_price")
            _reject_non_positive(values.get("trail"), "trail")

        return values


@_deprecated(
    "CancelOrderResponse is deprecated; use CanceledOrderResponse instead.",
    category=None,
)
@_warn_on_direct_instantiation(
    "CancelOrderResponse is deprecated; use CanceledOrderResponse instead."
)
class CancelOrderResponse(ModelWithID):
    """
    Data returned after requesting to cancel an order. It contains the cancel status of an order.

    Attributes:
        id (UUID): The order id
        status (int): The HTTP status returned after attempting to cancel the order.
        body (Dict[str, Any]): an error description
    """

    status: int
    body: Optional[Dict[str, Any]] = None


@_deprecated(
    "OrderRequest is deprecated; use CreateOrderRequest instead.", category=None
)
@_warn_on_direct_instantiation(
    "OrderRequest is deprecated; use CreateOrderRequest instead."
)
class OrderRequest(NonEmptyRequest):
    """A base class for requests for creating an order. You probably shouldn't directly use
    this class when submitting an order. Instead, use one of the order type specific classes.

    Attributes:
        symbol (str): The symbol identifier for the asset being traded. Required for all order classes other than
            mleg.
        qty (Optional[float]): The number of shares to trade. Fractional qty for stocks only with market orders.
            Required for mleg order class.
        notional (Optional[float]): The base currency value of the shares to trade. For stocks, only works with MarketOrders.
            **Does not work with qty**.
        side (Optional[OrderSide]): Whether the order will buy or sell the asset. Either side or position_intent is required for all order classes other than mleg.
        type (OrderType): The execution logic type of the order (market, limit, etc).
        time_in_force (TimeInForce): The expiration logic of the order.
        extended_hours (Optional[bool]): Whether the order can be executed during extended hours.
        client_order_id (Optional[str]): A string to identify which client submitted the order.
        order_class (Optional[OrderClass]): The class of the order. Simple orders have no other legs.
        legs (Optional[List[OptionLegRequest]]): For multi-leg option orders, the legs of the order If specified (must contain at least 2 but no more than 4 legs for options).
            Otherwise, for equities, a list of individual orders.
        take_profit (Optional[TakeProfitRequest]): For orders with multiple legs, an order to exit a profitable trade.
        stop_loss (Optional[StopLossRequest]): For orders with multiple legs, an order to exit a losing trade.
        position_intent (Optional[PositionIntent]): An enum to indicate the desired position strategy: BTO, BTC, STO, STC.
    """

    symbol: Optional[str] = None
    qty: Optional[float] = None
    notional: Optional[float] = None
    side: Optional[OrderSide] = None
    type: OrderType
    time_in_force: TimeInForce
    order_class: Optional[OrderClass] = None
    extended_hours: Optional[bool] = None
    client_order_id: Optional[str] = None
    legs: Optional[List[Union[OptionLegRequest, MLegOrderLeg]]] = None
    take_profit: Optional[Union[TakeProfitRequest, CreateOrderRequestTakeProfit]] = None
    stop_loss: Optional[Union[StopLossRequest, CreateOrderRequestStopLoss]] = None
    position_intent: Optional[PositionIntent] = None

    @model_validator(mode="before")
    def root_validator(cls, values: dict) -> dict:
        qty_set = _field_is_set(values, "qty")
        notional_set = _field_is_set(values, "notional")

        if not qty_set and not notional_set:
            raise ValueError("At least one of qty or notional must be provided")
        elif qty_set and notional_set:
            raise ValueError("Both qty and notional can not be set.")

        _validate_mleg_order_type(values)
        _validate_advanced_order_class_requirements(values)

        # mleg-related checks
        if _enum_value_matches(values.get("order_class"), OrderClass.MLEG):
            if not qty_set:
                raise ValueError("qty is required for the mleg order class.")
            if "legs" not in values or values["legs"] is None:
                raise ValueError("legs is required for the mleg order class.")
            l_len = len(values["legs"])
            if l_len > 4:
                raise ValueError("At most 4 legs are allowed for the mleg order class.")
            if l_len < 2:
                raise ValueError(
                    "At least 2 legs are required for the mleg order class."
                )
            # legs may still be dicts here, since this runs before field validation
            n_unique = len(
                set(
                    l["symbol"] if isinstance(l, dict) else l.symbol
                    for l in values["legs"]
                )
            )
            if n_unique != l_len:
                raise ValueError("All legs must have unique symbols.")
        else:
            if "symbol" not in values or values["symbol"] is None:
                raise ValueError(
                    "symbol is required for all order classes other than mleg."
                )
            if "side" not in values or values["side"] is None:
                raise ValueError(
                    "side is required for all order classes other than mleg."
                )

        return values


# All order-type-specific price/trail fields across the OrderRequest subclasses.
# Any field in this set that isn't in a given order type's `allowed_fields` is
# rejected outright rather than silently ignored (pydantic's default `extra="ignore"`
# would otherwise drop it without telling the caller their input had no effect).
_ORDER_TYPE_SPECIFIC_FIELDS = (
    "limit_price",
    "stop_price",
    "trail_price",
    "trail_percent",
)


def _raise_for_unsupported_price_fields(
    values: dict, order_type: OrderType, allowed_fields: List[str]
) -> None:
    unsupported_fields = [
        field for field in _ORDER_TYPE_SPECIFIC_FIELDS if field not in allowed_fields
    ]
    for field in unsupported_fields:
        if values.get(field, None) is not None:
            raise ValueError(f"{field} is not supported for {order_type.value} orders.")


@_deprecated(
    "MarketOrderRequest is deprecated; use CreateOrderRequest instead.", category=None
)
@_warn_on_direct_instantiation(
    "MarketOrderRequest is deprecated; use CreateOrderRequest instead."
)
class MarketOrderRequest(OrderRequest):
    """
    Used to submit a market order.

    Attributes:
        symbol (str): The symbol identifier for the asset being traded. Required for all order classes other than
            mleg.
        qty (Optional[float]): The number of shares to trade. Fractional qty for stocks only with market orders.
        notional (Optional[float]): The base currency value of the shares to trade. For stocks, only works with MarketOrders.
            **Does not work with qty**.
        side (OrderSide): Whether the order will buy or sell the asset. Required for all order classes other than mleg.
        type (OrderType): The execution logic type of the order (market, limit, etc).
        time_in_force (TimeInForce): The expiration logic of the order.
        extended_hours (Optional[bool]): Whether the order can be executed during extended hours.
        client_order_id (Optional[str]): A string to identify which client submitted the order.
        order_class (Optional[OrderClass]): The class of the order. Simple orders have no other legs.
        legs (Optional[List[OptionLegRequest]]): For multi-leg option orders, the legs of the order. At most 4 legs are allowed for options.
        take_profit (Optional[TakeProfitRequest]): For orders with multiple legs, an order to exit a profitable trade.
        stop_loss (Optional[StopLossRequest]): For orders with multiple legs, an order to exit a losing trade.
        position_intent (Optional[PositionIntent]): An enum to indicate the desired position strategy: BTO, BTC, STO, STC.
    """

    def __init__(self, **data: Any) -> None:
        data["type"] = OrderType.MARKET

        super().__init__(**data)

    @model_validator(mode="before")
    def root_validator(cls, values: dict) -> dict:
        # noinspection PyCallingNonCallable
        super().root_validator(values)
        _raise_for_unsupported_price_fields(values, OrderType.MARKET, [])
        return values


@_deprecated(
    "StopOrderRequest is deprecated; use CreateOrderRequest instead.", category=None
)
@_warn_on_direct_instantiation(
    "StopOrderRequest is deprecated; use CreateOrderRequest instead."
)
class StopOrderRequest(OrderRequest):
    """
    Used to submit a stop order.

    Attributes:
        symbol (str): The symbol identifier for the asset being traded
        qty (Optional[float]): The number of shares to trade. Fractional qty for stocks only with market orders.
        notional (Optional[float]): The base currency value of the shares to trade. For stocks, only works with MarketOrders.
            **Does not work with qty**.
        side (OrderSide): Whether the order will buy or sell the asset.
        type (OrderType): The execution logic type of the order (market, limit, etc).
        time_in_force (TimeInForce): The expiration logic of the order.
        extended_hours (Optional[bool]): Whether the order can be executed during extended hours.
        client_order_id (Optional[str]): A string to identify which client submitted the order.
        order_class (Optional[OrderClass]): The class of the order. Simple orders have no other legs.
        legs (Optional[List[OptionLegRequest]]): For multi-leg option orders, the legs of the order. At most 4 legs are allowed for options.
        take_profit (Optional[TakeProfitRequest]): For orders with multiple legs, an order to exit a profitable trade.
        stop_loss (Optional[StopLossRequest]): For orders with multiple legs, an order to exit a losing trade.
        stop_price (float): The price at which the stop order is converted to a market order or a stop limit
            order is converted to a limit order.
        position_intent (Optional[PositionIntent]): An enum to indicate the desired position strategy: BTO, BTC, STO, STC.
    """

    stop_price: float

    def __init__(self, **data: Any) -> None:
        data["type"] = OrderType.STOP

        super().__init__(**data)

    @model_validator(mode="before")
    def root_validator(cls, values: dict) -> dict:
        # noinspection PyCallingNonCallable
        super().root_validator(values)
        _raise_for_unsupported_price_fields(values, OrderType.STOP, ["stop_price"])
        return values


@_deprecated(
    "LimitOrderRequest is deprecated; use CreateOrderRequest instead.", category=None
)
@_warn_on_direct_instantiation(
    "LimitOrderRequest is deprecated; use CreateOrderRequest instead."
)
class LimitOrderRequest(OrderRequest):
    """
    Used to submit a limit order.

    Attributes:
        symbol (str): The symbol identifier for the asset being traded
        qty (Optional[float]): The number of shares to trade. Fractional qty for stocks only with market orders.
        notional (Optional[float]): The base currency value of the shares to trade. For stocks, only works with MarketOrders.
            **Does not work with qty**.
        side (OrderSide): Whether the order will buy or sell the asset.
        type (OrderType): The execution logic type of the order (market, limit, etc).
        time_in_force (TimeInForce): The expiration logic of the order.
        extended_hours (Optional[bool]): Whether the order can be executed during extended hours.
        client_order_id (Optional[str]): A string to identify which client submitted the order.
        order_class (Optional[OrderClass]): The class of the order. Simple orders have no other legs.
        legs (Optional[List[OptionLegRequest]]): For multi-leg option orders, the legs of the order. At most 4 legs are allowed for options.
        take_profit (Optional[TakeProfitRequest]): For orders with multiple legs, an order to exit a profitable trade.
        stop_loss (Optional[StopLossRequest]): For orders with multiple legs, an order to exit a losing trade.
        limit_price (Optional[float]): The worst fill price for a limit or stop limit order. This field is optional
            at the model-field level because the requirement depends on the order class. It is required for simple,
            bracket, oto, and mleg limit orders, but may be omitted for oco orders when the exit limit price is supplied
            via take_profit.limit_price. For the mleg order class, this is specified such that a positive value indicates
            a debit (representing a cost or payment to be made) while a negative value signifies a credit (reflecting an
            amount to be received).
        position_intent (Optional[PositionIntent]): An enum to indicate the desired position strategy: BTO, BTC, STO, STC.
    """

    limit_price: Optional[float] = None

    def __init__(self, **data: Any) -> None:
        data["type"] = OrderType.LIMIT

        super().__init__(**data)

    @model_validator(mode="before")
    def root_validator(cls, values: dict) -> dict:
        # noinspection PyCallingNonCallable
        super().root_validator(values)
        _raise_for_unsupported_price_fields(values, OrderType.LIMIT, ["limit_price"])
        if values.get("order_class", "") != OrderClass.OCO:
            limit_price = values.get("limit_price", None)
            if limit_price is None:
                raise ValueError("limit_price is required")
        return values


@_deprecated(
    "StopLimitOrderRequest is deprecated; use CreateOrderRequest instead.",
    category=None,
)
@_warn_on_direct_instantiation(
    "StopLimitOrderRequest is deprecated; use CreateOrderRequest instead."
)
class StopLimitOrderRequest(OrderRequest):
    """
    Used to submit a stop limit order.

    Attributes:
        symbol (str): The symbol identifier for the asset being traded
        qty (Optional[float]): The number of shares to trade. Fractional qty for stocks only with market orders.
        notional (Optional[float]): The base currency value of the shares to trade. For stocks, only works with MarketOrders.
            **Does not work with qty**.
        side (OrderSide): Whether the order will buy or sell the asset.
        type (OrderType): The execution logic type of the order (market, limit, etc).
        time_in_force (TimeInForce): The expiration logic of the order.
        extended_hours (Optional[bool]): Whether the order can be executed during extended hours.
        client_order_id (Optional[str]): A string to identify which client submitted the order.
        order_class (Optional[OrderClass]): The class of the order. Simple orders have no other legs.
        legs (Optional[List[OptionLegRequest]]): For multi-leg option orders, the legs of the order. At most 4 legs are allowed for options.
        take_profit (Optional[TakeProfitRequest]): For orders with multiple legs, an order to exit a profitable trade.
        stop_loss (Optional[StopLossRequest]): For orders with multiple legs, an order to exit a losing trade.
        stop_price (float): The price at which the stop order is converted to a market order or a stop limit
            order is converted to a limit order.
        limit_price (float): The worst fill price for a limit or stop limit order. For the mleg order class, this
            is specified such that a positive value indicates a debit (representing a cost or payment to be made) while a
            negative value signifies a credit (reflecting an amount to be received).
        position_intent (Optional[PositionIntent]): An enum to indicate the desired position strategy: BTO, BTC, STO, STC.
    """

    stop_price: float
    limit_price: float

    def __init__(self, **data: Any) -> None:
        data["type"] = OrderType.STOP_LIMIT

        super().__init__(**data)

    @model_validator(mode="before")
    def root_validator(cls, values: dict) -> dict:
        # noinspection PyCallingNonCallable
        super().root_validator(values)
        _raise_for_unsupported_price_fields(
            values, OrderType.STOP_LIMIT, ["limit_price", "stop_price"]
        )
        return values


@_deprecated(
    "TrailingStopOrderRequest is deprecated; use CreateOrderRequest instead.",
    category=None,
)
@_warn_on_direct_instantiation(
    "TrailingStopOrderRequest is deprecated; use CreateOrderRequest instead."
)
class TrailingStopOrderRequest(OrderRequest):
    """
    Used to submit a trailing stop order.

    Attributes:
        symbol (str): The symbol identifier for the asset being traded
        qty (Optional[float]): The number of shares to trade. Fractional qty for stocks only with market orders.
        notional (Optional[float]): The base currency value of the shares to trade. For stocks, only works with MarketOrders.
            **Does not work with qty**.
        side (OrderSide): Whether the order will buy or sell the asset.
        type (OrderType): The execution logic type of the order (market, limit, etc).
        time_in_force (TimeInForce): The expiration logic of the order.
        extended_hours (Optional[bool]): Whether the order can be executed during extended hours.
        client_order_id (Optional[str]): A string to identify which client submitted the order.
        order_class (Optional[OrderClass]): The class of the order. Simple orders have no other legs.
        legs (Optional[List[OptionLegRequest]]): For multi-leg option orders, the legs of the order. At most 4 legs are allowed for options.
        take_profit (Optional[TakeProfitRequest]): For orders with multiple legs, an order to exit a profitable trade.
        stop_loss (Optional[StopLossRequest]): For orders with multiple legs, an order to exit a losing trade.
        trail_price (Optional[float]): The absolute price difference by which the trailing stop will trail.
        trail_percent (Optional[float]): The percent price difference by which the trailing stop will trail.
        position_intent (Optional[PositionIntent]): An enum to indicate the desired position strategy: BTO, BTC, STO, STC.
    """

    trail_price: Optional[float] = None
    trail_percent: Optional[float] = None

    def __init__(self, **data: Any) -> None:
        data["type"] = OrderType.TRAILING_STOP

        super().__init__(**data)

    @model_validator(mode="before")
    def root_validator(cls, values: dict) -> dict:
        # noinspection PyCallingNonCallable
        super().root_validator(values)
        _raise_for_unsupported_price_fields(
            values, OrderType.TRAILING_STOP, ["trail_price", "trail_percent"]
        )
        trail_percent_set = _field_is_set(values, "trail_percent")
        trail_price_set = _field_is_set(values, "trail_price")

        if not trail_percent_set and not trail_price_set:
            raise ValueError(
                "Either trail_percent or trail_price must be set for a trailing stop order."
            )
        elif trail_percent_set and trail_price_set:
            raise ValueError("Both trail_percent and trail_price cannot be set.")

        return values


class GetCorporateAnnouncementsRequest(NonEmptyRequest):
    """
    Contains parameters for querying corporate action data.
    Attributes:
        ca_types (List[CorporateActionType]): A list of corporate action types.
        since (date): The start (inclusive) of the date range when searching corporate action announcements.
            The date range is limited to 90 days.
        until (date): The end (inclusive) of the date range when searching corporate action announcements.
            The date range is limited to 90 days.
        symbol (Optional[str]): The symbol of the company initiating the announcement.
        cusip (Optional[str]): The CUSIP of the company initiating the announcement.
        date_type (Optional[CorporateActionDateType]): The date type for the announcement.
    """

    ca_types: List[CorporateActionType]
    since: date
    until: date
    symbol: Optional[str] = None
    cusip: Optional[str] = None
    date_type: Optional[
        Union[
            CorporateActionDateType, GetV2CorporateActionsAnnouncementsDateTypeParameter
        ]
    ] = None

    @model_validator(mode="before")
    def root_validator(cls, values: dict) -> dict:
        since = pd.Timestamp(values.get("since")).date()
        until = pd.Timestamp(values.get("until")).date()

        if (
            since is not None
            and until is not None
            and (until - since) > timedelta(days=90)
        ):
            raise ValueError("The date range is limited to 90 days.")

        return values


def _strike_price_warning_is_internal(frame, model_cls: type) -> bool:
    """Pydantic frames, and a subclass ``__init__`` that only forwards into them.

    The forwarding ``__init__`` is the same file as the call that constructs the
    subclass, so stopping there hides the line that passed the string.
    """

    filename = frame.f_code.co_filename.replace("\\", "/")
    if "/pydantic/" in filename:
        return True
    if frame.f_code.co_name != "__init__" or not frame.f_code.co_varnames:
        return False
    instance = frame.f_locals.get(frame.f_code.co_varnames[0])
    return isinstance(instance, model_cls)


class GetOptionContractsRequest(NonEmptyRequest):
    """
    Used to fetch option contracts for a given underlying symbol.

    Attributes:
        underlying_symbols (Optional[List[str]]): The underlying symbols for the option contracts to be returned. (e.g. ["AAPL", "SPY"])
        status (Optional[AssetStatus]): The status of the asset.
        expiration_date (Optional[Union[date, str]]): The expiration date of the option contract. (YYYY-MM-DD)
        expiration_date_gte (Optional[Union[date, str]]): The expiration date of the option contract greater than or equal to. (YYYY-MM-DD)
        expiration_date_lte (Optional[Union[date, str]]): The expiration date of the option contract less than or equal to. (YYYY-MM-DD)
        root_symbol (Optional[str]): The option root symbol.
        type (Optional[ContractType]): The option contract type.
        style (Optional[ExerciseStyle]): The option contract style.
        strike_price_gte (Optional[float]): The option contract strike price greater than or equal to.

          .. deprecated:: 0.50.0
              Passing a ``str`` is deprecated. Pass a ``float`` instead. A blank string is treated as unset.
        strike_price_lte (Optional[float]): The option contract strike price less than or equal to.

          .. deprecated:: 0.50.0
              Passing a ``str`` is deprecated. Pass a ``float`` instead. A blank string is treated as unset.
        show_deliverables (Optional[bool]): Include each contract's deliverables. The list endpoint omits them unless this is true.
        ppind (Optional[bool]): Filter by Penny Program eligibility. True returns only contracts eligible for penny price increments.
        limit (Optional[int]): The number of contracts to limit per page (default=100, max=10000).
        page_token (Optional[str]): Pagination token to continue from. The value to pass here is returned in specific
            requests when more data is available than the request limit allows.
    """

    underlying_symbols: Optional[List[str]] = None
    status: Optional[Union[AssetStatus, AssetsStatus]] = AssetStatus.ACTIVE
    expiration_date: Optional[Union[date, str]] = None
    expiration_date_gte: Optional[Union[date, str]] = None
    expiration_date_lte: Optional[Union[date, str]] = None
    root_symbol: Optional[str] = None
    type: Optional[Union[ContractType, OptionContractType]] = None
    style: Optional[Union[ExerciseStyle, OptionContractStyle]] = None
    strike_price_gte: Optional[float] = None
    strike_price_lte: Optional[float] = None
    show_deliverables: Optional[bool] = None
    ppind: Optional[bool] = None

    limit: Optional[int] = None
    page_token: Optional[str] = None

    @field_validator("strike_price_gte", "strike_price_lte", mode="before")
    @classmethod
    def deprecate_string_strike_price(cls, value: Any, info: ValidationInfo) -> Any:
        """Accept a numeric string for one release, and treat a blank string as unset."""

        if not isinstance(value, str):
            return value

        blank = not value.strip()
        hint = "Pass None to leave it unset." if blank else "Pass a float instead."

        # Construction and assignment have different depths.
        frame, stacklevel = sys._getframe(1), 2
        while frame is not None and _strike_price_warning_is_internal(frame, cls):
            frame, stacklevel = frame.f_back, stacklevel + 1

        warnings.warn(
            f"Passing {info.field_name} as str is deprecated since 0.50.0 and will "
            f"be removed in a future version. {hint}",
            DeprecationWarning,
            stacklevel=stacklevel,
        )
        return None if blank else value


class GetLocatesRequest(NonEmptyRequest):
    """
    Filters for ``GET /v1/locates``.

    Attributes:
        page_token (Optional[str]): Token for the next page of results.
        limit (Optional[int]): Maximum number of locates to return.
        status (Optional[LocateStatus]): Only return locates with this status. See :class:`~alpaca.trading.enums.LocateStatus`.
        symbol (Optional[str]): Stock symbol.
        start (Optional[date]): Inclusive start date.
        end (Optional[date]): Inclusive end date.
    """

    page_token: Optional[str] = None
    limit: Optional[int] = None
    status: Optional[LocateStatus] = None
    symbol: Optional[str] = None
    start: Optional[date] = None
    end: Optional[date] = None


class GetLocateQuotesRequest(NonEmptyRequest):
    """
    Filters for ``GET /v1/locates/quotes``.

    Attributes:
        symbols (Union[str, List[str]]): Comma-separated symbols, or a list joined on the wire.
    """

    symbols: Union[str, List[str]]

    def to_request_fields(self) -> dict:
        fields = super().to_request_fields()
        if "symbols" in fields:
            fields["symbols"] = comma_separated(fields["symbols"])
        return fields


def _reject_conflicting_activity_dates(values: dict) -> None:
    """``date`` is a single-day filter and cannot be combined with a range."""

    if values.get("date") is None:
        return

    if values.get("after") is not None:
        raise ValueError("Cannot set date and after at the same time")

    if values.get("until") is not None:
        raise ValueError("Cannot set date and until at the same time")


class GetAccountActivitiesRequest(NonEmptyRequest):
    """
    Filters for ``GET /v2/account/activities``.

    ``activity_types`` is sent as one comma-separated query value. It cannot be
    combined with ``category``. ``date`` cannot be combined with ``after`` or
    ``until``.

    The response is one page. Pass the ``id`` of the last activity as
    ``page_token`` to request the next page.
    """

    activity_types: Optional[Union[str, List[str]]] = None
    category: Optional[GetAccountActivitiesCategoryParameter] = None
    order_id: Optional[str] = None
    date: Optional[datetime] = None
    until: Optional[datetime] = None
    after: Optional[datetime] = None
    direction: Optional[GetAccountActivitiesDirectionParameter] = None
    page_size: Optional[int] = None
    page_token: Optional[str] = None

    @model_validator(mode="before")
    def reject_conflicting_filters(cls, values: dict) -> dict:
        if not isinstance(values, dict):
            return values

        _reject_conflicting_activity_dates(values)
        # An empty string or empty list means "no activity types", so it can
        # still be combined with ``category``.
        if values.get("category") is not None and values.get("activity_types"):
            raise ValueError("Cannot set category and activity_types at the same time")

        return values

    def to_request_fields(self) -> dict:
        fields = super().to_request_fields()
        if "activity_types" in fields:
            fields["activity_types"] = comma_separated(fields["activity_types"])
        return fields


class GetAccountActivitiesByTypeRequest(NonEmptyRequest):
    """
    Filters for ``GET /v2/account/activities/{activity_type}``.

    ``date`` cannot be combined with ``after`` or ``until``.
    """

    order_id: Optional[str] = None
    date: Optional[datetime] = None
    until: Optional[datetime] = None
    after: Optional[datetime] = None
    direction: Optional[GetAccountActivitiesDirectionParameter] = None
    page_size: Optional[int] = None
    page_token: Optional[str] = None

    @model_validator(mode="before")
    def reject_conflicting_filters(cls, values: dict) -> dict:
        if not isinstance(values, dict):
            return values

        _reject_conflicting_activity_dates(values)
        return values


def _reject_conflicting_activity_event_filters(values: dict) -> None:
    """Time filters and id filters are separate replay modes."""

    if values.get("since") is not None and values.get("since_id") is not None:
        raise ValueError("Cannot set since and since_id at the same time")

    if values.get("until") is not None and values.get("since") is None:
        raise ValueError("Cannot set until without since")

    if values.get("until_id") is not None and values.get("since_id") is None:
        raise ValueError("Cannot set until_id without since_id")


class ActivityEventsRequest(NonEmptyRequest):
    """
    Query filters for the account-activities SSE stream.

    ``since`` cannot be combined with ``since_id``. ``until`` is the end
    filter for a time range, and ``until_id`` is the end filter for an id
    range. If ``until`` is set, ``since`` is required. If ``until_id`` is set,
    ``since_id`` is required.

    Attributes:
        since (Optional[datetime]): Replay events at or after this time.
        until (Optional[datetime]): Close the stream after this time.
        since_id (Optional[str]): Replay events at or after this id.
        until_id (Optional[str]): Close the stream at this id.
    """

    since: Optional[datetime] = None
    until: Optional[datetime] = None
    since_id: Optional[str] = None
    until_id: Optional[str] = None

    @model_validator(mode="before")
    def reject_conflicting_filters(cls, values: dict) -> dict:
        if not isinstance(values, dict):
            return values

        _reject_conflicting_activity_event_filters(values)
        return values


class GetTokenizationRequestsRequest(NonEmptyRequest):
    """
    Filters for ``GET /v2/tokenization/requests``.
    """

    type: Optional[TokenizationRequestType] = None
    status: Optional[TokenizationRequestStatus] = None
    underlying_symbol: Optional[str] = None
    issuer: Optional[TokenizationIssuer] = None
    network: Optional[TokenizationNetwork] = None
    after: Optional[datetime] = None
    before: Optional[datetime] = None


class GetCryptoWalletsRequest(NonEmptyRequest):
    """
    Filters for ``GET /v2/wallets``.

    Passing ``asset`` returns that asset's wallet and creates one when the
    account does not already have it. Omitting ``asset`` lists wallets that
    already exist.

    For a multi-chain asset, pass ``chain``. If both ``chain`` and ``network``
    are omitted, the API uses the ethereum network, which can provision an
    Ethereum deposit address.

    Attributes:
        asset (Optional[str]): Crypto asset symbol. Setting it creates a wallet when none exists.
        chain (Optional[CryptoChain]): Chain for a multi-chain asset. Takes precedence over ``network``.
        network (Optional[V2WalletsNetworkParameter]): Deprecated network filter.

          .. deprecated:: 0.50.0
              Use ``chain``. When both ``chain`` and ``network`` are omitted, the API defaults to ethereum.
    """

    asset: Optional[str] = None
    chain: Optional[CryptoChain] = None
    network: Optional[V2WalletsNetworkParameter] = None

    @field_validator("network", mode="before")
    @classmethod
    def deprecate_network(cls, value: Any) -> Any:
        """``network`` is deprecated. The API still accepts it."""

        if value is None:
            return value

        frame, stacklevel = sys._getframe(1), 2
        while frame is not None and _strike_price_warning_is_internal(frame, cls):
            frame, stacklevel = frame.f_back, stacklevel + 1

        warnings.warn(
            "GetCryptoWalletsRequest.network is deprecated since 0.50.0 and will "
            "be removed in a future version. Pass chain instead. When both chain "
            "and network are omitted, the API uses the ethereum network.",
            DeprecationWarning,
            stacklevel=stacklevel,
        )
        return value


class GetWalletFeeEstimateRequest(NonEmptyRequest):
    """
    Filters for ``GET /v2/wallets/fees/estimate``.
    """

    asset: Optional[str] = None
    from_address: Optional[str] = None
    to_address: Optional[str] = None
    amount: Optional[str] = None


class SearchVASPsRequest(NonEmptyRequest):
    """
    Filters for ``GET /v2/wallets/travel-rule/vasps``.

    Attributes are snake_case. ``to_request_fields`` sends the specification's
    camelCase query names.
    """

    q: Optional[str] = None
    email_domain: Optional[str] = None
    chainalysis_name: Optional[str] = None
    fields: Optional[str] = None
    page: Optional[int] = None
    per_page: Optional[int] = None
    order: Optional[str] = None
    include_subsidiary_vasps: Optional[bool] = None

    def to_request_fields(self) -> dict:
        fields = super().to_request_fields()
        for python_name, query_name in (
            ("email_domain", "emailDomain"),
            ("chainalysis_name", "chainalysisName"),
            ("include_subsidiary_vasps", "includeSubsidiaryVASPs"),
        ):
            if python_name not in fields:
                continue
            value = fields.pop(python_name)
            if python_name == "include_subsidiary_vasps":
                value = str(value).lower()
            fields[query_name] = value
        return fields


class GetV3CalendarRequest(NonEmptyRequest):
    """
    Filters for ``GET /v3/calendar/{market}``.

    Attributes:
        start (Optional[date]): Inclusive range start.
        end (Optional[date]): Inclusive range end.
        timezone (Optional[CalendarTimezoneParameter]): Timezone of the returned times. Omit it
            for the market's own timezone, or pass ``UTC`` to get UTC. See
            :class:`~alpaca.trading.enums.CalendarTimezoneParameter`.
    """

    start: Optional[date] = None
    end: Optional[date] = None
    timezone: Optional[CalendarTimezoneParameter] = None


class GetV3ClockRequest(NonEmptyRequest):
    """
    Filters for ``GET /v3/clock``.

    Attributes:
        markets (Optional[str]): Comma-separated market codes, such as ``NYSE,LSE``. See the
            `supported markets <https://docs.alpaca.markets/us/reference/clock-1#query-params-markets>`_.
        time (Optional[datetime]): Instant at which to evaluate the clocks.
    """

    markets: Optional[str] = None
    time: Optional[datetime] = None
