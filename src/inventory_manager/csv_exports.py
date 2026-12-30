"""CSV exports for Inventory Manager reports."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Mapping
from typing import Any


def _text(value: object) -> str:
    if value is None:
        return ""
    if hasattr(value, "isoformat"):
        return str(value.isoformat())
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        # Excel would run a typed note such as "=1+1" as a formula.
        return f"'{value}"
    return str(value)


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
                row.get("unit_value"),
                row.get("total_value"),
                row.get("lowest_sale_price"),
                row.get("highest_sale_price"),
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
