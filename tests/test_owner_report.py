"""Tests for protected owner-report aggregation and its missing-cost behavior."""

import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from fastapi import HTTPException

from backend import main


class FakeCursor:
    """Return queued query results so report calculations can be tested in isolation."""

    def __init__(self, results):
        self.results = iter(results)
        self.queries = []

    def execute(self, query, params):
        self.queries.append((query, params))
        self.result = next(self.results)

    def fetchall(self):
        return self.result

    def fetchone(self):
        return self.result


class FakeConnection:
    def __init__(self, results):
        self.report_cursor = FakeCursor(results)

    def cursor(self):
        return self.report_cursor


class OwnerReportTests(unittest.TestCase):
    """Ensure report summaries, date validation, and authorization stay correct."""

    def test_full_rankings_and_partial_profit(self):
        db = FakeConnection([
            [{"item_name": f"Item {i}", "quantity": 12 - i, "sales": Decimal("12.50")} for i in range(12)],
            [{"customer_id": "C1", "name": "Customer", "bills": 1, "sales": Decimal("12.50")}],
            [
                {"month": date(2026, 9, 1), "bills": 0, "sales": Decimal("0")},
                {"month": date(2026, 10, 1), "bills": 1, "sales": Decimal("12.50")},
            ],
            {"total_lines": 2, "covered_lines": 1, "covered_sales": Decimal("10.50"), "estimated_cost": Decimal("4.25")},
        ])
        with patch.object(main, "authorize_stock_operator") as authorize:
            result = main.get_owner_report(date(2026, 9, 1), date(2026, 10, 31), "admin", "secret", db)
        authorize.assert_called_once_with("admin", "secret")
        self.assertEqual(len(result["items"]), 12)
        self.assertEqual(result["customers"][0]["bills"], 1)
        self.assertEqual(result["months"][0], {"month": "2026-09-01", "bills": 0, "sales": 0.0})
        self.assertEqual(result["profit"]["estimated_gross_profit"], 6.25)
        self.assertEqual(result["profit"]["covered_lines"], 1)
        self.assertEqual(result["profit"]["total_lines"], 2)

    def test_missing_cost_is_not_zero_profit(self):
        db = FakeConnection([[], [], [], {
            "total_lines": 1, "covered_lines": 0,
            "covered_sales": Decimal("0"), "estimated_cost": Decimal("0"),
        }])
        with patch.object(main, "authorize_stock_operator"):
            result = main.get_owner_report(date(2026, 1, 1), date(2026, 1, 31), "admin", "secret", db)
        self.assertIsNone(result["profit"]["estimated_gross_profit"])

    def test_invalid_date_range_is_rejected(self):
        db = FakeConnection([])
        with patch.object(main, "authorize_stock_operator"):
            with self.assertRaises(HTTPException) as raised:
                main.get_owner_report(date(2026, 2, 1), date(2026, 1, 1), "admin", "secret", db)
        self.assertEqual(raised.exception.status_code, 400)
        self.assertEqual(db.report_cursor.queries, [])

    def test_unauthorized_report_is_rejected(self):
        db = FakeConnection([])
        with patch.object(main, "authorize_stock_operator", side_effect=HTTPException(status_code=401)):
            with self.assertRaises(HTTPException) as raised:
                main.get_owner_report(date(2026, 1, 1), date(2026, 1, 31), "admin", "wrong", db)
        self.assertEqual(raised.exception.status_code, 401)
        self.assertEqual(db.report_cursor.queries, [])


if __name__ == "__main__":
    unittest.main()
