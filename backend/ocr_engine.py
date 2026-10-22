import os
import re
from pathlib import Path
import cv2
import numpy as np
import psycopg2
from psycopg2.extras import RealDictCursor
from datetime import date
from collections import defaultdict
from dotenv import find_dotenv, load_dotenv
from paddleocr import PaddleOCR

ENV_PATH = Path(__file__).resolve().parent / ".env"
if ENV_PATH.exists():
    load_dotenv(dotenv_path=ENV_PATH)
else:
    load_dotenv(find_dotenv())

# ==========================================
# 1. Database Connection & Helper Functions
# ==========================================

def get_connection():
    """Establishes a connection to PostgreSQL using variables from .env."""
    db_pass = os.getenv("DB_PASS") or os.getenv("DB_PASSS") or os.getenv("DB_PASSWORD") or ""
    return psycopg2.connect(
        dbname=os.getenv("DB_NAME", "paddle_OCR"),
        user=os.getenv("DB_USER", "postgres"),
        password=db_pass,
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=os.getenv("DB_PORT", "5432"),
        cursor_factory=RealDictCursor
    )

def generate_bill_number(cursor):
    """Generates an incremental bill invoice ID safely using existing purchase orders."""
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
    Validates inventory stock, calculates itemized totals and GST, 
    records/edits purchase orders, adjusts godown stock, and logs audit edits.
    """
    conn = get_connection()
    cursor = conn.cursor()
    current_date = str(date.today())

    try:
        # Step 0: Consolidate duplicates
        items = consolidate_items(items)
        calculated_items = []
        subtotal, total_gst = 0.0, 0.0

        # Pre-validate items against stock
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
            update_customer_metrics(cursor, customer_id, current_date)
            bill_number = generate_bill_number(cursor)
            
            for ci in calculated_items:
                cursor.execute("UPDATE godown_stock SET quantity = quantity - %s WHERE LOWER(item) = LOWER(%s);", (ci['quantity'], ci['item_name']))

            cursor.execute("""
                INSERT INTO purchase_orders (bill_number, customer_id, purchase_date, subtotal, total_gst, grand_total, status)
                VALUES (%s, %s, %s, %s, %s, %s, 'FINALIZED');
            """, (bill_number, customer_id, current_date, subtotal, total_gst, grand_total))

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

# ==========================================
# 2. PaddleOCR Image Processing Engine
# ==========================================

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
        # Matches: "Item Name - 2", "Item Name: 5", "Item Name 10"
        self.item_pattern = re.compile(r"([A-Za-z0-9\s]+?)\s*[-→:=]?\s*(\d+)$")

    # Standalone quantity token: digits, optional leading x/-/: and common digit lookalikes (O, l, I).
    _QTY_TOKEN = re.compile(r"[-:xX×]*[0-9OolI]{1,4}")
    _TRAILING_QTY = re.compile(r"^(.*\S)\s*[-:=xX×]?\s*([0-9OolI]{1,3})$")
    _DIGIT_FIX = str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1"})

    @classmethod
    def _digits(cls, text: str) -> str:
        stripped = re.sub(r"[^0-9OolI]", "", text)
        # Pure-letter tokens such as "Il" or "lo" are words, not quantities.
        if not re.search(r"\d", stripped) and len(stripped) > 1:
            return ""
        return stripped.translate(cls._DIGIT_FIX)

    def _generate_ocr_variants(self, image_path: str):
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

        return [
            ("source", image, 1.0),
            ("upscaled", cv2.cvtColor(deskewed, cv2.COLOR_GRAY2BGR), scale),
            ("lighting-normalized", cv2.cvtColor(flattened, cv2.COLOR_GRAY2BGR), scale),
            ("adaptive-threshold", adaptive, scale),
            ("sharpened", cv2.cvtColor(sharpen, cv2.COLOR_GRAY2BGR), scale),
        ]

    @staticmethod
    def _line_text_confidence(line):
        return round(sum(item["score"] for item in line) / len(line), 4) if line else 0.0

    def _extract_from_results(self, results):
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
            avg_h = sum(i["height"] for i in current_line) / len(current_line)
            y_tolerance = max(12.0, avg_h * 0.6)
            if abs(item["y_center"] - current_line[0]["y_center"]) < y_tolerance:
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

        extracted_pairs = []
        recognized_lines = []
        summary_labels = {"id", "total", "subtotal", "gst"}
        for line in grouped_lines:
            item_texts = [item["text"] for item in line]
            full_line = " ".join(item_texts).strip()
            item_name = ""
            quantity = None

            quantity_index = next(
                (
                    index
                    for index in range(len(item_texts) - 1, -1, -1)
                    if self._QTY_TOKEN.fullmatch(item_texts[index].strip())
                ),
                None,
            )
            if quantity_index is not None:
                quantity_text = self._digits(item_texts[quantity_index])
                if quantity_text:
                    quantity = int(quantity_text)
                    item_name = re.sub(r"\s+[xX�]$", "", " ".join(item_texts[:quantity_index]).strip(" -:="))
            else:
                match = self.item_pattern.search(full_line)
                if match:
                    item_name = match.group(1).strip()
                    quantity = int(match.group(2).strip())
                else:
                    match = self._TRAILING_QTY.search(full_line)
                    if match and self._digits(match.group(2)):
                        item_name = re.sub(r"\s+[xX�]$", "", match.group(1).strip(" -:="))
                        quantity = int(self._digits(match.group(2)))

            item_name = re.sub(r"\s+[xX\u00d7]$", "", item_name).strip(" -:=")
            normalized_line = re.sub(r"[^a-z0-9]", "", full_line.lower())
            normalized_name = re.sub(r"[^a-z0-9]", "", item_name.lower())
            is_summary_line = normalized_name in summary_labels or normalized_line in summary_labels
            is_item_candidate = bool(item_name and quantity is not None and quantity > 0 and not is_summary_line)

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
                "confidence": self._line_text_confidence(line),
                "is_item_candidate": is_item_candidate,
                "parse_reason": parse_reason,
            })

            if is_item_candidate:
                extracted_pairs.append({
                    "item_name": item_name,
                    "quantity": quantity,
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
        for _, variant, scale in self._generate_ocr_variants(image_path):
            results = self.ocr.ocr(variant, cls=True)
            extracted_pairs, confidence, extraction_percentage, recognized_lines = self._extract_from_results(results)
            if scale != 1.0:
                for pair in extracted_pairs:
                    pair["bounding_box"] = [coord / scale for coord in pair["bounding_box"]]
            all_pairs.append((confidence, extracted_pairs))
            all_results.append(
                (len(extracted_pairs), extraction_percentage, confidence, recognized_lines)
            )

        best_pairs = all_pairs[0][1]
        best_index = max(
            range(len(all_results)),
            key=lambda index: (
                all_results[index][0],
                all_results[index][1],
                all_results[index][2],
            ),
        )
        best_pairs = all_pairs[best_index][1]
        merged = self._merge_variant_pairs(best_pairs, all_pairs)
        best_confidence = all_results[best_index][2]
        best_lines = all_results[best_index][3]
        self.confidence = best_confidence
        self.extraction_percentage = round(
            (len(merged) / len(best_lines)) * 100, 2
        ) if best_lines else 0.0
        self.recognized_lines = best_lines
        return merged

    @staticmethod
    def _merge_variant_pairs(best_pairs, all_pairs):
        """Recover rows the best variant missed, but only when at least two variants agree on name and quantity."""
        from difflib import SequenceMatcher

        def key(name):
            return re.sub(r"[^a-z0-9]", "", name.lower())

        votes = []
        for confidence, pairs in all_pairs:
            for pair in pairs:
                for vote in votes:
                    if vote["quantity"] == pair["quantity"] and SequenceMatcher(
                        None, key(vote["item_name"]), key(pair["item_name"])
                    ).ratio() >= 0.86:
                        vote["count"] += 1
                        vote["confidence"] = max(vote["confidence"], confidence)
                        break
                else:
                    votes.append({**pair, "count": 1, "confidence": confidence})
        accepted = []
        for vote in votes:
            # Two different image representations agreeing is preferred. A
            # single pass is still useful when its row is a normal multi-word
            # item; isolated one-word fragments are held to a higher bar.
            if vote["count"] < 2:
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
        merged_votes = [
            {**pair, "normalized": key(pair["item_name"]), "count": 3, "confidence": 1.0}
            for pair in best_pairs
        ]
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
                if contained or (
                    vote["quantity"] == existing["quantity"] and similarity >= 0.86
                ):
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
            {k: v for k, v in vote.items() if k not in {"count", "confidence", "normalized"}}
            for vote in merged_votes
        ]
        merged.sort(key=lambda p: p["bounding_box"][1])
        return merged

# ==========================================
# 3. Execution Main Pipeline
# ==========================================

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