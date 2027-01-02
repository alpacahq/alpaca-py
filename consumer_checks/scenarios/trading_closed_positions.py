"""Realized P/L per symbol (#454): not released yet, so ``since="0.46.0"``.

The activities are stubbed: a paper account does not have a split on demand.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict

from alpaca.trading.models import ClosedPosition
from alpaca.trading.requests import GetClosedPositionsRequest

from . import Context, scenario


def _fill(number: int, symbol: str, side: str, qty: str, price: str) -> Dict[str, Any]:
    return {
        "id": f"2024030{number}150000000::00000000-0000-4000-8000-00000000000{number}",
        "activity_type": "FILL",
        "transaction_time": f"2024-03-0{number}T15:00:00Z",
        "type": "fill",
        "price": price,
        "qty": qty,
        "side": side,
        "symbol": symbol,
        "leaves_qty": "0",
        "order_id": f"00000000-0000-4000-9000-00000000000{number}",
        "cum_qty": qty,
        "order_status": "filled",
    }


SPLIT = {
    "id": "20240303050000000::00000000-0000-4000-8000-000000000003",
    "activity_type": "SPLIT",
    "date": "2024-03-03",
    "net_amount": "0",
    "symbol": "AAPL",
    "qty": "30",
    "status": "executed",
}


@scenario(
    covers=["TradingClient.get_all_closed_positions"],
    since="0.46.0",
    stub_responses=[
        {
            "status": 200,
            "json": [
                _fill(1, "AAPL", "buy", "10", "400"),
                _fill(2, "AMC", "buy", "10", "20"),
                SPLIT,
                _fill(4, "AAPL", "sell", "40", "122.5"),
                _fill(5, "AMC", "sell", "10", "10"),
            ],
        }
    ],
)
def realized_pl_by_symbol(ctx: Context) -> Dict[str, Any]:
    closed = ctx.trading.get_all_closed_positions(
        GetClosedPositionsRequest(
            symbols=["AAPL", "AMC"],
            after=datetime(2024, 3, 2, tzinfo=timezone.utc),
            until=datetime(2024, 3, 9, tzinfo=timezone.utc),
        )
    )
    assert isinstance(closed, list)
    assert all(isinstance(position, ClosedPosition) for position in closed)
    return {"closed": closed}
