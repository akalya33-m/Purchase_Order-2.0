"""Read order slips, extract item quantities, and persist confirmed bills."""

import os
import re
from pathlib import Path
import cv2
from datetime import date
from collections import defaultdict
from dotenv import find_dotenv, load_dotenv
from paddleocr import PaddleOCR
from backend.database import connect_database

# Prefer the backend's local environment file; deployed services provide their
# settings through environment variables and may not have a local .env file.
ENV_PATH = Path(__file__).resolve().parent / ".env"
if ENV_PATH.exists():
    load_dotenv(dotenv_path=ENV_PATH)
else:
    load_dotenv(find_dotenv())

# Database access and billing helpers keep OCR output connected to the same
# PostgreSQL data used by the API, so confirmed orders update shared inventory.

def get_connection():
    """Open the shared PostgreSQL connection used by the application."""
    return connect_database()

def generate_bill_number(cursor):
    """Choose the next invoice number from existing purchase-order numbers."""
    cursor.execute("""
        SELECT COALESCE(MAX(CAST(SUBSTRING(bill_number FROM 5) AS INTEGER)), 1000) + 1 AS next_id 
        FROM purchase_orders 
        WHERE bill_number LIKE 'INV-%';
    """)
    res = cursor.fetchone()
    next_id = res['next_id'] if res and res['next_id'] else 1001
    return f"INV-{next_id}"

def update_customer_metrics(cursor, customer_id, purchase_date):
    """Updates customer purchase history and classifies customer type (NEW vs OLD)."""
    cursor.execute("""
        INSERT INTO customer_purchase_counts (customer_id, total_order_count, customer_type, first_purchase_date, last_purchase_date)
        VALUES (%s, 1, 'NEW', %s, %s)
        ON CONFLICT (customer_id) DO UPDATE SET
            total_order_count = customer_purchase_counts.total_order_count + 1,
            last_purchase_date = EXCLUDED.last_purchase_date,
            customer_type = CASE 
                WHEN customer_purchase_counts.total_order_count + 1 > 2 THEN 'OLD' 
                ELSE 'NEW' 
            END;
    """, (customer_id, purchase_date, purchase_date))

def consolidate_items(items):
    """Aggregates duplicate extracted items into consolidated quantities."""
    aggregated = defaultdict(int)
    for item in items:
        name = item['item_name'].strip().lower()
        aggregated[name] += int(item['quantity'])
    return [{"item_name": k, "quantity": v} for k, v in aggregated.items()]

def commit_bill_and_deduct_stock(customer_id, items, existing_bill_num=None):
    """
    Validate stock and atomically save a new or edited bill with its stock changes.

    All database writes share one transaction so a failed order cannot leave
    the bill, its line items, and inventory quantities out of sync.
    """
    conn = get_connection()
    cursor = conn.cursor()
    current_date = str(date.today())

    try:
        # Merge repeated OCR rows first so each catalog item is validated and
        # charged once using its total requested quantity.
        items = consolidate_items(items)
        calculated_items = []
        subtotal, total_gst = 0.0, 0.0

        # Read current catalog prices/tax and validate before writing anything.
        for item in items:
            c_item = item['item_name']
            qty = item['quantity']

            cursor.execute("SELECT price, gst_percentage, quantity FROM godown_stock WHERE LOWER(item) = LOWER(%s);", (c_item,))
            row = cursor.fetchone()
            if not row:
                raise ValueError(f"Item '{c_item}' does not exist in inventory stock catalog.")
            
            available_stock = int(row['quantity'])
            if available_stock < qty and not existing_bill_num:
                raise ValueError(f"Insufficient stock for '{c_item}'. Requested: {qty}, Available: {available_stock}")

            price = float(row['price'])
            gst_pct = float(row['gst_percentage'])

            line_sub = price * qty
            line_gst = line_sub * (gst_pct / 100.0)
            line_tot = line_sub + line_gst

            subtotal += line_sub
            total_gst += line_gst

            calculated_items.append({
                "item_name": c_item, 
                "quantity": qty, 
                "unit_price": price,
                "gst_percentage": gst_pct, 
                "gst_amount": round(line_gst, 2), 
                "line_total": round(line_tot, 2)
            })

        subtotal = round(subtotal, 2)
        total_gst = round(total_gst, 2)
        grand_total = round(subtotal + total_gst, 2)

        if existing_bill_num:
            # Editing a bill adjusts stock only by the quantity difference,
            # then replaces its stored lines and records an audit trail.
            bill_number = existing_bill_num
            cursor.execute("SELECT item_name, quantity FROM purchase_order_items WHERE bill_number = %s;", (bill_number,))
            old_items = {row['item_name']: row['quantity'] for row in cursor.fetchall()}
            new_items = {ci['item_name']: ci['quantity'] for ci in calculated_items}
            
            all_items = set(old_items.keys()).union(set(new_items.keys()))

            for item_name in all_items:
                old_q = old_items.get(item_name, 0)
                new_q = new_items.get(item_name, 0)
                delta = new_q - old_q

                if delta != 0:
                    cursor.execute("UPDATE godown_stock SET quantity = quantity - %s WHERE LOWER(item) = LOWER(%s);", (delta, item_name))
                    cursor.execute("""
                        INSERT INTO order_edit_history (bill_number, edit_stage, item_name, old_quantity, new_quantity, delta_stock)
                        VALUES (%s, 'POST_BILLING', %s, %s, %s, %s);
                    """, (bill_number, item_name, old_q, new_q, delta))

            cursor.execute("DELETE FROM purchase_order_items WHERE bill_number = %s;", (bill_number,))
            cursor.execute("""
                UPDATE purchase_orders SET subtotal=%s, total_gst=%s, grand_total=%s, status='EDITED'
                WHERE bill_number=%s;
            """, (subtotal, total_gst, grand_total, bill_number))

        else:
            # A new bill consumes the requested stock and increments customer
            # purchase metrics before its header and line items are stored.
            update_customer_metrics(cursor, customer_id, current_date)
            bill_number = generate_bill_number(cursor)
            
            for ci in calculated_items:
                cursor.execute("UPDATE godown_stock SET quantity = quantity - %s WHERE LOWER(item) = LOWER(%s);", (ci['quantity'], ci['item_name']))

            cursor.execute("""
                INSERT INTO purchase_orders (bill_number, customer_id, purchase_date, subtotal, total_gst, grand_total, status)
                VALUES (%s, %s, %s, %s, %s, %s, 'FINALIZED');
            """, (bill_number, customer_id, current_date, subtotal, total_gst, grand_total))

        # Store a snapshot of the catalog prices and tax used for this bill.
        for ci in calculated_items:
            cursor.execute("""
                INSERT INTO purchase_order_items (bill_number, item_name, quantity, unit_price, gst_percentage, gst_amount, line_total)
                VALUES (%s, %s, %s, %s, %s, %s, %s);
            """, (bill_number, ci['item_name'], ci['quantity'], ci['unit_price'], ci['gst_percentage'], ci['gst_amount'], ci['line_total']))

        conn.commit()
        return {"bill_number": bill_number, "grand_total": grand_total, "items": calculated_items}

    except Exception as e:
        conn.rollback()
        raise e
    finally:
        cursor.close()
        conn.close()

# OCR extraction is isolated in this class: image variants improve recognition,
# parsing turns text into item/quantity candidates, and consensus filters noise.

class InvoiceOCREngine:
    def __init__(self):
        """Initializes a production-oriented English OCR engine.

        The installed PaddleOCR package supplies the compatible model weights.
        Accuracy is improved through resolution-aware preprocessing and
        multi-pass consensus rather than a model-specific API dependency.
        """
        self.ocr = PaddleOCR(
            lang="en",
            use_angle_cls=True,
            show_log=False,
        )
        self.extraction_percentage = 0.0
        self.confidence = 0.0
        self.recognized_lines = []
        # These patterns support common handwritten/printed quantity formats
        # while limiting parsed quantities to prevent totals becoming quantities.
        self.item_pattern = re.compile(
            r"^(?P<name>.+?\S)\s*[-→:=]?\s*(?P<quantity>\d{1,3})$"
        )

    _QTY_TOKEN = re.compile(r"(?:[-:xX×]*\d{1,3}|[-:xX×]+[OolI])")
    _TRAILING_QTY = re.compile(
        r"^(?P<name>.+?\S)\s*[-:=xX×]?\s*(?P<quantity>\d{1,3}|[OolI])$"
    )
    _DIGIT_FIX = str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1"})
    _SUMMARY_LABELS = {
        "id", "total", "subtotal", "grandtotal", "gst", "tax", "amount",
        "price", "rate", "qty", "quantity", "invoice", "date", "customer",
    }
    _MAX_QUANTITY = 999

    @classmethod
    def _parse_quantity_token(cls, text: str):
        """Convert a plausible OCR token to a positive, bounded quantity."""
        token = str(text or "").strip()
        if not cls._QTY_TOKEN.fullmatch(token):
            return None
        if re.fullmatch(r"[-:xX×]*\d{1,3}", token):
            digits = re.sub(r"[^0-9]", "", token)
        else:
            # OCR lookalikes are accepted only with an explicit quantity
            # marker, so an item token such as "I" cannot become quantity 1.
            if not re.fullmatch(r"[-:xX×]+[OolI]", token):
                return None
            digits = token[-1].translate(cls._DIGIT_FIX)
        value = int(digits)
        return value if 0 < value <= cls._MAX_QUANTITY else None

    @classmethod
    def _line_is_same_row(cls, current_line, candidate):
        """Group OCR boxes that overlap vertically into one visual text row."""
        top = min(item["y_center"] - item["height"] / 2 for item in current_line)
        bottom = max(item["y_center"] + item["height"] / 2 for item in current_line)
        candidate_top = candidate["y_center"] - candidate["height"] / 2
        candidate_bottom = candidate["y_center"] + candidate["height"] / 2
        overlap = max(0.0, min(bottom, candidate_bottom) - max(top, candidate_top))
        candidate_height = max(candidate["height"], 1.0)
        line_height = max(bottom - top, 1.0)
        return overlap / min(line_height, candidate_height) >= 0.45

    def _generate_ocr_variants(self, image_path: str):
        """Prepare differently enhanced copies so OCR can handle varied image quality."""
        image = cv2.imread(image_path)
        if image is None:
            raise ValueError(f"Unable to decode image at {image_path}")

        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

        # Small photos lose strokes in detection.  Keep the original dimensions
        # for output boxes, but give the recognizer at least 1600 px of width.
        scale = 1.0
        if gray.shape[1] < 1600:
            scale = min(4.0, 1600.0 / gray.shape[1])
            gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)

        # Keep the source geometry intact.  A tilt estimate made from all
        # glyphs is unreliable on sparse invoices and can rotate the page in
        # the wrong direction; Paddle's angle classifier handles line rotation.
        deskewed = gray

        # CLAHE plus large-scale background subtraction handles shadows and
        # yellow/grey paper without destroying thin character strokes.
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        contrast = clahe.apply(deskewed)
        background = cv2.GaussianBlur(contrast, (0, 0), 21)
        flattened = cv2.divide(contrast, background, scale=255)
        denoised = cv2.bilateralFilter(contrast, 7, 45, 45)
        adaptive = cv2.adaptiveThreshold(
            denoised, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY, 41, 12
        )
        sharpen = cv2.addWeighted(contrast, 1.35, cv2.GaussianBlur(contrast, (0, 0), 1.5), -0.35, 0)

        variants = [
            ("source", image, 1.0),
            ("upscaled", cv2.cvtColor(deskewed, cv2.COLOR_GRAY2BGR), scale),
            ("lighting-normalized", cv2.cvtColor(flattened, cv2.COLOR_GRAY2BGR), scale),
            ("adaptive-threshold", adaptive, scale),
            ("sharpened", cv2.cvtColor(sharpen, cv2.COLOR_GRAY2BGR), scale),
        ]
        # Do not assume a particular ink color. Different pen colors and paper
        # lighting can make one channel substantially clearer than grayscale.
        for index, channel in enumerate(cv2.split(image)):
            channel = cv2.resize(
                channel,
                None,
                fx=scale,
                fy=scale,
                interpolation=cv2.INTER_CUBIC,
            ) if scale != 1.0 else channel
            variants.append((f"channel-{index}", channel, scale))
        return variants

    @staticmethod
    def _line_text_confidence(line):
        """Summarize OCR confidence for the boxes that make up a text line."""
        return round(sum(item["score"] for item in line) / len(line), 4) if line else 0.0

    def _extract_from_results(self, results):
        """Group OCR boxes into rows and parse candidate item names and quantities."""
        extracted_boxes = []
        if not results or not results[0]:
            return [], 0.0, 0.0, []

        for line in results[0]:
            box, (text, score) = line
            ys = [p[1] for p in box]
            xs = [p[0] for p in box]
            y_min, y_max = min(ys), max(ys)
            x_min, x_max = min(xs), max(xs)
            extracted_boxes.append({
                "text": text.strip(),
                "score": float(score),
                "y_center": (y_min + y_max) / 2.0,
                "height": abs(y_max - y_min),
                "x1": x_min,
                "x2": x_max,
            })

        extracted_boxes.sort(key=lambda x: x["y_center"])
        grouped_lines = []
        current_line = []
        for item in extracted_boxes:
            if not current_line:
                current_line.append(item)
                continue
            if self._line_is_same_row(current_line, item):
                current_line.append(item)
            else:
                current_line.sort(key=lambda i: i["x1"])
                grouped_lines.append(current_line)
                current_line = [item]

        if current_line:
            current_line.sort(key=lambda i: i["x1"])
            grouped_lines.append(current_line)

        confidence = round(
            sum(item["score"] for item in extracted_boxes) / len(extracted_boxes), 4
        ) if extracted_boxes else 0.0

        # Keep every recognized row for review, including headers and rows whose
        # quantities were unclear; only validated item candidates are billable.
        extracted_pairs = []
        recognized_lines = []
        for line in grouped_lines:
            item_texts = [item["text"] for item in line]
            full_line = " ".join(item_texts).strip()
            item_name = ""
            quantity = None
            quantity_confidence = 0.0
            quantity_index = next(
                (
                    index
                    for index in range(len(item_texts) - 1, -1, -1)
                    if self._QTY_TOKEN.fullmatch(item_texts[index].strip())
                ),
                None,
            )

            if quantity_index is not None:
                quantity = self._parse_quantity_token(item_texts[quantity_index])
                quantity_confidence = line[quantity_index]["score"]
                item_name = " ".join(item_texts[:quantity_index]).strip(" -:=")
            else:
                match = self.item_pattern.search(full_line)
                if match:
                    item_name = match.group("name").strip()
                    quantity = self._parse_quantity_token(match.group("quantity"))
                    quantity_confidence = self._line_text_confidence(line)
                else:
                    match = self._TRAILING_QTY.search(full_line)
                    if match:
                        item_name = match.group("name").strip(" -:=")
                        quantity = self._parse_quantity_token(match.group("quantity"))
                        quantity_confidence = self._line_text_confidence(line)
                if not item_name:
                    item_name = full_line.strip(" -:=")

            item_name = re.sub(r"\s+[xX\u00d7]$", "", item_name).strip(" -:=")
            normalized_line = re.sub(r"[^a-z0-9]", "", full_line.lower())
            normalized_name = re.sub(r"[^a-z0-9]", "", item_name.lower())
            is_summary_line = (
                normalized_name in self._SUMMARY_LABELS
                or normalized_line in self._SUMMARY_LABELS
            )
            item_confidence = self._line_text_confidence(
                line[:quantity_index] if quantity_index is not None else line
            )
            is_item_candidate = bool(
                item_name
                and quantity is not None
                and not is_summary_line
            )

            if is_item_candidate:
                parse_reason = None
            elif is_summary_line:
                parse_reason = "The recognized text is a summary or header label, not an order item."
            elif quantity is None:
                parse_reason = "No quantity was recognized at the end of this OCR line."
            elif not item_name:
                parse_reason = "No item name was recognized before the quantity."
            else:
                parse_reason = "The OCR text did not satisfy item parsing rules."

            recognized_lines.append({
                "text": full_line,
                "item_name": item_name,
                "quantity": quantity,
                "confidence": self._line_text_confidence(line),
                "item_confidence": item_confidence,
                "quantity_confidence": quantity_confidence,
                "is_item_candidate": is_item_candidate,
                "parse_reason": parse_reason,
                "bounding_box": [
                    min(i["x1"] for i in line),
                    min(i["y_center"] - i["height"] / 2 for i in line),
                    max(i["x2"] for i in line),
                    max(i["y_center"] + i["height"] / 2 for i in line),
                ],
            })

            if is_item_candidate:
                extracted_pairs.append({
                    "item_name": item_name,
                    "quantity": quantity,
                    "item_confidence": item_confidence,
                    "quantity_confidence": quantity_confidence,
                    "line_confidence": self._line_text_confidence(line),
                    "bounding_box": [
                        min(i["x1"] for i in line),
                        min(i["y_center"] - i["height"] / 2 for i in line),
                        max(i["x2"] for i in line),
                        max(i["y_center"] + i["height"] / 2 for i in line),
                    ],
                })

        extraction_percentage = round(
            (len(extracted_pairs) / len(grouped_lines)) * 100, 2
        ) if grouped_lines else 0.0
        return extracted_pairs, confidence, extraction_percentage, recognized_lines

    @staticmethod
    def _quantity_crop_variants(crop):
        """Enhance a right-side row crop for separate-column quantity recognition."""
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if len(crop.shape) == 3 else crop
        scale = min(4.0, 1200.0 / max(gray.shape[1], 1))
        if scale > 1.0:
            gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        contrast = clahe.apply(gray)
        background = cv2.GaussianBlur(contrast, (0, 0), 15)
        flattened = cv2.divide(contrast, background, scale=255)
        adaptive = cv2.adaptiveThreshold(
            contrast, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY, 31, 8
        )
        variants = [
            ("gray", cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR), scale),
            ("contrast", cv2.cvtColor(contrast, cv2.COLOR_GRAY2BGR), scale),
            ("normalized", cv2.cvtColor(flattened, cv2.COLOR_GRAY2BGR), scale),
            ("adaptive", adaptive, scale),
        ]
        if len(crop.shape) == 3:
            for index, channel in enumerate(cv2.split(crop)):
                channel = cv2.resize(
                    channel, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC
                ) if scale > 1.0 else channel
                variants.append((f"channel-{index}", channel, scale))
        return variants

    @classmethod
    def _quantity_candidates(cls, results):
        """Collect valid numeric tokens and their vertical positions from OCR output."""
        candidates = []
        if not results or not results[0]:
            return candidates
        for box, (text, score) in results[0]:
            y_center = sum(point[1] for point in box) / len(box)
            token_text = str(text or "").strip()
            numeric_tokens = re.findall(r"[-:xX×]*[0-9OolI]{1,3}", token_text)
            for token in numeric_tokens:
                quantity = cls._parse_quantity_token(token)
                if quantity is not None:
                    candidates.append((quantity, float(score), y_center))
        return candidates

    def _recover_row_quantities(self, image, recognized_lines):
        """Recover a missing quantity from the same visual row's separate quantity column."""
        recovered = []
        height, width = image.shape[:2]
        for line in recognized_lines:
            if line.get("is_item_candidate") or not line.get("item_name"):
                continue
            x1, y1, x2, y2 = line["bounding_box"]
            row_height = max(y2 - y1, 12.0)
            top = max(0, int(y1 - row_height * 0.9))
            bottom = min(height, int(y2 + row_height * 0.9))
            left = min(width - 1, max(0, int(x2 + max(8.0, width * 0.015))))
            if left >= width - 2 or bottom <= top:
                continue
            crop = image[top:bottom, left:width]
            votes = []
            expected_y = ((y1 + y2) / 2.0 - top)
            for _, variant, scale in self._quantity_crop_variants(crop):
                for quantity, score, y_center in self._quantity_candidates(
                    self.ocr.ocr(variant, cls=True)
                ):
                    scaled_expected_y = expected_y * scale
                    y_tolerance = max(18.0, (y2 - y1) * scale * 0.45)
                    if abs(y_center - scaled_expected_y) <= y_tolerance:
                        votes.append((quantity, score))
            if not votes:
                continue
            grouped = {}
            for quantity, score in votes:
                entry = grouped.setdefault(quantity, {"count": 0, "scores": []})
                entry["count"] += 1
                entry["scores"].append(score)
            quantity, evidence = max(
                grouped.items(),
                key=lambda item: (
                    item[1]["count"],
                    sum(item[1]["scores"]) / len(item[1]["scores"]),
                ),
            )
            mean_score = sum(evidence["scores"]) / len(evidence["scores"])
            # A single weak crop result is not enough to make a billing decision.
            if evidence["count"] < 2 and mean_score < 0.90:
                continue
            line_confidence = round(
                (float(line.get("item_confidence", 0.0)) + mean_score) / 2,
                4,
            )
            line["quantity"] = quantity
            line["quantity_confidence"] = round(mean_score, 4)
            line["is_item_candidate"] = True
            line["parse_reason"] = None
            recovered.append({
                "item_name": line["item_name"],
                "quantity": quantity,
                "item_confidence": line.get("item_confidence", 0.0),
                "quantity_confidence": round(mean_score, 4),
                "line_confidence": line_confidence,
                "bounding_box": line["bounding_box"],
                "_evidence_count": evidence["count"],
            })
        return recovered

    # Geometry and text similarity are used together because OCR variants can
    # split one printed row into fragments or recognize it more than once.
    @staticmethod
    def _same_physical_row(first, second):
        """Return whether two OCR boxes occupy the same vertical row."""
        first_box = first["bounding_box"]
        second_box = second["bounding_box"]
        first_top, first_bottom = first_box[1], first_box[3]
        second_top, second_bottom = second_box[1], second_box[3]
        overlap = max(0.0, min(first_bottom, second_bottom) - max(first_top, second_top))
        first_height = max(first_bottom - first_top, 1.0)
        second_height = max(second_bottom - second_top, 1.0)
        return overlap / min(first_height, second_height) >= 0.45

    @staticmethod
    def _same_item_text(first, second):
        """Compare normalized item text while rejecting very short accidental matches."""
        from difflib import SequenceMatcher

        first_name = re.sub(r"[^a-z0-9]", "", str(first.get("item_name", "")).lower())
        second_name = re.sub(r"[^a-z0-9]", "", str(second.get("item_name", "")).lower())
        if sum(char.isalpha() for char in first_name) < 2 or sum(
            char.isalpha() for char in second_name
        ) < 2:
            return False
        return (
            first_name in second_name
            or second_name in first_name
            or SequenceMatcher(None, first_name, second_name).ratio() >= 0.60
        )

    @classmethod
    def _deduplicate_recognized_lines(cls, lines):
        """Collapse repeated readings and flag same-row quantity disagreements."""
        deduplicated = []
        for line in lines:
            if not line.get("item_name"):
                deduplicated.append(line)
                continue
            duplicate_index = next(
                (
                    index for index, existing in enumerate(deduplicated)
                    if existing.get("item_name")
                    and cls._same_physical_row(existing, line)
                    and cls._same_item_text(existing, line)
                ),
                None,
            )
            if duplicate_index is None:
                deduplicated.append(line)
                continue
            existing = deduplicated[duplicate_index]
            if existing.get("quantity_review_required"):
                continue
            quantities = {
                existing.get("quantity"),
                line.get("quantity"),
            }
            if (
                existing.get("is_item_candidate")
                and line.get("is_item_candidate")
                and len(quantities) > 1
            ):
                conflict = max(
                    (existing, line),
                    key=lambda item: (
                        item.get("item_confidence", 0.0),
                        item.get("confidence", 0.0),
                        len(item.get("item_name", "")),
                    ),
                ).copy()
                conflict["quantity"] = None
                conflict["quantity_confidence"] = 0.0
                conflict["is_item_candidate"] = False
                conflict["quantity_review_required"] = True
                conflict["parse_reason"] = (
                    "Conflicting quantities were detected for this physical OCR row."
                )
                deduplicated[duplicate_index] = conflict
                continue
            current_rank = (
                line.get("quantity_confidence", 0.0),
                line.get("confidence", 0.0),
                len(line.get("item_name", "")),
            )
            existing_rank = (
                existing.get("quantity_confidence", 0.0),
                existing.get("confidence", 0.0),
                len(existing.get("item_name", "")),
            )
            if current_rank > existing_rank:
                deduplicated[duplicate_index] = line
        return sorted(deduplicated, key=lambda line: line["bounding_box"][1])

    @classmethod
    def _resolve_extracted_row_conflicts(cls, pairs, recognized_lines):
        """Remove conflicting bill candidates and flag their source rows for review."""
        resolved = []
        conflict_rows = []
        for pair in sorted(pairs, key=lambda item: item["bounding_box"][1]):
            duplicate_index = next(
                (
                    index for index, existing in enumerate(resolved)
                    if cls._same_physical_row(existing, pair)
                    and cls._same_item_text(existing, pair)
                ),
                None,
            )
            if duplicate_index is None:
                resolved.append(pair)
                continue
            existing = resolved[duplicate_index]
            if existing["quantity"] != pair["quantity"]:
                conflict_rows.append((existing, pair))
                resolved.pop(duplicate_index)
                continue
            current_rank = (
                pair.get("quantity_confidence", 0.0),
                pair.get("line_confidence", 0.0),
                len(pair.get("item_name", "")),
            )
            existing_rank = (
                existing.get("quantity_confidence", 0.0),
                existing.get("line_confidence", 0.0),
                len(existing.get("item_name", "")),
            )
            if current_rank > existing_rank:
                resolved[duplicate_index] = pair

        for first, second in conflict_rows:
            for line in recognized_lines:
                if (
                    cls._same_physical_row(line, first)
                    and cls._same_item_text(line, first)
                ):
                    line["quantity"] = None
                    line["quantity_confidence"] = 0.0
                    line["is_item_candidate"] = False
                    line["quantity_review_required"] = True
                    line["parse_reason"] = (
                        "Conflicting quantities were detected for this physical OCR row."
                    )
        return resolved

    def extract_items_from_image(self, image_path: str):
        """Scan an image and return only OCR rows supported by consensus.

        A single OCR pass can hallucinate a quantity from a border, total, or
        table line.  Requiring independent preprocessing passes to agree is
        substantially safer than selecting the pass with the largest row
        count, while a very high-confidence original pass is retained for
        clean documents.
        """
        if not os.path.exists(image_path):
            raise FileNotFoundError(f"Image not found at {image_path}")

        all_pairs = []
        all_results = []
        variants = self._generate_ocr_variants(image_path)
        for _, variant, scale in variants:
            results = self.ocr.ocr(variant, cls=True)
            extracted_pairs, confidence, extraction_percentage, recognized_lines = self._extract_from_results(results)
            if scale != 1.0:
                for pair in extracted_pairs:
                    pair["bounding_box"] = [coord / scale for coord in pair["bounding_box"]]
                for line in recognized_lines:
                    line["bounding_box"] = [coord / scale for coord in line["bounding_box"]]
            all_pairs.append((confidence, extracted_pairs))
            all_results.append(
                (len(extracted_pairs), extraction_percentage, confidence, recognized_lines)
            )

        best_index = max(
            range(len(all_results)),
            key=lambda index: self._result_quality(all_results[index][3]),
        )
        best_confidence = all_results[best_index][2]
        best_lines = all_results[best_index][3]
        source_image = cv2.imread(image_path)
        if source_image is None:
            raise ValueError(f"Unable to decode image at {image_path}")
        recovered_pairs = self._recover_row_quantities(source_image, best_lines)
        if recovered_pairs:
            all_pairs.append((best_confidence, recovered_pairs))
        best_lines = self._deduplicate_recognized_lines(best_lines)
        merged = self._merge_variant_pairs(all_pairs)
        merged = self._resolve_extracted_row_conflicts(merged, best_lines)
        self.confidence = best_confidence
        self.extraction_percentage = round(
            (len(merged) / len(best_lines)) * 100, 2
        ) if best_lines else 0.0
        self.recognized_lines = best_lines
        return merged

    @staticmethod
    def _result_quality(recognized_lines):
        """Rank OCR passes by quantity certainty and usable item-row evidence."""
        item_lines = [
            line for line in recognized_lines if line.get("is_item_candidate")
        ]
        if not item_lines:
            return (-1.0, -1, -1, -1)
        mean_quantity_confidence = sum(
            line.get("quantity_confidence", 0.0) for line in item_lines
        ) / len(item_lines)
        high_confidence_rows = sum(
            line.get("quantity_confidence", 0.0) >= 0.75
            for line in item_lines
        )
        return (
            round(mean_quantity_confidence, 4),
            high_confidence_rows,
            len(item_lines),
            -sum(
                line.get("quantity_confidence", 0.0) < 0.5
                for line in recognized_lines
            ),
        )

    @staticmethod
    def _merge_variant_pairs(all_pairs):
        """Merge cross-pass rows, requiring agreement unless one pass is highly confident."""
        from difflib import SequenceMatcher

        def key(name):
            return re.sub(r"[^a-z0-9]", "", name.lower())

        votes = []
        for confidence, pairs in all_pairs:
            for pair in pairs:
                for vote in votes:
                    if (
                        vote["quantity"] == pair["quantity"]
                        and InvoiceOCREngine._same_physical_row(vote, pair)
                        and SequenceMatcher(
                            None, key(vote["item_name"]), key(pair["item_name"])
                        ).ratio() >= 0.86
                    ):
                        vote["count"] += 1
                        vote["confidence"] = max(
                            vote["confidence"],
                            pair.get("line_confidence", confidence),
                        )
                        break
                else:
                    votes.append({
                        **pair,
                        "count": pair.get("_evidence_count", 1),
                        "confidence": pair.get("line_confidence", confidence),
                    })
        accepted = []
        for vote in votes:
            # Require cross-variant agreement unless one pass has strong
            # evidence for the complete row.
            if vote["count"] < 2 and vote["confidence"] < 0.90:
                continue
            normalized = key(vote["item_name"])
            if sum(char.isalpha() for char in normalized) < 2:
                continue
            vote["normalized"] = normalized
            accepted.append(vote)

        # Detector variants sometimes return a complete row and a shorter
        # fragment from the same y-position (for example "Medium" in
        # "Kangaro Stapler Medium"). Keep the stronger, more complete row.
        accepted.sort(
            key=lambda item: (
                item["bounding_box"][1],
                -item["count"],
                -item["confidence"],
                -len(item["normalized"]),
            )
        )
        merged_votes = []
        for vote in accepted:
            duplicate_index = None
            for index, existing in enumerate(merged_votes):
                same_row = abs(
                    vote["bounding_box"][1] - existing["bounding_box"][1]
                ) <= max(
                    12.0,
                    (vote["bounding_box"][3] - vote["bounding_box"][1]) * 0.75,
                )
                if not same_row:
                    continue
                similarity = SequenceMatcher(
                    None, vote["normalized"], existing["normalized"]
                ).ratio()
                contained = (
                    vote["normalized"] in existing["normalized"]
                    or existing["normalized"] in vote["normalized"]
                )
                same_quantity_row = (
                    vote["quantity"] == existing["quantity"]
                    and InvoiceOCREngine._same_physical_row(vote, existing)
                )
                if contained or same_quantity_row or similarity >= 0.86:
                    duplicate_index = index
                    break
            if duplicate_index is None:
                merged_votes.append(vote)
                continue
            existing = merged_votes[duplicate_index]
            current_rank = (
                vote["count"], vote["confidence"], len(vote["normalized"])
            )
            existing_rank = (
                existing["count"], existing["confidence"], len(existing["normalized"])
            )
            if current_rank > existing_rank:
                merged_votes[duplicate_index] = vote

        merged = [
            {
                k: v for k, v in vote.items()
                if k not in {"count", "confidence", "normalized", "_evidence_count"}
            }
            for vote in merged_votes
        ]
        merged.sort(key=lambda p: p["bounding_box"][1])
        return merged

# Manual smoke test for local development. If the sample image exists, this
# runs OCR and commits a real bill to the database selected by the environment.

if __name__ == "__main__":
    import json

    ocr_engine = InvoiceOCREngine()
    test_image_path = "sample_invoice.png"
    test_customer_id = "CUST-1001"

    if os.path.exists(test_image_path):
        print(f"--- Running OCR Inference on {test_image_path} ---")
        detected_items = ocr_engine.extract_items_from_image(test_image_path)
        print("Detected Raw Items:", json.dumps(detected_items, indent=2))

        if detected_items:
            print("\n--- Committing to Inventory Database ---")
            try:
                billing_result = commit_bill_and_deduct_stock(
                    customer_id=test_customer_id,
                    items=detected_items
                )
                print("Billing Finalized Successfully!")
                print(json.dumps(billing_result, indent=2))
            except Exception as err:
                print(f"Execution Error: {err}")
    else:
        print(f"Sample image '{test_image_path}' not found. Place a sample invoice image to test directly.")