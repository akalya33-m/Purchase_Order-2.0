import os
import re
from pathlib import Path
import cv2
import psycopg2
from psycopg2.extras import RealDictCursor
from datetime import date
from collections import defaultdict
from dotenv import find_dotenv, load_dotenv
from paddleocr import PaddleOCR

try:
    from .preprocessing import prepare_ocr_variants
except ImportError:
    from preprocessing import prepare_ocr_variants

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
        """Initializes PaddleOCR engine instance."""
        self.ocr = PaddleOCR(
            lang="en",
            use_angle_cls=True,
            show_log=False
        )
        self.extraction_percentage = 0.0
        self.confidence = 0.0
        self.recognized_lines = []
        # Matches: "Item Name - 2", "Item Name: 5", "Item Name 10"
        self.item_pattern = re.compile(r"([A-Za-z0-9\s]+?)\s*[-→:=]?\s*(\d+)$")

    def _extract_from_results(self, results):
        extracted_boxes = []

        if not results or not results[0]:
            return [], 0.0, 0.0, []

        for line in results[0]:
            box, (text, score) = line
            # box points: [[x1,y1], [x2,y2], [x3,y3], [x4,y4]]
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

        # Sort top-to-bottom
        extracted_boxes.sort(key=lambda x: x["y_center"])

        # Dynamic Line Grouping
        grouped_lines = []
        current_line = []

        for item in extracted_boxes:
            if not current_line:
                current_line.append(item)
            else:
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

        self.confidence = round(
            sum(item["score"] for item in extracted_boxes) / len(extracted_boxes),
            4,
        ) if extracted_boxes else 0.0

        # Regex Extraction
        extracted_pairs = []
        recognized_lines = []
        for line in grouped_lines:
            item_texts = [item["text"] for item in line]
            full_line = " ".join(item_texts)
            item_name = ""
            quantity = None

            # Quantity is often in its own box; parse it independently when possible.
            quantity_index = next(
                (
                    index
                    for index in range(len(item_texts) - 1, -1, -1)
                    if re.fullmatch(r"\d+", item_texts[index])
                ),
                None,
            )
            if quantity_index is not None:
                item_name = " ".join(item_texts[:quantity_index]).strip()
                quantity = int(item_texts[quantity_index])
            else:
                match = self.item_pattern.search(full_line)
                if match:
                    item_name = match.group(1).strip()
                    quantity = int(match.group(2).strip())

            is_item_candidate = (
                item_name
                and quantity is not None
                and item_name.lower() not in ["id", "total", "subtotal", "gst"]
            )
            recognized_lines.append({
                "text": full_line,
                "confidence": round(
                    sum(item["score"] for item in line) / len(line),
                    4,
                ),
                "is_item_candidate": bool(is_item_candidate),
            })

            if (
                is_item_candidate
            ):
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
            (len(extracted_pairs) / len(grouped_lines)) * 100,
            2,
        ) if grouped_lines else 0.0
        return extracted_pairs, self.confidence, extraction_percentage, recognized_lines

    def extract_items_from_image(self, image_path: str):
        """Scan an image and retry with preprocessing when OCR results are weak."""
        if not os.path.exists(image_path):
            raise FileNotFoundError(f"Image not found at {image_path}")

        image_variants = [("original", image_path)]
        image_variants.extend(prepare_ocr_variants(image_path))

        best_result = ([], 0.0, 0.0, [])
        best_quality = (-1, -1.0)
        for variant_name, image in image_variants:
            results = self.ocr.ocr(image, cls=True)
            extracted_pairs, confidence, extraction_percentage, recognized_lines = (
                self._extract_from_results(results)
            )
            quality = (len(extracted_pairs), confidence)
            if quality > best_quality:
                best_result = (
                    extracted_pairs,
                    confidence,
                    extraction_percentage,
                    recognized_lines,
                )
                best_quality = quality

        self.confidence = best_result[1]
        self.extraction_percentage = best_result[2]
        self.recognized_lines = best_result[3]
        return best_result[0]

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