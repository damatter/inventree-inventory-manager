import sys
import unittest
from datetime import date, datetime
from decimal import Decimal
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

from inventory_manager.stock_removals import (
    STOCK_REMOVE,
    StockRemoval,
    build_stock_removal_context,
    removal_quantity,
    stock_removals_from_inventree,
    summarize_stock_removals,
)


class StockRemovalTests(unittest.TestCase):
    def test_quantity_uses_removed_delta_not_resulting_balance(self) -> None:
        self.assertEqual(
            removal_quantity({"removed": "3.5", "quantity": 96.5}),
            Decimal("3.5"),
        )
        self.assertEqual(removal_quantity({"removed": "bad"}), Decimal("0"))
        self.assertEqual(removal_quantity(None), Decimal("0"))

    def test_summary_and_context_cover_an_inclusive_window(self) -> None:
        removal = StockRemoval(
            event_id=4,
            removed_at=datetime(2026, 9, 24, 10, 30),
            part_id=7,
            ipn="P-007",
            part_name="Widget",
            quantity=Decimal("2"),
            user_name="Matt Dick",
        )

        summary = summarize_stock_removals([removal])
        context = build_stock_removal_context(
            date(2026, 9, 24), date(2026, 9, 24), [removal]
        )

        self.assertEqual(summary["event_count"], 1)
        self.assertEqual(summary["total_quantity"], Decimal("2"))
        self.assertEqual(context["stock_removal_summary"], summary)
        self.assertEqual(context["stock_removal_items"][0]["ipn"], "P-007")

    def test_query_filters_only_manual_removals_and_keeps_deleted_items(self) -> None:
        event = SimpleNamespace(
            pk=9,
            tracking_type=STOCK_REMOVE,
            date=datetime(2026, 9, 24, 13, 5),
            deltas={"removed": 4, "quantity": 0},
            part=SimpleNamespace(pk=7, IPN="P-007", full_name="Widget"),
            item=None,
            user=SimpleNamespace(
                get_full_name=lambda: "Matt Dick",
                get_username=lambda: "matt",
            ),
            notes="Shop use",
        )
        queryset = Mock()
        queryset.select_related.return_value = queryset
        queryset.order_by.return_value = queryset
        queryset.iterator.return_value = iter([event])
        manager = Mock()
        manager.filter.return_value = queryset

        stock_models = ModuleType("stock.models")
        stock_models.StockItemTracking = SimpleNamespace(objects=manager)
        stock_package = ModuleType("stock")
        stock_package.models = stock_models

        timezone_module = ModuleType("django.utils.timezone")
        timezone_module.make_aware = lambda value: value
        django_utils = ModuleType("django.utils")
        django_utils.timezone = timezone_module
        django_package = ModuleType("django")
        django_package.utils = django_utils

        with patch.dict(
            sys.modules,
            {
                "django": django_package,
                "django.utils": django_utils,
                "django.utils.timezone": timezone_module,
                "stock": stock_package,
                "stock.models": stock_models,
            },
        ):
            rows = stock_removals_from_inventree(
                date(2026, 9, 24), date(2026, 9, 24)
            )

        call = manager.filter.call_args.kwargs
        self.assertEqual(call["tracking_type__in"], (STOCK_REMOVE,))
        self.assertEqual(call["date__gte"], datetime(2026, 9, 24, 0, 0))
        self.assertEqual(call["date__lt"], datetime(2026, 9, 25, 0, 0))
        queryset.select_related.assert_called_once_with(
            "part", "item", "item__location", "user"
        )
        queryset.order_by.assert_called_once_with("date", "pk")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].quantity, Decimal("4"))
        self.assertEqual(rows[0].part_name, "Widget")
        self.assertIsNone(rows[0].item_id)
        self.assertEqual(rows[0].serial, "")
        self.assertEqual(rows[0].location, "")


if __name__ == "__main__":
    unittest.main()
