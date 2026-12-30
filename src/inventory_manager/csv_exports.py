"""CSV exports for Inventory Manager reports."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any


def _text(value: object) -> str:
    if value is None:
        return ""
    if hasattr(value, "isoformat"):
        return str(value.isoformat())
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        # Excel would run a typed note such as "=1+1" as a formula.
        return f"'{value}"
    if isinstance(value, Decimal):
        # 3.00000 is written as 3, whichever way the database hands it over.
        text = f"{value:f}"
        return text.rstrip("0").rstrip(".") if "." in text else text
    return str(value)


def _money(value: object) -> str:
    """Write an amount with cents, and with more decimals only if it has them."""

    text = _text(value)
    if not isinstance(value, Decimal):
        return text
    whole, _, fraction = text.partition(".")
    return f"{whole}.{fraction:0<2}"


def _csv_bytes(headers: list[str], rows: Iterable[Iterable[object]]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(headers)
    writer.writerows([_text(value) for value in row] for row in rows)
    return buffer.getvalue().encode("utf-8-sig")


def replenishment_csv(context: Mapping[str, Any]) -> bytes:
    """Serialize the actionable replenishment rows."""

    items = context.get("replenishment_items", [])
    return _csv_bytes(
        [
            "Part ID",
            "Part",
            "Description",
            "Locations",
            "Available",
            "Configured Minimum",
            "Effective Minimum",
            "Minimum Assumed",
            "Target",
            "Suggested Order",
            "Status",
        ],
        (
            (
                row.get("part_id"),
                row.get("part_name"),
                row.get("description"),
                row.get("location_display"),
                row.get("available"),
                row.get("configured_minimum"),
                row.get("minimum"),
                "Yes" if row.get("minimum_assumed") else "No",
                row.get("target"),
                row.get("suggested_order"),
                row.get("status"),
            )
            for row in items
        ),
    )


def stock_entry_csv(context: Mapping[str, Any]) -> bytes:
    """Serialize every stock-entry event in an explicit date window."""

    items = context.get("stock_entry_items", [])
    return _csv_bytes(
        [
            "Event ID",
            "Entered At",
            "Part ID",
            "Part",
            "Quantity",
            "Unit Material Cost",
            "Material Value",
            "Lowest Sale Price",
            "Highest Sale Price",
            "Currency",
            "Location",
            "Notes",
        ],
        (
            (
                row.get("event_id"),
                row.get("entered_at"),
                row.get("part_id"),
                row.get("part_name"),
                row.get("quantity"),
                _money(row.get("unit_value")),
                _money(row.get("total_value")),
                _money(row.get("lowest_sale_price")),
                _money(row.get("highest_sale_price")),
                row.get("currency"),
                row.get("location"),
                row.get("notes"),
            )
            for row in items
        ),
    )


def stock_removal_csv(context: Mapping[str, Any]) -> bytes:
    """Serialize manual stock removals in an explicit date window."""

    items = context.get("stock_removal_items", [])
    return _csv_bytes(
        [
            "Event ID",
            "Removed At",
            "Part ID",
            "IPN",
            "Part",
            "Quantity Removed",
            "Removed By",
            "Notes",
            "Stock Item ID",
            "Serial",
            "Batch",
            "Current Location",
        ],
        (
            (
                row.get("event_id"),
                row.get("removed_at"),
                row.get("part_id"),
                row.get("ipn"),
                row.get("part_name"),
                row.get("quantity"),
                row.get("user_name"),
                row.get("notes"),
                row.get("item_id"),
                row.get("serial"),
                row.get("batch"),
                row.get("location"),
            )
            for row in items
        ),
    )
