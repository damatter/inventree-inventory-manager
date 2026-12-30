"""Read InvenTree's stock history on every supported InvenTree version.

InvenTree kept stock history in ``stock.StockItemTracking`` until version 1.7.0,
which moved every existing row into the general audit log. The event codes are the
same in both places, so the reports only need one common event shape.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any


@dataclass(frozen=True)
class StockEvent:
    """One stock history event, independent of where InvenTree stores it."""

    pk: int
    date: datetime
    tracking_type: int
    deltas: Mapping[str, Any] = field(default_factory=dict)
    part: Any = None
    item: Any = None
    user_name: str = ""
    notes: str = ""


def day_bounds(start: date, end: date) -> tuple[datetime, datetime]:
    """Return the aware start and exclusive end of an inclusive date window."""

    from django.utils import timezone

    return (
        timezone.make_aware(datetime.combine(start, time.min)),
        timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min)),
    )


def display_name(user: Any) -> str:
    """Return a person's full name, or the username when none is recorded."""

    if user is None:
        return ""
    return user.get_full_name().strip() or user.get_username()


def audit_deltas(changes: object, additional_data: object) -> dict[str, Any]:
    """Rebuild the old ``deltas`` of an event from its audit log entry.

    The audit log leaves a delta out when the same field is already recorded as a
    change, as an ``[old, new]`` pair. Explicit deltas win over field changes.
    """

    values = {
        key: change[1]
        for key, change in (changes.items() if isinstance(changes, Mapping) else ())
        if isinstance(change, (list, tuple)) and len(change) == 2
    }
    extra = additional_data if isinstance(additional_data, Mapping) else {}
    deltas = extra.get("deltas")
    if isinstance(deltas, Mapping):
        values.update(deltas)
    return values


def _primary_key(value: object) -> int | None:
    """Return a stored text or numeric key as an integer."""

    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def _tracking_events(model, codes, start_at, end_at) -> list[StockEvent]:
    """Load events from the stock tracking table (InvenTree before 1.7.0)."""

    queryset = (
        model.objects.filter(
            tracking_type__in=codes, date__gte=start_at, date__lt=end_at
        )
        .select_related("part", "item", "item__location", "user")
        .order_by("date", "pk")
    )
    return [
        StockEvent(
            pk=row.pk,
            date=row.date,
            tracking_type=row.tracking_type,
            deltas=row.deltas if isinstance(row.deltas, Mapping) else {},
            part=row.part,
            item=row.item,
            user_name=display_name(row.user),
            notes=str(row.notes or ""),
        )
        for row in queryset.iterator()
    ]


def _audit_events(codes, start_at, end_at) -> list[StockEvent]:
    """Load events from the audit log (InvenTree 1.7.0 and newer)."""

    from audit.models import AuditLogEntry
    from django.contrib.contenttypes.models import ContentType
    from part.models import Part
    from stock.models import StockItem

    rows = list(
        AuditLogEntry.objects.filter(
            content_type=ContentType.objects.get_for_model(StockItem),
            event_type__in=codes,
            timestamp__gte=start_at,
            timestamp__lt=end_at,
        )
        .select_related("actor")
        .order_by("timestamp", "pk")
    )

    # The log stores plain keys, because the item or part may be gone by now.
    items = (
        StockItem.objects.select_related("location")
        .in_bulk({key for row in rows if (key := _primary_key(row.object_pk))})
    )
    parts = Part.objects.in_bulk(
        {key for row in rows if (key := _primary_key(row.parent_object_pk))}
        | {item.part_id for item in items.values()}
    )

    events = []
    for row in rows:
        item = items.get(_primary_key(row.object_pk))
        part = parts.get(_primary_key(row.parent_object_pk))
        if part is None and item is not None:
            part = parts.get(item.part_id)

        extra = row.additional_data if isinstance(row.additional_data, Mapping) else {}
        events.append(
            StockEvent(
                # Migrated rows remember their old number, so a report printed
                # before the InvenTree update still matches one printed after it.
                pk=_primary_key(extra.get("tracking_id")) or row.pk,
                date=row.timestamp,
                tracking_type=row.event_type,
                deltas=audit_deltas(row.changes, extra),
                part=part,
                item=item,
                user_name=display_name(row.actor) or str(row.actor_username or ""),
                notes=str(row.notes or ""),
            )
        )
    return events


def stock_events(codes: Collection[int], start: date, end: date) -> list[StockEvent]:
    """Return stock events of the given types for an inclusive date window."""

    start_at, end_at = day_bounds(start, end)

    try:
        from stock.models import StockItemTracking
    except ImportError:
        return _audit_events(codes, start_at, end_at)

    return _tracking_events(StockItemTracking, codes, start_at, end_at)
