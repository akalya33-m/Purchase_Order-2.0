import os
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import find_dotenv, load_dotenv
from fastapi import FastAPI, UploadFile, File, HTTPException, Depends
from pydantic import BaseModel
from typing import List, Optional
from pathlib import Path
from backend import smtp_service

ENV_PATH = Path(__file__).resolve().parent / ".env"

if ENV_PATH.exists():
    load_dotenv(dotenv_path=ENV_PATH)
else:
    load_dotenv(find_dotenv())

app = FastAPI(title="Stationery Inventory & Billing System API")

DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
DB_NAME = os.getenv("DB_NAME", "paddle_OCR")
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASS = os.getenv("DB_PASS") or os.getenv("DB_PASSS") or os.getenv("DB_PASSWORD") or ""
DB_PORT = os.getenv("DB_PORT", "5432")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")
def get_db():
    conn = psycopg2.connect(
        host=DB_HOST, database=DB_NAME, user=DB_USER, password=DB_PASS, port=DB_PORT,
        cursor_factory=RealDictCursor
    )
    try:
        yield conn
    finally:
        conn.close()

# Pydantic Schemas
class CustomerRegistrationRequest(BaseModel):
    is_new: bool
    name: Optional[str] = ""
    email: Optional[str] = ""
    address: Optional[str] = ""
    gst_number: Optional[str] = ""
    customer_id: Optional[str] = None

class AdminCustomerRegister(BaseModel):
    id: str
    name: str
    email: str
    address: Optional[str] = ""
    gst_number: Optional[str] = ""

class CartItem(BaseModel):
    item_name: str
    quantity: int
    unit_price: float
    gst_percentage: float

class PreBillingEditRequest(BaseModel):
    bill_number: Optional[str] = "PRE-DRAFT"
    edit_stage: str  # 'PRE_BILLING' or 'POST_BILLING'
    item_name: str
    old_quantity: int
    new_quantity: int

class FinalizeOrderRequest(BaseModel):
    customer_id: str
    items: List[CartItem]
    edit_logs: List[PreBillingEditRequest] = []


class UpdateStockRequest(BaseModel):
    password: str
    item_id: int
    quantity: int
    gst_percentage: float
    price: float

class AddStockRequest(BaseModel):
    password: str
    item: str
    quantity: int
    price: float
    gst_percentage: float

@app.put("/admin/stock/update")
def update_stock_item(req: UpdateStockRequest, db=Depends(get_db)):
    if req.password != ADMIN_PASSWORD:
        raise HTTPException(status_code=401, detail="Unauthorized: Invalid Admin Password.")
        
    cursor = db.cursor()
    try:
        cursor.execute(
            """UPDATE godown_stock 
               SET quantity = %s, gst_percentage = %s, price = %s 
               WHERE id = %s""",
            (req.quantity, req.gst_percentage, req.price, req.item_id)
        )
        db.commit()
        return {"status": "SUCCESS", "message": "Stock updated successfully!"}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/admin/stock/add")
def add_new_stock_item(req: AddStockRequest, db=Depends(get_db)):
    if req.password != ADMIN_PASSWORD:
        raise HTTPException(status_code=401, detail="Unauthorized: Invalid Admin Password.")
        
    cursor = db.cursor()
    try:
        cursor.execute(
            """INSERT INTO godown_stock (item, quantity, price, gst_percentage) 
               VALUES (%s, %s, %s, %s)""",
            (req.item, req.quantity, req.price, req.gst_percentage)
        )
        db.commit()
        return {"status": "SUCCESS", "message": f"Added '{req.item}' to godown catalog!"}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))
# API Endpoints
@app.post("/customer/verify-or-register")
def verify_or_register_customer(req: CustomerRegistrationRequest, db=Depends(get_db)):
    cursor = db.cursor()
    req.customer_id = (req.customer_id or "").strip().upper()

    if not req.is_new:
        if not req.customer_id:
            raise HTTPException(status_code=400, detail="Customer ID is required for existing users.")

        cursor.execute("SELECT * FROM customer_details WHERE UPPER(id) = UPPER(%s)", (req.customer_id,))
        cust = cursor.fetchone()
        if not cust:
            raise HTTPException(status_code=404, detail="Customer ID not found. Please select 'New Customer'.")

        cursor.execute("SELECT customer_type, total_order_count FROM customer_purchase_counts WHERE UPPER(customer_id) = UPPER(%s)", (req.customer_id,))
        stats = cursor.fetchone()
        return {"status": "SUCCESS", "is_new": False, "customer": cust, "stats": stats}

    if not req.name or not req.email:
        raise HTTPException(status_code=400, detail="Name and email are required for new registration.")

    cursor.execute("SELECT COUNT(*) as count FROM customer_details")
    next_num = cursor.fetchone()['count'] + 1001
    auto_id = f"CUST-{next_num}"
    
    try:
        cursor.execute(
            """INSERT INTO customer_details (id, name, email, address, gst_number) 
               VALUES (%s, %s, %s, %s, %s)""",
            (auto_id, req.name, req.email, req.address, req.gst_number)
        )
        cursor.execute(
            "INSERT INTO customer_purchase_counts (customer_id, total_order_count, customer_type) VALUES (%s, 0, 'NEW')",
            (auto_id,)
        )
        db.commit()
        
        cursor.execute("SELECT * FROM customer_details WHERE id = %s", (auto_id,))
        new_cust = cursor.fetchone()
        
        return {
            "status": "SUCCESS",
            "is_new": True,
            "message": f"Welcome! Your Auto-Generated ID is {auto_id}.",
            "customer": new_cust
        }
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/admin/customer/register")
def register_customer(cust: AdminCustomerRegister, db=Depends(get_db)):
    cursor = db.cursor()
    try:
        cursor.execute(
            """INSERT INTO customer_details (id, name, email, address, gst_number) 
               VALUES (%s, %s, %s, %s, %s) ON CONFLICT (id) DO UPDATE 
               SET name=EXCLUDED.name, email=EXCLUDED.email, address=EXCLUDED.address, gst_number=EXCLUDED.gst_number""",
            (cust.id, cust.name, cust.email, cust.address, cust.gst_number)
        )
        cursor.execute(
            "INSERT INTO customer_purchase_counts (customer_id, total_order_count, customer_type) VALUES (%s, 0, 'NEW') ON CONFLICT DO NOTHING",
            (cust.id,)
        )
        db.commit()
        return {"status": "SUCCESS", "message": f"Customer {cust.id} registered successfully!"}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/admin/stock")
def get_godown_stock(db=Depends(get_db)):
    cursor = db.cursor()
    cursor.execute("SELECT * FROM godown_stock ORDER BY item ASC")
    return cursor.fetchall()

@app.post("/ocr/scan")
async def ocr_scan_and_match(file: UploadFile = File(...), db=Depends(get_db)):
    cursor = db.cursor()
    cursor.execute("SELECT * FROM godown_stock")
    available_stock = {row['item'].lower(): row for row in cursor.fetchall()}
    
    extracted_raw = [
        {"raw_name": "Classmate Notebook", "qty": 5},
        {"raw_name": "Gel Pen Blue", "qty": 20},
        {"raw_name": "Pencil HB TypoErr", "qty": 50}
    ]
    
    processed_items = []
    for item in extracted_raw:
        matched = available_stock.get(item["raw_name"].lower())
        if matched and matched["quantity"] >= item["qty"]:
            processed_items.append({
                "status": "MATCHED",
                "extracted_name": item["raw_name"],
                "godown_item": matched["item"],
                "requested_qty": item["qty"],
                "available_qty": matched["quantity"],
                "unit_price": float(matched["price"]),
                "gst_percentage": float(matched["gst_percentage"])
            })
        else:
            processed_items.append({
                "status": "UNRESOLVED",
                "extracted_name": item["raw_name"],
                "requested_qty": item["qty"],
                "available_qty": matched["quantity"] if matched else 0,
                "reason": "Out of stock or item name typo" if matched else "Item not found in godown catalog"
            })
            
    cursor.execute("SELECT item, quantity, price, gst_percentage FROM godown_stock WHERE quantity > 0")
    recommendations = cursor.fetchall()
    
    return {
        "extracted_items": processed_items,
        "available_godown_catalog": recommendations
    }

@app.post("/order/finalize")
def finalize_order(req: FinalizeOrderRequest, db=Depends(get_db)):
    cursor = db.cursor()
    try:
        subtotal = sum(i.quantity * i.unit_price for i in req.items)
        total_gst = sum((i.quantity * i.unit_price * i.gst_percentage) / 100 for i in req.items)
        grand_total = subtotal + total_gst

        cursor.execute("SELECT COUNT(*) as count FROM purchase_orders")
        bill_num = f"INV-{cursor.fetchone()['count'] + 1001}"

        cursor.execute(
            """INSERT INTO purchase_orders (bill_number, customer_id, purchase_date, subtotal, total_gst, grand_total, status)
               VALUES (%s, %s, CURRENT_DATE, %s, %s, %s, 'FINALIZED')""",
            (bill_num, req.customer_id, subtotal, total_gst, grand_total)
        )

        for item in req.items:
            gst_amt = (item.quantity * item.unit_price * item.gst_percentage) / 100
            line_tot = (item.quantity * item.unit_price) + gst_amt
            
            cursor.execute(
                """INSERT INTO purchase_order_items (bill_number, item_name, quantity, unit_price, gst_percentage, gst_amount, line_total)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                (bill_num, item.item_name, item.quantity, item.unit_price, item.gst_percentage, gst_amt, line_tot)
            )
            cursor.execute("UPDATE godown_stock SET quantity = quantity - %s WHERE item = %s", (item.quantity, item.item_name))

        for edit in req.edit_logs:
            delta = edit.old_quantity - edit.new_quantity
            cursor.execute(
                """INSERT INTO order_edit_history (bill_number, edit_stage, item_name, old_quantity, new_quantity, delta_stock)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (bill_num, edit.edit_stage, edit.item_name, edit.old_quantity, edit.new_quantity, delta)
            )

        cursor.execute(
            """UPDATE customer_purchase_counts 
               SET total_order_count = total_order_count + 1,
                   customer_type = CASE WHEN total_order_count + 1 > 2 THEN 'OLD' ELSE 'NEW' END,
                   last_purchase_date = CURRENT_DATE
               WHERE customer_id = %s""",
            (req.customer_id,)
        )

        cursor.execute("SELECT email, name FROM customer_details WHERE id = %s", (req.customer_id,))
        cust_info = cursor.fetchone()

        db.commit()

        if cust_info and cust_info['email']:
            smtp_service.send_invoice_email(
                recipient_email=cust_info['email'],
                customer_name=cust_info['name'],
                bill_number=bill_num,
                grand_total=grand_total
            )

        return {"status": "SUCCESS", "bill_number": bill_num, "grand_total": grand_total}

    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/admin/audit-logs")
def get_audit_logs(db=Depends(get_db)):
    cursor = db.cursor()
    cursor.execute("SELECT * FROM order_edit_history ORDER BY edited_at DESC")
    return cursor.fetchall()