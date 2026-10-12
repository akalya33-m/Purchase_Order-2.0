import os
from datetime import date
from pathlib import Path

import psycopg2
from dotenv import find_dotenv, load_dotenv
from psycopg2.extras import RealDictCursor

# 1. Define explicit target path for environment variables
ENV_PATH = Path(__file__).resolve().parent.parent / ".env"

if ENV_PATH.exists():
    load_dotenv(dotenv_path=ENV_PATH)
else:
    load_dotenv(find_dotenv())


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
    """Generates an incremental bill invoice ID."""
    cursor.execute("SELECT COUNT(*) + 1001 AS next_id FROM purchase_orders;")
    res = cursor.fetchone()
    return f"INV-{res['next_id']}"


def update_customer_metrics(cursor, customer_id, purchase_date):
    """Updates customer purchase history and classifies type (NEW vs OLD)."""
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


def commit_bill_and_deduct_stock(customer_id, items, existing_bill_num=None, edit_stage="PRE_BILLING"):
    """
    Validates inventory stock, calculates itemized totals and GST,
    records/edits purchase orders, adjusts godown stock, and logs audit edits.
    """
    conn = get_connection()
    cursor = conn.cursor()
    current_date = str(date.today())

    try:
        # Step 1: Pre-validate that all items exist and check current pricing/GST
        calculated_items = []
        subtotal, total_gst = 0.0, 0.0

        for item in items:
            c_item = item['item_name'].strip().lower()
            qty = int(item['quantity'])

            cursor.execute("SELECT price, gst_percentage, quantity FROM godown_stock WHERE LOWER(item) = LOWER(%s);", (c_item,))
            row = cursor.fetchone()
            if not row:
                raise ValueError(f"Item '{c_item}' does not exist in inventory stock.")

            if row['quantity'] < qty and not existing_bill_num:
                raise ValueError(f"Insufficient stock for item '{c_item}'. Available: {row['quantity']}, Requested: {qty}")

            price = float(row['price'])
            gst_pct = float(row['gst_percentage'])

            line_sub = price * qty
            line_gst = line_sub * (gst_pct / 100.0)
            line_tot = line_sub + line_gst

            subtotal += line_sub
            total_gst += line_gst

            calculated_items.append({
                "item_name": item['item_name'].strip(),
                "quantity": qty,
                "unit_price": price,
                "gst_percentage": gst_pct,
                "gst_amount": line_gst,
                "line_total": line_tot
            })

        grand_total = subtotal + total_gst

        # Step 2: Process Order (Existing Bill Edit vs New Bill Creation)
        if existing_bill_num:
            bill_number = existing_bill_num
            cursor.execute("SELECT item_name, quantity FROM purchase_order_items WHERE bill_number = %s;", (bill_number,))
            old_items = {row['item_name'].strip().lower(): (row['item_name'], row['quantity']) for row in cursor.fetchall()}
            new_items = {ci['item_name'].strip().lower(): (ci['item_name'], ci['quantity']) for ci in calculated_items}

            all_keys = set(old_items.keys()).union(set(new_items.keys()))

            # Adjust stock deltas & create audit log
            for key in all_keys:
                old_name, old_q = old_items.get(key, (new_items.get(key)[0], 0))
                new_name, new_q = new_items.get(key, (old_name, 0))
                delta = new_q - old_q  # positive if quantity increased

                if delta != 0:
                    item_display_name = new_name or old_name
                    cursor.execute("UPDATE godown_stock SET quantity = quantity - %s WHERE LOWER(item) = LOWER(%s);", (delta, key))
                    cursor.execute("""
                        INSERT INTO order_edit_history (bill_number, edit_stage, item_name, old_quantity, new_quantity, delta_stock)
                        VALUES (%s, %s, %s, %s, %s, %s);
                    """, (bill_number, edit_stage, item_display_name, old_q, new_q, delta))

            # Delete old line items and update order totals
            cursor.execute("DELETE FROM purchase_order_items WHERE bill_number = %s;", (bill_number,))
            cursor.execute("""
                UPDATE purchase_orders SET subtotal=%s, total_gst=%s, grand_total=%s, status='EDITED'
                WHERE bill_number=%s;
            """, (subtotal, total_gst, grand_total, bill_number))

        else:
            # First register/update customer profile metrics for foreign key compliance
            update_customer_metrics(cursor, customer_id, current_date)

            bill_number = generate_bill_number(cursor)

            # Deduct stock for new items
            for ci in calculated_items:
                cursor.execute("UPDATE godown_stock SET quantity = quantity - %s WHERE LOWER(item) = LOWER(%s);", (ci['quantity'], ci['item_name']))

            cursor.execute("""
                INSERT INTO purchase_orders (bill_number, customer_id, purchase_date, subtotal, total_gst, grand_total, status)
                VALUES (%s, %s, %s, %s, %s, %s, 'FINALIZED');
            """, (bill_number, customer_id, current_date, subtotal, total_gst, grand_total))

        # Step 3: Write new line items into database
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


















        