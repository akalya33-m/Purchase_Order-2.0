import json
import os
from pathlib import Path
from datetime import datetime

import psycopg2
from dotenv import find_dotenv, load_dotenv
from psycopg2.extras import RealDictCursor

ENV_PATH = Path(__file__).resolve().parent / "backend" / ".env"
if ENV_PATH.exists():
    load_dotenv(dotenv_path=ENV_PATH)
else:
    load_dotenv(find_dotenv())


def get_connection():
    db_pass = os.getenv("DB_PASS") or os.getenv("DB_PASSS") or os.getenv("DB_PASSWORD") or ""
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        database=os.getenv("DB_NAME", "paddle_OCR"),
        user=os.getenv("DB_USER", "postgres"),
        password=db_pass,
        port=os.getenv("DB_PORT", "5432"),
        cursor_factory=RealDictCursor,
    )


def verify_or_register_customer(cust_id, cust_name, user_choice, gst_no="", address="", email=""):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        user_choice = str(user_choice or "").strip()
        cust_id = (cust_id or "").strip()
        cust_name = (cust_name or "").strip()

        if user_choice == "1":
            if not cust_id:
                return False, {}, "Customer ID is required."
            cursor.execute("SELECT * FROM customer_details WHERE id = %s", (cust_id,))
            row = cursor.fetchone()
            if row is None:
                return False, {}, "Customer ID not found. Please select New Customer."
            customer_info = {
                "id": row["id"],
                "name": row["name"],
                "email": row["email"],
                "gst_number": row.get("gst_number", ""),
                "address": row.get("address", ""),
            }
            return True, customer_info, "Existing customer verified successfully."

        if not cust_name:
            return False, {}, "Customer name is required for registration."

        cursor.execute("SELECT COUNT(*) AS count FROM customer_details")
        count = cursor.fetchone()["count"] or 0
        auto_id = f"CUST-{count + 1001}"

        cursor.execute(
            """
            INSERT INTO customer_details (id, name, email, address, gst_number)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (auto_id, cust_name, email or "", address or "", gst_no or ""),
        )
        conn.commit()

        customer_info = {
            "id": auto_id,
            "name": cust_name,
            "email": email or "",
            "gst_number": gst_no or "",
            "address": address or "",
        }
        return True, customer_info, f"New customer registered successfully with ID {auto_id}."
    except Exception as exc:
        conn.rollback()
        return False, {}, str(exc)
    finally:
        cursor.close()
        conn.close()


def process_inventory_and_generate_json(customer_info, extracted_pairs):
    if not customer_info:
        return None

    items = []
    for item_name, quantity in extracted_pairs:
        items.append({
            "item_name": item_name,
            "quantity": int(quantity),
        })

    payload = {
        "customer": customer_info,
        "items": items,
        "generated_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
    }
    return json.dumps(payload, indent=2)
