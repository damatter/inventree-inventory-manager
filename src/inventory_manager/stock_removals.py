"""Manual stock-removal reporting from InvenTree's stock history."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

# Stable InvenTree StockHistoryCode.STOCK_REMOVE identifier.
STOCK_REMOVE = 12


def removal_quantity(deltas: object) -> Decimal:
    """Return the quantity removed by one manual stock-removal event."""

    values = deltas if isinstance(deltas, dict) else {}
    try:
        quantity = Decimal(str(values.get("removed", "0")))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0")
    return max(quantity, Decimal("0"))


@dataclass(frozen=True)
class StockRemoval:
    """One auditable manual removal from inventory."""

    event_id: int
    removed_at: datetime
    part_id: int | None
    ipn: str
    part_name: str
    quantity: Decimal
    user_name: str = ""
    notes: str = ""
    item_id: int | None = None
    serial: str = ""
    batch: str = ""
    location: str = ""

    def as_context(self) -> dict[str, object]:
        return asdict(self)


def summarize_stock_removals(removals: Iterable[StockRemoval]) -> dict[str, object]:
    """Return transaction and quantity totals for a removal report."""

    rows = list(removals)
    return {
        "event_count": len(rows),
        "total_quantity": sum((row.quantity for row in rows), Decimal("0")),
    }


def stock_removals_from_inventree(start: date, end: date) -> list[StockRemoval]:
    """Load manual stock removals for an inclusive local-date window."""

    from .reports import compact_stock_location
    from .stock_history import stock_events

    rows = []
    for event in stock_events((STOCK_REMOVE,), start, end):
        quantity = removal_quantity(event.deltas)
        if quantity <= 0:
            continue

        part = event.part
        item = event.item
        rows.append(
            StockRemoval(
                event_id=event.pk,
                removed_at=event.date,
                part_id=getattr(part, "pk", None),
                ipn=str(getattr(part, "IPN", "") or ""),
                part_name=str(getattr(part, "full_name", "") or part or "Deleted part"),
                quantity=quantity,
                user_name=event.user_name,
                notes=event.notes,
                item_id=getattr(item, "pk", None),
                serial=str(getattr(item, "serial", "") or ""),
                batch=str(getattr(item, "batch", "") or ""),
                location=compact_stock_location(getattr(item, "location", None)),
            )
        )

    return rows


def build_stock_removal_context(
    start: date,
    end: date,
    removals: Iterable[StockRemoval] | None = None,
) -> dict[str, object]:
    """Build the context used by the manual-removal PDF and CSV exports."""

    rows = list(
        stock_removals_from_inventree(start, end) if removals is None else removals
    )
    return {
        "stock_removal_period_start": start,
        "stock_removal_period_end": end,
        "stock_removal_items": [row.as_context() for row in rows],
        "stock_removal_summary": summarize_stock_removals(rows),
    }
