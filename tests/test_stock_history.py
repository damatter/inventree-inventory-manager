import unittest

from inventory_manager.stock_history import audit_deltas


class AuditDeltaTests(unittest.TestCase):
    def test_new_item_quantity_comes_from_the_field_change(self) -> None:
        deltas = audit_deltas({"quantity": [None, "5"]}, {"deltas": {"status": 10}})
        self.assertEqual(deltas, {"quantity": "5", "status": 10})

    def test_explicit_delta_wins_over_the_field_change(self) -> None:
        deltas = audit_deltas(
            {"quantity": ["2", "5"]}, {"deltas": {"added": 3.0, "quantity": 5.0}}
        )
        self.assertEqual(deltas, {"added": 3.0, "quantity": 5.0})

    def test_unusable_records_give_no_quantity(self) -> None:
        self.assertEqual(audit_deltas(None, None), {})
        self.assertEqual(audit_deltas({"tags": {"type": "m2m"}}, {"deltas": 4}), {})


if __name__ == "__main__":
    unittest.main()
