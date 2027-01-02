import re
from collections import defaultdict, deque
from datetime import datetime, timezone
from decimal import Decimal
from typing import Deque, Dict, Iterable, List, Optional, Set, Tuple

from pydantic import TypeAdapter

from alpaca.trading.enums import ActivityType
from alpaca.trading.models import ClosedPosition

# Activities that can move shares in or out of an account without an order.
CLOSED_POSITION_ACTIVITY_TYPES = [
    ActivityType.FILL,
    ActivityType.SPLIT,
    ActivityType.ACATS,
    ActivityType.FOPT,
    ActivityType.JNLS,
    ActivityType.MA,
    ActivityType.NC,
    ActivityType.OPTRD,
    ActivityType.REO,
    ActivityType.REORG,
    ActivityType.SPIN,
]

_OPTION_SYMBOL = re.compile(r"^[A-Z0-9.]{1,6}\d{6}[CP]\d{8}$")
_DATETIME = TypeAdapter(datetime)

# Split ratios such as 3:2 leave rounding dust far below any tradable size.
_DUST = Decimal("1e-12")


class _Lot:
    """Shares that were opened together. Short lots have a negative qty."""

    __slots__ = ("qty", "price")

    def __init__(self, qty: Decimal, price: Optional[Decimal]) -> None:
        self.qty = qty
        # None when the API does not say what the shares cost
        self.price = price


class _SymbolLedger:
    """Open lots and realized P/L of one symbol."""

    def __init__(self) -> None:
        self.lots: Deque[_Lot] = deque()
        self.pending_key: Optional[tuple] = None
        self.pending_qty = Decimal(0)
        self.realized_pl = Decimal(0)
        self.is_closed = False
        self.is_complete = True

    def add_share_change(self, activity: dict, qty: Decimal) -> None:
        activity_type = activity["activity_type"]
        if activity_type not in (ActivityType.SPLIT, ActivityType.NC):
            self.apply_pending()
            self._move_shares(qty)
            return

        # Splits and name changes come as two rows, one that removes the old
        # shares and one that adds the new ones. Only the sum of both matters.
        key = (activity_type, activity.get("group_id"), activity.get("date"))
        if key != self.pending_key:
            self.apply_pending()
            self.pending_key = key
        self.pending_qty += qty

    def add_fill(self, side: str, qty: Decimal, price: Decimal, counts: bool) -> None:
        self.apply_pending()

        if side.startswith("sell_short"):
            self.lots.append(_Lot(-qty, price))
            return

        is_buy = side.startswith("buy")
        # A buy closes short lots, a sell closes long lots.
        is_closing = not is_buy or self._is_short()
        unmatched, profit = self._take(qty, price, closes_short=is_buy)

        if is_closing and counts:
            self.is_closed = True
            self.realized_pl += profit

        if unmatched > _DUST:
            if is_buy:
                self.lots.append(_Lot(unmatched, price))
            else:
                # These shares were not bought in this account.
                self.is_complete = False

    def apply_pending(self) -> None:
        """Applies the split or name change that was being added up, if any."""
        key, qty = self.pending_key, self.pending_qty
        self.pending_key, self.pending_qty = None, Decimal(0)
        if key is None or abs(qty) <= _DUST:
            return

        if key[0] == ActivityType.SPLIT:
            held = sum((lot.qty for lot in self.lots), Decimal(0))
            ratio = (held + qty) / held if held else Decimal(0)
            if ratio > _DUST:
                for lot in self.lots:
                    lot.qty *= ratio
                    if lot.price is not None:
                        lot.price /= ratio
                return

        # The shares became another symbol, or came from one.
        self._move_shares(qty)

    def _is_short(self) -> bool:
        return bool(self.lots) and self.lots[0].qty < 0

    def _move_shares(self, qty: Decimal) -> None:
        """Adds or removes shares that were not traded, so without a P/L."""
        if abs(qty) <= _DUST:
            return

        self.is_complete = False
        is_incoming = qty > 0
        left, _ = self._take(abs(qty), None, closes_short=is_incoming)
        if left > _DUST and (is_incoming or self._is_short()):
            # Keep them in line, so that later sales still close the oldest
            # shares first and splits see the right share count.
            self.lots.append(_Lot(left if is_incoming else -left, None))

    def _take(
        self, qty: Decimal, price: Optional[Decimal], closes_short: bool
    ) -> Tuple[Decimal, Decimal]:
        """Removes the oldest lots. Returns the qty left over and the profit."""
        profit = Decimal(0)
        while qty > _DUST and self.lots and self._is_short() == closes_short:
            lot = self.lots[0]
            taken = min(qty, abs(lot.qty))
            signed = -taken if closes_short else taken
            if price is not None and lot.price is not None:
                profit += signed * (price - lot.price)
            lot.qty -= signed
            qty -= taken
            if abs(lot.qty) <= _DUST:
                self.lots.popleft()
        return qty, profit


def calculate_closed_positions(
    activities: Iterable[dict],
    symbols: Optional[List[str]] = None,
    after: Optional[datetime] = None,
) -> List[ClosedPosition]:
    """
    Works out the realized P/L of each symbol, matching the oldest shares first.

    Args:
        activities (Iterable[dict]): Raw account activities, oldest first.
        symbols (Optional[List[str]]): Only return these symbols.
        after (Optional[datetime]): Only count P/L realized after this time. Earlier
          activities are still needed to know what the shares cost.

    Returns:
        List[ClosedPosition]: One entry per symbol, sorted by symbol.
    """
    wanted: Optional[Set[str]] = set(symbols) if symbols else None
    if after is not None and after.utcoffset() is None:
        after = after.replace(tzinfo=timezone.utc)

    ledgers: Dict[str, _SymbolLedger] = defaultdict(_SymbolLedger)

    for activity in activities:
        symbol = activity.get("symbol")
        qty = activity.get("qty")
        if not symbol or not qty or _OPTION_SYMBOL.match(symbol):
            continue
        if wanted is not None and symbol not in wanted:
            continue

        ledger = ledgers[symbol]
        if ActivityType.is_str_trade_activity(activity["activity_type"]):
            counts = (
                after is None
                or _DATETIME.validate_python(activity["transaction_time"]) > after
            )
            ledger.add_fill(
                activity["side"],
                Decimal(str(qty)),
                Decimal(str(activity["price"])),
                counts,
            )
        else:
            ledger.add_share_change(activity, Decimal(str(qty)))

    for ledger in ledgers.values():
        ledger.apply_pending()

    return [
        ClosedPosition(
            symbol=symbol,
            realized_pl=float(ledger.realized_pl),
            is_complete=ledger.is_complete,
        )
        for symbol, ledger in sorted(ledgers.items())
        if ledger.is_closed
    ]
