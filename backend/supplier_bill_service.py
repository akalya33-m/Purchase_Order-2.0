"""Supplier (purchase) bill automation.

Reads a digital supplier bill image, extracts item / quantity / unit cost rows,
matches them against godown_stock and - after the user reviews them - adds the
quantities to the godown. New items use the extracted unit cost as cost price,
with selling price 2 rupees above cost and GST copied from the bill when present.
Existing items keep their selling price and GST.
"""
import os
import re
import threading
from dataclasses import dataclass, field
from datetime import date, datetime
from difflib import SequenceMatcher
from typing import Dict, List, Optional

from fastapi import HTTPException

MAX_QUANTITY = 1_000_000
SIMILAR_MATCH_THRESHOLD = 0.88
MIN_QUANTITY_OCR_CONFIDENCE = 0.85

# These vocabularies and patterns distinguish table columns, invoice metadata,
# and summary rows from the item rows that may change inventory.
_HEADER_NAME = ("item", "description", "particulars", "product", "goods", "name")
_HEADER_QTY = ("qty", "quantity", "nos", "pcs")
_HEADER_PRICE = ("rate", "price", "cost", "mrp")
_HEADER_AMOUNT = ("amount", "total", "value")
_HEADER_OTHER = ("code", "hsn", "sac", "gst", "tax", "disc", "unit", "uom", "s.no", "sno", "sl", "#")

_SUMMARY_ROW = re.compile(
    r"^(sub\s*-?\s*total|total|grand\s*total|net\s*(amount|payable)|amount\s*in\s*words|"
    r"cgst|sgst|igst|gst|tax|round\s*off|discount|bank|terms|declaration|thank|"
    r"authori[sz]ed|e\.?\s*&\s*o\.?e)",
    re.I,
)
_INVOICE_NO = re.compile(
    r"(?:invoice|inv|bill)\s*(?:no\.?|number|num\.?|#)\s*[:.\-]?\s*([A-Za-z0-9][A-Za-z0-9\-/]+)",
    re.I,
)
_DATE_PATTERNS = (
    (re.compile(r"\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b"), "ymd"),
    (re.compile(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\b"), "dmy"),
)
_SUPPLIER_SKIP = re.compile(
    r"invoice|bill|tax|gstin|phone|ph\b|tel|mobile|email|address|date|customer|buyer|ship",
    re.I,
)
_CURRENCY = re.compile(r"[₹$]|\brs\.?|\binr\b", re.I)
_QTY_LOOSE = re.compile(r"^(\d[\d,]*(?:\.\d+)?)\s*(?:[A-Za-z]{1,8}\.?)?$")


@dataclass
class OcrCell:
    """One OCR text box with its position, used to reconstruct table rows."""

    text: str
    x0: float
    x1: float
    y0: float
    y1: float
    score: float = 1.0

    @property
    def xc(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def yc(self) -> float:
        return (self.y0 + self.y1) / 2

    @property
    def height(self) -> float:
        return max(self.y1 - self.y0, 1.0)


@dataclass
class ParsedBill:
    """Parsed invoice header, candidate rows, and warnings for the review UI."""

    supplier_name: str = ""
    invoice_number: str = ""
    bill_date: Optional[str] = None
    items: List[dict] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    header_found: bool = False


def normalize_name(value: str) -> str:
    return " ".join(re.sub(r"[^0-9a-z]+", " ", str(value or "").lower()).split())


def parse_number(text: str) -> Optional[float]:
    cleaned = _CURRENCY.sub("", str(text or "")).replace(",", "").strip()
    cleaned = re.sub(r"[/\-]+$", "", cleaned).strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", cleaned):
        return float(cleaned)
    return None


def _parse_quantity(text: str) -> Optional[float]:
    match = _QTY_LOOSE.match(str(text or "").strip())
    if not match:
        return None
    return float(match.group(1).replace(",", ""))


def group_rows(cells: List[OcrCell]) -> List[List[OcrCell]]:
    """Group positioned OCR boxes into horizontal lines and sort each line left to right."""
    rows: List[List[OcrCell]] = []
    for cell in sorted(cells, key=lambda c: c.yc):
        if rows:
            row = rows[-1]
            row_yc = sum(c.yc for c in row) / len(row)
            row_height = sum(c.height for c in row) / len(row)
            if abs(cell.yc - row_yc) <= 0.6 * min(row_height, cell.height):
                row.append(cell)
                continue
        rows.append([cell])
    for row in rows:
        row.sort(key=lambda c: c.x0)
    return rows


def _row_text(row: List[OcrCell]) -> str:
    return " ".join(cell.text for cell in row)


def _classify_header(text: str) -> Optional[str]:
    """Map a column heading to the semantic field used by the row parser."""
    lowered = str(text or "").strip().lower()
    if not lowered:
        return None
    if any(word in lowered for word in ("code", "hsn", "sac")):
        return "other"
    if any(word in lowered for word in ("gst", "cgst", "sgst", "igst", "tax")) and not any(
        word in lowered for word in ("amount", "value")
    ):
        return "gst"
    if any(word in lowered for word in _HEADER_AMOUNT):
        return "amount"
    if any(word in lowered for word in _HEADER_PRICE):
        return "price"
    if any(word in lowered for word in _HEADER_QTY):
        return "qty"
    if any(word in lowered for word in _HEADER_NAME):
        return "name"
    if any(word in lowered for word in _HEADER_OTHER):
        return "other"
    return None


def _find_header(rows: List[List[OcrCell]]):
    """Find a row that identifies both the item-name and quantity columns."""
    for index, row in enumerate(rows):
        kinds = [(cell, _classify_header(cell.text)) for cell in row]
        found = {kind for _, kind in kinds if kind}
        if "name" in found and "qty" in found:
            return index, kinds
    return None, []


def _column_for(cell: OcrCell, header_cells: List[OcrCell]) -> int:
    """Assign a text cell to the nearest column using header boundaries."""
    for index in range(len(header_cells) - 1):
        boundary = (header_cells[index].x1 + header_cells[index + 1].x0) / 2
        if cell.xc <= boundary:
            return index
    return len(header_cells) - 1


def _extract_metadata(rows: List[List[OcrCell]], parsed: ParsedBill) -> None:
    """Read invoice number, date, and supplier name from non-table text rows."""
    for row in rows:
        text = _row_text(row)
        if not parsed.invoice_number:
            match = _INVOICE_NO.search(text)
            if match:
                parsed.invoice_number = match.group(1).strip("-/")
        if not parsed.bill_date:
            for pattern, order in _DATE_PATTERNS:
                match = pattern.search(text)
                if not match:
                    continue
                a, b, c = (int(g) for g in match.groups())
                year, month, day = (a, b, c) if order == "ymd" else (c, b, a)
                try:
                    parsed.bill_date = date(year, month, day).isoformat()
                except ValueError:
                    continue
                break
    for row in rows:
        text = _row_text(row).strip()
        if len(re.findall(r"[A-Za-z]", text)) >= 3 and not _SUPPLIER_SKIP.search(text):
            parsed.supplier_name = text
            break


def _check_amount(item: dict) -> bool:
    qty, cost, amount = item.get("quantity"), item.get("unit_cost"), item.get("line_amount")
    if qty and cost and amount:
        if abs(qty * cost - amount) > max(0.5, 0.01 * amount):
            item["warnings"].append("Quantity × rate does not match the line amount - please verify.")
            return False
    return True


def _parse_gst_percentage(cells: List[OcrCell]) -> Optional[float]:
    rates = []
    for cell in cells:
        value = parse_number(str(cell.text).replace("%", "").strip())
        if value is not None and 0 <= value <= 100:
            rates.append(value)
    return round(sum(rates), 2) if rates else None


def _parse_with_header(rows, header_index, header_kinds, parsed: ParsedBill) -> None:
    """Parse rows using detected column positions and retain uncertain values as warnings."""
    header_cells = [cell for cell, _ in header_kinds]
    kinds = [kind or "other" for _, kind in header_kinds]
    previous = None
    for row in rows[header_index + 1:]:
        columns: Dict[str, List[OcrCell]] = {
            "name": [], "qty": [], "price": [], "amount": [], "gst": []
        }
        for cell in row:
            kind = kinds[_column_for(cell, header_cells)]
            if kind in columns:
                columns[kind].append(cell)

        name_tokens = [c.text.strip() for c in columns["name"] if c.text.strip()]
        words = [t for t in name_tokens if re.search(r"[A-Za-z]", t)]
        name = " ".join(words or name_tokens).strip()
        if _SUMMARY_ROW.match(name) or _SUMMARY_ROW.match(_row_text(row).strip()):
            break

        qty_text = " ".join(c.text for c in columns["qty"])
        price_text = " ".join(c.text for c in columns["price"])
        amount_text = " ".join(c.text for c in columns["amount"])
        qty = _parse_quantity(qty_text)
        cost = parse_number(price_text)
        amount = parse_number(amount_text)
        gst_percentage = _parse_gst_percentage(columns["gst"])
        has_numbers = any(v is not None for v in (qty, cost, amount))

        if name and not has_numbers and previous is not None and not qty_text.strip():
            gap = row[0].yc - previous["_y"]
            if gap <= 1.8 * previous["_h"]:
                previous["item_name"] = f"{previous['item_name']} {name}".strip()
                previous["_y"] = row[0].yc
                continue
        if not name or not re.search(r"[A-Za-z]", name) or not has_numbers:
            continue

        item = {
            "item_name": name,
            "quantity": None,
            "unit_cost": cost if cost is not None else 0.0,
            "gst_percentage": gst_percentage,
            "line_amount": amount,
            "warnings": [],
            "_y": row[0].yc,
            "_h": row[0].height,
        }
        if qty is None:
            item["warnings"].append("Quantity not detected - enter it for human review.")
        elif qty != int(qty):
            item["warnings"].append("Fractional quantity detected - enter the correct whole-number quantity.")
        elif not 0 < qty <= MAX_QUANTITY:
            item["warnings"].append("Quantity is outside the allowed range - enter the correct quantity.")
        elif columns["qty"] and min(cell.score for cell in columns["qty"]) < MIN_QUANTITY_OCR_CONFIDENCE:
            item["warnings"].append("Quantity OCR confidence is low - enter or verify it.")
        else:
            item["quantity"] = int(qty)
        if cost is None:
            item["warnings"].append("Cost price not detected.")
        if not _check_amount(item):
            item["quantity"] = None
            item["warnings"].append("Quantity left blank for human review because the line amount does not match.")
        parsed.items.append(item)
        previous = item


def _parse_without_header(rows, parsed: ParsedBill) -> None:
    """Conservatively infer columns from amount arithmetic when headings are absent."""
    parsed.warnings.append("No table header found; columns were guessed. Review every row carefully.")
    for row in rows:
        text = _row_text(row)
        if _SUMMARY_ROW.match(text.strip()):
            continue
        numeric_cells = [(parse_number(c.text), c) for c in row]
        numeric_cells = [(number, cell) for number, cell in numeric_cells if number is not None]
        numbers = [number for number, _ in numeric_cells]
        words = [c.text.strip() for c in row if re.search(r"[A-Za-z]", c.text) and parse_number(c.text) is None]
        name = " ".join(words).strip()
        if not name or len(numbers) < 2:
            continue
        candidates = []
        for i in range(len(numeric_cells)):
            for j in range(i + 1, len(numeric_cells)):
                for k in range(j + 1, len(numeric_cells)):
                    qty, cost, amount = (numeric_cells[index][0] for index in (i, j, k))
                    if (
                        qty == int(qty)
                        and 0 < qty <= MAX_QUANTITY
                        and abs(qty * cost - amount) <= max(0.5, 0.01 * amount)
                    ):
                        candidates.append((qty, cost, amount, numeric_cells[i][1]))

        chosen = candidates[0] if len(candidates) == 1 else None
        if chosen:
            qty, cost, amount, quantity_cell = chosen
            if quantity_cell.score < MIN_QUANTITY_OCR_CONFIDENCE:
                qty = None
                warnings = ["Quantity OCR confidence is low - enter or verify it."]
            else:
                warnings = []
        else:
            qty, cost, amount = None, numbers[-1], None
            warnings = ["Quantity could not be verified from the row - enter it for human review."]
            if len(candidates) > 1:
                warnings.append("More than one quantity interpretation was possible.")
        parsed.items.append({
            "item_name": name,
            "quantity": int(qty) if qty is not None else None,
            "unit_cost": float(cost),
            "line_amount": amount,
            "warnings": warnings,
        })


def parse_bill_cells(cells: List[OcrCell]) -> ParsedBill:
    """Coordinate row grouping, metadata extraction, and either table parsing strategy."""
    parsed = ParsedBill()
    rows = group_rows([c for c in cells if str(c.text).strip()])
    if not rows:
        parsed.warnings.append("No text was detected in the image.")
        return parsed
    header_index, header_kinds = _find_header(rows)
    _extract_metadata(rows[:header_index] if header_index is not None else rows, parsed)
    if header_index is not None:
        parsed.header_found = True
        _parse_with_header(rows, header_index, header_kinds, parsed)
    else:
        _parse_without_header(rows, parsed)
    for item in parsed.items:
        item.pop("_y", None)
        item.pop("_h", None)
    if not parsed.items:
        parsed.warnings.append("No item rows were detected. Check the image quality or add rows manually.")
    return parsed


# ---------------------------------------------------------------- OCR
# Lazy, locked initialization avoids loading large OCR models until a scan is requested.

_ocr_lock = threading.Lock()
_ocr_instance = None


def _get_ocr():
    """Return one thread-safe PaddleOCR instance shared by supplier-bill scans."""
    global _ocr_instance
    with _ocr_lock:
        if _ocr_instance is None:
            from paddleocr import PaddleOCR
            _ocr_instance = PaddleOCR(lang="en", use_angle_cls=True, show_log=False)
        return _ocr_instance


def extract_cells_from_image(image_path: str) -> List[OcrCell]:
    """Run OCR on an image and preserve text-box geometry for table reconstruction."""
    import cv2

    image = cv2.imread(image_path)
    if image is None:
        raise ValueError("The uploaded file could not be read as an image.")
    if image.shape[1] < 1600:
        scale = min(3.0, 1600.0 / image.shape[1])
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)

    results = _get_ocr().ocr(image, cls=True)
    cells: List[OcrCell] = []
    for line in (results[0] if results and results[0] else []):
        box, (text, score) = line
        xs, ys = [p[0] for p in box], [p[1] for p in box]
        cells.append(OcrCell(str(text), min(xs), max(xs), min(ys), max(ys), float(score)))
    return cells


def scan_supplier_bill(image_path: str) -> ParsedBill:
    return parse_bill_cells(extract_cells_from_image(image_path))


# ---------------------------------------------------------------- database
# Database helpers first match reviewed rows, then commit bill records and stock updates.

def bill_already_recorded(conn, supplier_name: str, invoice_number: str) -> bool:
    if not supplier_name.strip() or not invoice_number.strip():
        return False
    cursor = conn.cursor()
    cursor.execute(
        """SELECT 1 FROM supplier_bills
           WHERE LOWER(TRIM(supplier_name)) = LOWER(TRIM(%s))
             AND LOWER(TRIM(invoice_number)) = LOWER(TRIM(%s))""",
        (supplier_name, invoice_number),
    )
    return cursor.fetchone() is not None


def match_items_to_stock(conn, items: List[dict]) -> List[dict]:
    """Attach existing stock records to extracted rows or mark rows as new items."""
    cursor = conn.cursor()
    cursor.execute("SELECT id, item, quantity, price, gst_percentage FROM godown_stock ORDER BY item ASC")
    stock = cursor.fetchall()
    by_name = {normalize_name(row["item"]): row for row in stock}

    matched = []
    for item in items:
        key = normalize_name(item["item_name"])
        row, match_type, score = by_name.get(key), "exact", 1.0
        if row is None and key:
            best, best_score = None, 0.0
            sorted_key = " ".join(sorted(key.split()))
            for candidate in stock:
                candidate_key = normalize_name(candidate["item"])
                ratio = SequenceMatcher(None, key, candidate_key).ratio()
                if " ".join(sorted(candidate_key.split())) == sorted_key:
                    ratio = max(ratio, 0.95)
                if ratio > best_score:
                    best, best_score = candidate, ratio
            if best is not None and best_score >= SIMILAR_MATCH_THRESHOLD:
                row, match_type, score = best, "similar", round(best_score, 2)
        result = dict(item)
        if row is None:
            result.update(godown_item_id=None, match_type="new", match_score=0.0,
                          matched_item=None, current_stock=None, current_price=None, current_gst=None)
        else:
            result.update(
                godown_item_id=row["id"], match_type=match_type, match_score=score,
                matched_item=row["item"], current_stock=row["quantity"],
                current_price=float(row["price"]), current_gst=float(row["gst_percentage"]),
            )
            if match_type == "similar":
                result["warnings"] = list(result.get("warnings", [])) + [
                    f"Similar to existing item '{row['item']}' - confirm it is the same product."
                ]
        matched.append(result)
    return matched


@dataclass
class BillRow:
    item_name: str
    quantity: int
    unit_cost: float
    godown_item_id: Optional[int] = None
    gst_percentage: Optional[float] = None


def _clean_rows(rows: List[BillRow]) -> List[BillRow]:
    """Normalize and validate every reviewed row before opening the write transaction."""
    cleaned = []
    for row in rows:
        name = " ".join(str(row.item_name or "").split())
        if not name:
            raise HTTPException(status_code=400, detail="Every row needs an item name.")
        if not isinstance(row.quantity, int) or not 0 < row.quantity <= MAX_QUANTITY:
            raise HTTPException(status_code=400, detail=f"Enter a valid quantity for '{name}'.")
        if row.unit_cost is None or row.unit_cost < 0:
            raise HTTPException(status_code=400, detail=f"Enter a valid cost price for '{name}'.")
        gst_percentage = row.gst_percentage
        if gst_percentage is not None and not 0 <= gst_percentage <= 100:
            raise HTTPException(status_code=400, detail=f"Enter a valid GST percentage for '{name}'.")
        cleaned.append(BillRow(
            name,
            row.quantity,
            round(float(row.unit_cost), 2),
            row.godown_item_id,
            round(float(gst_percentage), 2) if gst_percentage is not None else None,
        ))
    if not cleaned:
        raise HTTPException(status_code=400, detail="Add at least one item before confirming.")
    return cleaned


def apply_bill_to_stock(conn, *, supplier_name: str, invoice_number: str,
                        bill_date: Optional[str], uploaded_by: str, rows: List[BillRow]) -> dict:
    """Record a unique supplier invoice and apply its reviewed quantities atomically."""
    supplier_name = " ".join(str(supplier_name or "").split())
    invoice_number = " ".join(str(invoice_number or "").split())
    if not supplier_name or not invoice_number:
        raise HTTPException(status_code=400, detail="Supplier name and invoice number are required.")
    parsed_date = None
    if bill_date:
        try:
            parsed_date = datetime.strptime(bill_date, "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status_code=400, detail="Bill date must be in YYYY-MM-DD format.")
    rows = _clean_rows(rows)

    cursor = conn.cursor()
    try:
        # Insert the invoice first so the unique supplier/invoice constraint
        # prevents a duplicate scan from applying stock a second time.
        cursor.execute(
            """INSERT INTO supplier_bills (supplier_name, invoice_number, bill_date, uploaded_by)
               VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING id""",
            (supplier_name, invoice_number, parsed_date, uploaded_by),
        )
        created = cursor.fetchone()
        if not created:
            raise HTTPException(
                status_code=409,
                detail=f"Invoice '{invoice_number}' from '{supplier_name}' was already added to the godown.",
            )
        bill_id = created["id"]

        # Merge rows that point at the same stock item so each one is applied once.
        groups: Dict[str, BillRow] = {}
        for row in rows:
            key = f"id:{row.godown_item_id}" if row.godown_item_id else f"name:{normalize_name(row.item_name)}"
            if key in groups:
                groups[key].quantity += row.quantity
                groups[key].unit_cost = row.unit_cost or groups[key].unit_cost
                if row.gst_percentage is not None:
                    groups[key].gst_percentage = row.gst_percentage
            else:
                groups[key] = BillRow(
                    row.item_name, row.quantity, row.unit_cost, row.godown_item_id, row.gst_percentage
                )

        summary = []
        for row in groups.values():
            target_id = row.godown_item_id
            if target_id is None:
                cursor.execute(
                    "SELECT id FROM godown_stock WHERE LOWER(TRIM(item)) = LOWER(TRIM(%s))", (row.item_name,)
                )
                existing = cursor.fetchone()
                target_id = existing["id"] if existing else None

            if target_id is not None:
                cursor.execute(
                    """UPDATE godown_stock
                       SET quantity = quantity + %s,
                           cost_price = CASE WHEN %s > 0 THEN %s ELSE cost_price END,
                           updated_at = now()
                       WHERE id = %s
                       RETURNING id, item, quantity, price, gst_percentage""",
                    (row.quantity, row.unit_cost, row.unit_cost, target_id),
                )
                stock_row = cursor.fetchone()
                if not stock_row:
                    raise HTTPException(status_code=400, detail=f"Stock item for '{row.item_name}' no longer exists.")
                is_new = False
            else:
                cursor.execute(
                    """INSERT INTO godown_stock (item, quantity, price, gst_percentage, cost_price)
                       VALUES (%s, %s, %s, %s, %s)
                       ON CONFLICT (item) DO UPDATE
                           SET quantity = godown_stock.quantity + EXCLUDED.quantity,
                               updated_at = now()
                       RETURNING id, item, quantity, price, gst_percentage""",
                    (
                        row.item_name,
                        row.quantity,
                        round(row.unit_cost + 2, 2),
                        row.gst_percentage if row.gst_percentage is not None else 0,
                        row.unit_cost,
                    ),
                )
                stock_row = cursor.fetchone()
                is_new = True

            cursor.execute(
                """INSERT INTO supplier_bill_items (bill_id, item_name, quantity, unit_cost, godown_item_id, is_new_item)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (bill_id, row.item_name, row.quantity, row.unit_cost, stock_row["id"], is_new),
            )
            cursor.execute(
                """INSERT INTO supplier_bill_stock_log
                       (bill_id, godown_item_id, item_name, extracted_quantity, stock_before, stock_after, is_new_item)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                (bill_id, stock_row["id"], stock_row["item"], row.quantity,
                 stock_row["quantity"] - row.quantity, stock_row["quantity"], is_new),
            )
            summary.append({
                "item": stock_row["item"],
                "added_quantity": row.quantity,
                "new_stock": stock_row["quantity"],
                "is_new_item": is_new,
                "price_pending": float(stock_row["price"]) == 0,
            })
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"bill_id": bill_id, "items": summary}
