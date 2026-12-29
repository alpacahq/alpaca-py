from datetime import date, datetime, timezone
import uuid
import warnings

import pytest
from pydantic import ValidationError

from alpaca.trading.enums import (
    OrderClass,
    OrderGroupRole,
    OrderSide,
    OrderType,
    TimeInForce,
    TradeEvent,
)
from alpaca.trading.models import Calendar, Order, TradeUpdate
from alpaca.trading.requests import (
    GetOrderByIdRequest,
    GetOrdersRequest,
    LimitOrderRequest,
    MarketOrderRequest,
    OptionLegRequest,
    StopLossRequest,
    StopLimitOrderRequest,
    StopOrderRequest,
    TakeProfitRequest,
    TrailingStopOrderRequest,
)


def test_has_qty_or_notional_but_not_both():
    with pytest.raises(ValueError) as e:
        MarketOrderRequest(
            symbol="SPY",
            side=OrderSide.BUY,
            time_in_force=TimeInForce.DAY,
        )

    assert "At least one of qty or notional must be provided" in str(e.value)

    with pytest.raises(ValueError) as e:
        MarketOrderRequest(
            symbol="SPY",
            side=OrderSide.BUY,
            time_in_force=TimeInForce.DAY,
            qty=5,
            notional=5,
        )

    assert "Both qty and notional can not be set." in str(e.value)


def test_notional_works():
    mo = MarketOrderRequest(
        symbol="SPY",
        side=OrderSide.BUY,
        time_in_force=TimeInForce.DAY,
        notional=5,
    )

    lo = LimitOrderRequest(
        symbol="BTC/USD",
        side=OrderSide.BUY,
        limit_price=5,
        time_in_force=TimeInForce.DAY,
        notional=50,
    )

    assert mo.type == OrderType.MARKET

    assert lo.type == OrderType.LIMIT


def test_trailing_stop_order_type():
    with pytest.raises(ValueError) as e:
        TrailingStopOrderRequest(
            symbol="SPY",
            side=OrderSide.BUY,
            time_in_force=TimeInForce.DAY,
            qty=1,
        )

    assert (
        "Either trail_percent or trail_price must be set for a trailing stop order."
        in str(e.value)
    )

    with pytest.raises(ValueError) as e:
        TrailingStopOrderRequest(
            symbol="SPY",
            side=OrderSide.BUY,
            time_in_force=TimeInForce.DAY,
            qty=1,
            trail_percent=2,
            trail_price=5,
        )

    assert "Both trail_percent and trail_price cannot be set." in str(e.value)


def test_order_requests_reject_incompatible_price_fields():
    base_kwargs = {
        "symbol": "SPY",
        "side": OrderSide.BUY,
        "time_in_force": TimeInForce.DAY,
        "qty": 1,
    }

    with pytest.raises(ValueError, match="limit_price is not supported"):
        MarketOrderRequest(**base_kwargs, limit_price=100)

    with pytest.raises(ValueError, match="stop_price is not supported"):
        MarketOrderRequest(**base_kwargs, stop_price=95)

    with pytest.raises(ValueError, match="stop_price is not supported"):
        LimitOrderRequest(**base_kwargs, limit_price=100, stop_price=95)

    with pytest.raises(ValueError, match="limit_price is not supported"):
        StopOrderRequest(**base_kwargs, limit_price=100, stop_price=95)

    with pytest.raises(ValueError, match="limit_price is not supported"):
        TrailingStopOrderRequest(**base_kwargs, limit_price=100, trail_price=1)

    with pytest.raises(ValueError, match="stop_price is not supported"):
        TrailingStopOrderRequest(**base_kwargs, stop_price=95, trail_price=1)

    with pytest.raises(ValueError, match="trail_price is not supported"):
        MarketOrderRequest(**base_kwargs, trail_price=1)

    with pytest.raises(ValueError, match="trail_percent is not supported"):
        MarketOrderRequest(**base_kwargs, trail_percent=1)

    with pytest.raises(ValueError, match="trail_price is not supported"):
        StopOrderRequest(**base_kwargs, stop_price=95, trail_price=1)

    with pytest.raises(ValueError, match="trail_percent is not supported"):
        LimitOrderRequest(**base_kwargs, limit_price=100, trail_percent=1)

    with pytest.raises(ValueError, match="trail_price is not supported"):
        StopLimitOrderRequest(
            **base_kwargs, limit_price=100, stop_price=95, trail_price=1
        )

    StopLimitOrderRequest(**base_kwargs, limit_price=100, stop_price=95)


def test_advanced_order_classes_require_exit_legs():
    base_kwargs = {
        "symbol": "SPY",
        "side": OrderSide.BUY,
        "time_in_force": TimeInForce.DAY,
        "qty": 1,
    }

    with pytest.raises(ValueError, match="bracket orders require take_profit"):
        MarketOrderRequest(**base_kwargs, order_class=OrderClass.BRACKET)

    with pytest.raises(ValueError, match="bracket orders require stop_loss"):
        MarketOrderRequest(
            **base_kwargs,
            order_class=OrderClass.BRACKET,
            take_profit=TakeProfitRequest(limit_price=110),
        )

    with pytest.raises(ValueError, match="oco orders require take_profit"):
        LimitOrderRequest(
            **base_kwargs,
            order_class=OrderClass.OCO,
            stop_loss=StopLossRequest(stop_price=90),
        )

    with pytest.raises(ValueError, match="oco orders require stop_loss"):
        LimitOrderRequest(
            **base_kwargs,
            order_class=OrderClass.OCO,
            take_profit=TakeProfitRequest(limit_price=110),
        )

    with pytest.raises(
        ValueError, match="oto orders require either take_profit or stop_loss"
    ):
        MarketOrderRequest(**base_kwargs, order_class=OrderClass.OTO)

    MarketOrderRequest(
        **base_kwargs,
        order_class=OrderClass.OTO,
        take_profit=TakeProfitRequest(limit_price=110),
    )


def test_advanced_order_class_error_message_uses_plain_string_label():
    # Regression test: the error message must read "bracket orders require ..."
    # rather than "OrderClass.BRACKET orders require ...", whether the caller
    # passes the OrderClass enum member or the equivalent raw string.
    base_kwargs = {
        "symbol": "SPY",
        "side": OrderSide.BUY,
        "time_in_force": TimeInForce.DAY,
        "qty": 1,
    }

    with pytest.raises(ValueError, match="bracket orders require take_profit") as e:
        MarketOrderRequest(**base_kwargs, order_class=OrderClass.BRACKET)
    assert "OrderClass.BRACKET" not in str(e.value)

    with pytest.raises(ValueError, match="bracket orders require take_profit") as e:
        MarketOrderRequest(**base_kwargs, order_class="bracket")
    assert "OrderClass.BRACKET" not in str(e.value)


def test_mleg_order_class_only_supports_market_and_limit_requests():
    legs = [
        OptionLegRequest(symbol="AAPL250117P00200000", ratio_qty=1, side=OrderSide.BUY),
        OptionLegRequest(
            symbol="AAPL250117P00250000", ratio_qty=1, side=OrderSide.SELL
        ),
    ]
    base_kwargs = {
        "qty": 1,
        "time_in_force": TimeInForce.DAY,
        "order_class": OrderClass.MLEG,
        "legs": legs,
    }

    MarketOrderRequest(**base_kwargs)
    LimitOrderRequest(**base_kwargs, limit_price=1)

    with pytest.raises(
        ValueError, match="mleg order class only supports market and limit orders"
    ):
        StopOrderRequest(**base_kwargs, stop_price=1)

    with pytest.raises(
        ValueError, match="mleg order class only supports market and limit orders"
    ):
        StopLimitOrderRequest(**base_kwargs, stop_price=1, limit_price=1)

    with pytest.raises(
        ValueError, match="mleg order class only supports market and limit orders"
    ):
        TrailingStopOrderRequest(**base_kwargs, trail_price=1)


def test_mleg_legs_as_dicts():
    legs = [
        {"symbol": "AAPL250117P00200000", "ratio_qty": 1, "side": OrderSide.BUY},
        {"symbol": "AAPL250117P00250000", "ratio_qty": 1, "side": OrderSide.SELL},
    ]

    order = MarketOrderRequest(
        qty=1, time_in_force=TimeInForce.DAY, order_class=OrderClass.MLEG, legs=legs
    )
    assert all(isinstance(leg, OptionLegRequest) for leg in order.legs)

    with pytest.raises(ValueError, match="All legs must have unique symbols."):
        MarketOrderRequest(
            qty=1,
            time_in_force=TimeInForce.DAY,
            order_class=OrderClass.MLEG,
            legs=[legs[0], legs[0]],
        )


def test_mleg_options() -> None:
    symbols = [
        "AAPL250117P00200000",
        "AAPL250117P00250000",
        "AAPL250117P00300000",
        "AAPL250117P00350000",
        "AAPL250117P00400000",
    ]

    def kwargs_as_string(**kwargs):
        return ", ".join([f"{k}={v}" for k, v in kwargs.items()])

    def order_request_factory(is_market: bool):
        if is_market:

            def factory(warn_validated: bool = True, **kwargs):
                o = MarketOrderRequest(**kwargs)
                if warn_validated:
                    warnings.warn(
                        f"MarketOrderRequest({kwargs_as_string(**kwargs)}) passed validation!"
                    )
                return o

        else:

            def factory(warn_validated: bool = True, **kwargs):
                o = LimitOrderRequest(limit_price=1, **kwargs)
                if warn_validated:
                    warnings.warn(
                        f"LimitOrderRequest({kwargs_as_string(**kwargs)}) passed validation!"
                    )
                return o

        return factory

    for is_mkt in [True, False]:
        o_req = order_request_factory(is_mkt)

        # Good requests
        for sym_index in range(2, 5):
            o_req(
                warn_validated=False,
                qty=1,
                time_in_force=TimeInForce.DAY,
                order_class=OrderClass.MLEG,
                legs=[
                    OptionLegRequest(symbol=symbol, ratio_qty=1, side=OrderSide.BUY)
                    for symbol in symbols[:sym_index]
                ],
            )

        # Bad requests
        with pytest.raises(ValueError) as e:
            # Missing qty
            o_req(
                time_in_force=TimeInForce.DAY,
                order_class=OrderClass.MLEG,
                legs=[
                    OptionLegRequest(
                        symbol=symbols[0], ratio_qty=1, side=OrderSide.BUY
                    ),
                    OptionLegRequest(
                        symbol=symbols[1], ratio_qty=1, side=OrderSide.SELL
                    ),
                ],
            )
        assert "At least one of qty or notional must be provided" in str(e.value)

        with pytest.raises(ValueError) as e:
            # Too few legs
            o_req(
                qty=1,
                time_in_force=TimeInForce.DAY,
                order_class=OrderClass.MLEG,
                legs=[
                    OptionLegRequest(symbol=symbols[0], ratio_qty=1, side=OrderSide.BUY)
                ],
            )
        assert "At least 2 legs are required for the mleg order class" in str(e.value)

        with pytest.raises(ValueError) as e:
            # Too many legs
            o_req(
                qty=1,
                time_in_force=TimeInForce.DAY,
                order_class=OrderClass.MLEG,
                legs=[
                    OptionLegRequest(symbol=symbol, ratio_qty=1, side=OrderSide.BUY)
                    for symbol in symbols
                ],
            )
        assert "At most 4 legs are allowed for the mleg order class." in str(e.value)

        with pytest.raises(ValueError) as e:
            # Missing legs
            o_req(qty=1, time_in_force=TimeInForce.DAY, order_class=OrderClass.MLEG)
        assert "legs is required for the mleg order class." in str(e.value)

        with pytest.raises(ValueError) as e:
            # Repeated symbols across legs
            o_req(
                qty=1,
                time_in_force=TimeInForce.DAY,
                order_class=OrderClass.MLEG,
                legs=[
                    OptionLegRequest(
                        symbol=symbols[0], ratio_qty=1, side=OrderSide.BUY
                    ),
                    OptionLegRequest(
                        symbol=symbols[0], ratio_qty=1, side=OrderSide.SELL
                    ),
                ],
            )

        assert "All legs must have unique symbols." in str(e.value)

        with pytest.raises(ValueError) as e:
            # Legs in non-MLEG order
            o_req(
                qty=1,
                time_in_force=TimeInForce.DAY,
                legs=[
                    OptionLegRequest(symbol=symbols[0], ratio_qty=1, side=OrderSide.BUY)
                ],
            )


def test_trade_update_events() -> None:
    base = {
        "timestamp": "2025-01-01T11:11:11.123456Z",
        "event": "accepted",
        "order": {
            "id": uuid.uuid4(),
            "client_order_id": "123",
            "created_at": "2025-01-01T11:11:11.123456Z",
            "updated_at": "2025-01-01T11:11:11.123456Z",
            "submitted_at": "2025-01-01T11:11:11.123456Z",
            "order_class": "simple",
            "time_in_force": "day",
            "status": "accepted",
            "extended_hours": False,
        },
    }

    for event in TradeEvent:
        msg = base.copy()
        msg["event"] = event
        TradeUpdate(**msg)


def _order_response(**overrides):
    data = {
        "id": "61e69015-8549-4bfd-b9c3-01e75843f47d",
        "client_order_id": "eb9e2aaa-f71a-4f51-b5b4-52a6c565dad4",
        "created_at": "2021-03-16T18:38:01.942282Z",
        "updated_at": "2021-03-16T18:38:01.942282Z",
        "submitted_at": "2021-03-16T18:38:01.937734Z",
        "order_class": "simple",
        "time_in_force": "day",
        "status": "accepted",
        "extended_hours": False,
    }
    data.update(overrides)
    return data


def test_bracket_order_and_leg_preserve_group_fields():
    group_id = "4b88f30e-6b0a-4c1e-9c3a-1d2e3f4a5b6c"
    leg = _order_response(
        id="aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee",
        client_order_id="leg-take-profit",
        group_id=group_id,
        group_role="take_profit",
    )
    order = Order(
        **_order_response(
            order_class="bracket",
            group_id=group_id,
            group_role="entry",
            legs=[leg],
        )
    )

    assert order.group_id == uuid.UUID(group_id)
    assert order.group_role == OrderGroupRole.ENTRY
    assert isinstance(order.legs[0], Order)
    assert order.legs[0].group_id == uuid.UUID(group_id)
    assert order.legs[0].group_role == OrderGroupRole.TAKE_PROFIT

    dumped = order.model_dump(mode="json")
    assert dumped["group_id"] == group_id
    assert dumped["group_role"] == "entry"
    assert dumped["legs"][0]["group_id"] == group_id
    assert dumped["legs"][0]["group_role"] == "take_profit"


def test_order_without_a_group_omits_group_fields():
    order = Order(**_order_response())

    assert order.group_id is None
    assert order.group_role is None


@pytest.mark.parametrize(
    ("field", "value", "expected"),
    [
        (
            "group_id",
            "4b88f30e-6b0a-4c1e-9c3a-1d2e3f4a5b6c",
            uuid.UUID("4b88f30e-6b0a-4c1e-9c3a-1d2e3f4a5b6c"),
        ),
        ("group_role", "stop_loss", OrderGroupRole.STOP_LOSS),
    ],
)
def test_order_preserves_either_group_field(field, value, expected):
    order = Order(**_order_response(**{field: value}))

    assert getattr(order, field) == expected
    assert order.model_dump(mode="json")[field] == value


def test_get_orders_request_forwards_nested_flag():
    assert GetOrdersRequest(nested=False).to_request_fields() == {"nested": False}
    assert GetOrdersRequest(nested=True).to_request_fields() == {"nested": True}
    assert GetOrdersRequest().to_request_fields() == {}


def test_get_order_by_id_request_requires_nested_flag():
    assert GetOrderByIdRequest(nested=False).to_request_fields() == {"nested": False}
    assert GetOrderByIdRequest(nested=True).to_request_fields() == {"nested": True}
    with pytest.raises(ValidationError):
        GetOrderByIdRequest()


def test_calendar_accepts_date_and_datetime_inputs():
    cal = Calendar(
        date=date(2024, 3, 1),
        open=datetime(2024, 3, 1, 9, 30),
        close=datetime(2024, 3, 1, 16, 0),
        session_open="0400",
        session_close="2000",
        settlement_date=date(2024, 3, 5),
    )

    assert cal.date == date(2024, 3, 1)
    assert cal.open == datetime(2024, 3, 1, 9, 30)
    assert cal.close == datetime(2024, 3, 1, 16, 0)
    assert cal.session_open == "0400"
    assert cal.session_close == "2000"
    assert cal.settlement_date == date(2024, 3, 5)


def test_calendar_accepts_date_object_with_hhmm_strings():
    cal = Calendar(
        date=date(2024, 3, 1),
        open="09:30",
        close="16:00",
    )

    assert cal.date == date(2024, 3, 1)
    assert cal.open == datetime(2024, 3, 1, 9, 30)
    assert cal.close == datetime(2024, 3, 1, 16, 0)


def test_calendar_accepts_iso_datetime_strings_and_round_trips():
    cal = Calendar(
        date="2024-03-01",
        open="09:30",
        close="16:00",
        session_open="0400",
        session_close="2000",
        settlement_date="2024-03-05",
    )

    assert Calendar(**cal.model_dump()) == cal
    assert Calendar.model_validate(cal.model_dump()) == cal
    assert Calendar(**cal.model_dump(mode="json")) == cal
    assert Calendar.model_validate(cal.model_dump(mode="json")) == cal
    assert Calendar.model_validate_json(cal.model_dump_json()) == cal

    iso_cal = Calendar(
        date="2024-03-01",
        open="2024-03-01T09:30:00Z",
        close="2024-03-01T16:00:00Z",
    )
    assert iso_cal.open == datetime(2024, 3, 1, 9, 30, tzinfo=timezone.utc)
    assert iso_cal.close == datetime(2024, 3, 1, 16, 0, tzinfo=timezone.utc)


def test_calendar_invalid_inputs_raise_validation_error():
    with pytest.raises(ValidationError):
        Calendar(date="not-a-date", open="09:30", close="16:00")

    with pytest.raises(ValidationError):
        Calendar(date="2024-03-01", open="not-a-time", close="16:00")

    with pytest.raises(ValidationError):
        Calendar(date=12345, open="09:30", close="16:00")
