"""Supplier invoice parsing and stock-application regression tests."""

import unittest

from backend.supplier_bill_service import (
    BillRow,
    OcrCell,
    apply_bill_to_stock,
    normalize_name,
    parse_bill_cells,
    parse_number,
)


def cell(text, x0, y, width=120, height=30, score=1.0):
    """Create one positioned OCR box for the synthetic invoice fixtures."""
    return OcrCell(text, x0, x0 + width, y, y + height, score)


def table(rows, header=("S.No", "Item Description", "Qty", "Rate", "Amount")):
    """Build a predictable table layout that resembles OCR output from a bill."""
    xs = (60, 190, 800, 960, 1160)
    cells = [cell("Acme Traders", 60, 20), cell("Invoice No: ACM-77", 60, 80), cell("Date: 05/11/2026", 800, 80)]
    for text, x in zip(header, xs):
        cells.append(cell(text, x, 200))
    y = 260
    for row in rows:
        for text, x in zip(row, xs):
            if text:
                cells.append(cell(text, x, y, width=300 if x == 190 else 120))
        y += 60
    return cells, y


class FakeConnection:
    """Track stock inserts and transaction completion without a real database."""

    def __init__(self):
        self.inserted_stock = None
        self.did_commit = False

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.did_commit = True

    def rollback(self):
        self.did_commit = False


class FakeCursor:
    """Answer only the SQL statements exercised by the stock-application tests."""

    def __init__(self, connection):
        self.connection = connection
        self.result = None

    def execute(self, query, params=None):
        if query.startswith("INSERT INTO supplier_bills"):
            self.result = {"id": 1}
        elif query.startswith("SELECT id FROM godown_stock"):
            self.result = None
        elif query.startswith("INSERT INTO godown_stock"):
            self.connection.inserted_stock = params
            self.result = {
                "id": 2,
                "item": params[0],
                "quantity": params[1],
                "price": params[2],
                "gst_percentage": params[3],
            }
        else:
            self.result = None

    def fetchone(self):
        return self.result


class ParserTests(unittest.TestCase):
    """Cover metadata, row parsing, uncertainty warnings, and stock updates."""

    def test_extracts_metadata_and_rows(self):
        cells, y = table([("1", "A4 sheet", "500", "1.80", "900.00"), ("2", "Marker Pen", "24", "18.50", "444.00")])
        cells.append(cell("Total", 960, y))
        cells.append(cell("1344.00", 1160, y))
        parsed = parse_bill_cells(cells)
        self.assertEqual(parsed.supplier_name, "Acme Traders")
        self.assertEqual(parsed.invoice_number, "ACM-77")
        self.assertEqual(parsed.bill_date, "2026-11-05")
        self.assertEqual([(i["item_name"], i["quantity"], i["unit_cost"]) for i in parsed.items],
                         [("A4 sheet", 500, 1.8), ("Marker Pen", 24, 18.5)])
        self.assertFalse(any(i["warnings"] for i in parsed.items))

    def test_extracts_gst_percentage_when_present(self):
        xs = (60, 190, 700, 850, 1000, 1150)
        cells = [cell(text, x, 200) for text, x in zip(
            ("S.No", "Item Description", "Qty", "Rate", "GST %", "Amount"), xs
        )]
        cells.extend(cell(text, x, 260) for text, x in zip(
            ("1", "A4 sheet", "10", "5.00", "18%", "50.00"), xs
        ))

        item = parse_bill_cells(cells).items[0]
        self.assertEqual(item["gst_percentage"], 18.0)

    def test_gst_percentage_is_absent_when_not_on_bill(self):
        cells, _ = table([("1", "Pen", "10", "5", "50")])

        item = parse_bill_cells(cells).items[0]
        self.assertIsNone(item["gst_percentage"])

    def test_new_item_uses_cost_plus_two_and_bill_gst(self):
        connection = FakeConnection()
        apply_bill_to_stock(
            connection,
            supplier_name="Acme Traders",
            invoice_number="ACM-77",
            bill_date=None,
            uploaded_by="admin",
            rows=[BillRow("Marker Pen", 10, 5, gst_percentage=18)],
        )

        self.assertEqual(connection.inserted_stock, ("Marker Pen", 10, 7, 18, 5))
        self.assertTrue(connection.did_commit)

    def test_new_item_without_bill_gst_uses_zero_gst(self):
        connection = FakeConnection()
        apply_bill_to_stock(
            connection,
            supplier_name="Acme Traders",
            invoice_number="ACM-78",
            bill_date=None,
            uploaded_by="admin",
            rows=[BillRow("Marker Pen", 10, 5)],
        )

        self.assertEqual(connection.inserted_stock, ("Marker Pen", 10, 7, 0, 5))

    def test_total_row_is_not_an_item(self):
        cells, y = table([("1", "Pen", "10", "5", "50")])
        cells += [cell("Grand Total", 190, y), cell("50.00", 1160, y)]
        self.assertEqual(len(parse_bill_cells(cells).items), 1)

    def test_wrapped_item_name_is_joined(self):
        cells, y = table([("1", "Spiral Notebook", "30", "45", "1350")])
        cells.append(cell("200 pages", 190, y - 30))
        parsed = parse_bill_cells(cells)
        self.assertEqual(parsed.items[0]["item_name"], "Spiral Notebook 200 pages")

    def test_amount_mismatch_is_flagged(self):
        cells, _ = table([("1", "Pen", "10", "5", "500")])
        self.assertTrue(parse_bill_cells(cells).items[0]["warnings"])

    def test_quantity_with_unit_suffix(self):
        cells, _ = table([("1", "Pen", "10 Pcs", "5", "50")])
        self.assertEqual(parse_bill_cells(cells).items[0]["quantity"], 10)

    def test_missing_quantity_is_flagged_not_guessed(self):
        cells, _ = table([("1", "Pen", "", "5", "50")])
        item = parse_bill_cells(cells).items[0]
        self.assertIsNone(item["quantity"])
        self.assertTrue(item["warnings"])

    def test_fractional_quantity_is_left_for_human_review(self):
        cells, _ = table([("1", "Pen", "1.5", "10", "15")])
        item = parse_bill_cells(cells).items[0]
        self.assertIsNone(item["quantity"])
        self.assertIn("whole-number quantity", item["warnings"][0])

    def test_low_confidence_quantity_is_left_for_human_review(self):
        cells, _ = table([("1", "Pen", "10", "5", "50")])
        next(c for c in cells if c.text == "10").score = 0.5
        item = parse_bill_cells(cells).items[0]
        self.assertIsNone(item["quantity"])
        self.assertIn("confidence is low", item["warnings"][0])

    def test_amount_mismatch_leaves_quantity_for_human_review(self):
        cells, _ = table([("1", "Pen", "10", "5", "100")])
        item = parse_bill_cells(cells).items[0]
        self.assertIsNone(item["quantity"])
        self.assertTrue(any("line amount does not match" in warning for warning in item["warnings"]))

    def test_without_header_uses_amount_consistency(self):
        cells = [cell("Pen Blue", 190, 100), cell("1", 60, 100), cell("10", 800, 100),
                 cell("5.00", 960, 100), cell("50.00", 1160, 100)]
        parsed = parse_bill_cells(cells)
        self.assertEqual((parsed.items[0]["quantity"], parsed.items[0]["unit_cost"]), (10, 5.0))

    def test_without_header_does_not_guess_unverified_quantity(self):
        cells = [cell("Pen Blue", 190, 100), cell("10", 800, 100), cell("5", 960, 100)]
        item = parse_bill_cells(cells).items[0]
        self.assertIsNone(item["quantity"])
        self.assertIn("human review", item["warnings"][0])

    def test_without_header_ambiguous_quantity_is_left_for_human_review(self):
        cells = [
            cell("Pen Blue", 190, 100),
            cell("1", 800, 100),
            cell("2", 900, 100),
            cell("2", 1000, 100),
            cell("4", 1100, 100),
        ]
        item = parse_bill_cells(cells).items[0]
        self.assertIsNone(item["quantity"])
        self.assertTrue(any("More than one quantity interpretation" in warning for warning in item["warnings"]))

    def test_helpers(self):
        self.assertEqual(parse_number("₹ 1,250.50/-"), 1250.5)
        self.assertIsNone(parse_number("abc"))
        self.assertEqual(normalize_name(" A4-Sheet "), "a4 sheet")


if __name__ == "__main__":
    unittest.main()
