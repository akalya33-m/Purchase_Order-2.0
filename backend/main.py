import os
import tempfile
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv
from fastapi import FastAPI, UploadFile, File, HTTPException, Depends
from pydantic import BaseModel
from typing import List, Optional
from backend import ocr_engine
from backend.matching_service import HybridMatcher
from backend import smtp_service

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin123")
AUTHORIZED_PASSWORD = os.getenv("AUTHORIZED_PASSWORD", "worker123")
app = FastAPI(title="Stationery Inventory & Billing System API")
matcher = HybridMatcher()

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_NAME = os.getenv("DB_NAME", "paddle_OCR")
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASS = os.getenv("DB_PASSWORD") or os.getenv("DB_PASS", "postgres")
DB_PORT = os.getenv("DB_PORT", "5432")

def get_db():
    conn = psycopg2.connect(
        host=DB_HOST, database=DB_NAME, user=DB_USER, password=DB_PASS, port=DB_PORT,
        cursor_factory=RealDictCursor
    )
    try:
        yield conn
    finally:
        conn.close()

@app.on_event("startup")
def ensure_customer_address_schema():
    conn = psycopg2.connect(
        host=DB_HOST, database=DB_NAME, user=DB_USER, password=DB_PASS, port=DB_PORT,
        cursor_factory=RealDictCursor
    )
    try:
        cursor = conn.cursor()
        cursor.execute("ALTER TABLE customer_details ADD COLUMN IF NOT EXISTS address2 TEXT NOT NULL DEFAULT ''")
        conn.commit()
        cursor.close()
    finally:
        conn.close()

# Pydantic Schemas
class CustomerRegistrationRequest(BaseModel):
    is_new: bool
    name: Optional[str] = ""
    email: Optional[str] = ""
    address: Optional[str] = ""
    address2: Optional[str] = ""
    gst_number: Optional[str] = ""
    customer_id: Optional[str] = None

class AdminCustomerRegister(BaseModel):
    id: str
    name: str
    email: str
    address: Optional[str] = ""
    address2: Optional[str] = ""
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
    delivery_address: Optional[str] = None
    items: List[CartItem]
    edit_logs: List[PreBillingEditRequest] = []
class UpdateStockRequest(BaseModel):
    role: str = "admin"
    password: str
    item_id: int
    quantity: int
    gst_percentage: float
    price: float

class AddStockRequest(BaseModel):
    role: str = "admin"
    password: str
    item: str
    quantity: int
    price: float
    gst_percentage: float

class DeleteStockRequest(BaseModel):
    role: str = "admin"
    password: str
    item_id: int

class AdminAuthRequest(BaseModel):
    role: str = "admin"
    password: str

class CustomerProfileUpdateRequest(BaseModel):
    customer_id: str
    current_name: str
    name: Optional[str] = ""
    email: Optional[str] = ""
    address: Optional[str] = ""
    address2: Optional[str] = ""
    gst_number: Optional[str] = ""
# API Endpoints

def normalize_customer_value(value):
    return " ".join(str(value or "").split()).casefold()


def authorize_stock_operator(role: str, password: str):
    normalized_role = (role or "").strip().lower()
    if normalized_role not in {"admin", "authorized_person"}:
        raise HTTPException(status_code=400, detail="Invalid role. Use 'admin' or 'authorized_person'.")
    expected_password = ADMIN_PASSWORD if normalized_role == "admin" else AUTHORIZED_PASSWORD
    if password != expected_password:
        raise HTTPException(status_code=401, detail=f"Unauthorized: Invalid password for role '{normalized_role}'.")
    return normalized_role

@app.post("/admin/auth/verify")
def verify_admin_access(req: AdminAuthRequest):
    role = authorize_stock_operator(req.role, req.password)
    return {"status": "SUCCESS", "role": role}

@app.put("/admin/stock/update")
def update_stock_item(req: UpdateStockRequest, db=Depends(get_db)):
    authorize_stock_operator(req.role, req.password)
        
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
    authorize_stock_operator(req.role, req.password)
        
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


@app.delete("/admin/stock/delete")
def delete_stock_item(req: DeleteStockRequest, db=Depends(get_db)):
    authorize_stock_operator(req.role, req.password)
    cursor = db.cursor()
    try:
        cursor.execute("SELECT item FROM godown_stock WHERE id = %s", (req.item_id,))
        existing = cursor.fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Stock item not found.")
        cursor.execute("DELETE FROM godown_stock WHERE id = %s", (req.item_id,))
        db.commit()
        return {"status": "SUCCESS", "message": f"Deleted '{existing['item']}' from godown catalog."}
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))

    
@app.post("/customer/verify-or-register")
def verify_or_register_customer(req: CustomerRegistrationRequest, db=Depends(get_db)):
    cursor = db.cursor()
    
    if not req.is_new:
        if not req.customer_id or not req.name or not req.name.strip():
            raise HTTPException(status_code=400, detail="Customer ID and name are required for existing users.")
        
        cursor.execute("SELECT * FROM customer_details WHERE UPPER(TRIM(id)) = UPPER(%s)", (req.customer_id.strip(),))
        cust = cursor.fetchone()
        if not cust:
            raise HTTPException(status_code=404, detail="Customer ID not found. Please select 'New Customer'.")

        if normalize_customer_value(cust["name"]) != normalize_customer_value(req.name):
            raise HTTPException(status_code=403, detail="Customer ID and name do not match.")
            
        cursor.execute("SELECT customer_type, total_order_count FROM customer_purchase_counts WHERE customer_id = %s", (cust["id"],))
        stats = cursor.fetchone()
        return {"status": "SUCCESS", "is_new": False, "customer": cust, "stats": stats}

    customer_name = " ".join((req.name or "").split())
    customer_email = (req.email or "").strip()
    customer_addresses = [(req.address or "").strip(), (req.address2 or "").strip()]
    if not customer_name or not customer_email:
        raise HTTPException(status_code=400, detail="Name and email are required for new registration.")
    
    try:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtext('customer_profile_registration')::bigint)")
        cursor.execute(
            """SELECT * FROM customer_details
                             WHERE LOWER(REGEXP_REPLACE(TRIM(name), '[[:space:]]+', ' ', 'g')) = LOWER(%s)
                                 AND LOWER(TRIM(email)) = LOWER(%s)
               ORDER BY id LIMIT 1 FOR UPDATE""",
            (customer_name, customer_email),
        )
        existing_customer = cursor.fetchone()

        if existing_customer:
            addresses = [
                (existing_customer.get("address") or "").strip(),
                (existing_customer.get("address2") or "").strip(),
            ]
            added_address = False
            for customer_address in customer_addresses:
                if not customer_address or any(
                    normalize_customer_value(customer_address) == normalize_customer_value(address)
                    for address in addresses if address
                ):
                    continue
                if not addresses[0]:
                    addresses[0] = customer_address
                elif not addresses[1]:
                    addresses[1] = customer_address
                else:
                    raise HTTPException(status_code=409, detail="This customer already has two saved addresses.")
                added_address = True
            if added_address:
                cursor.execute(
                    "UPDATE customer_details SET address = %s, address2 = %s WHERE id = %s",
                    (addresses[0], addresses[1], existing_customer["id"]),
                )
            db.commit()
            cursor.execute("SELECT * FROM customer_details WHERE id = %s", (existing_customer["id"],))
            existing_customer = cursor.fetchone()
            message = (
                f"Address saved to existing customer ID {existing_customer['id']}."
                if added_address
                else f"Existing customer profile found. Customer ID: {existing_customer['id']}."
            )
            return {"status": "SUCCESS", "is_new": False, "message": message, "customer": existing_customer}

        cursor.execute(
            """SELECT COALESCE(MAX((regexp_match(id, '^CUST-([0-9]+)$'))[1]::INTEGER), 1000) + 1 AS next_num
               FROM customer_details WHERE id ~ '^CUST-[0-9]+$'"""
        )
        auto_id = f"CUST-{cursor.fetchone()['next_num']}"
        cursor.execute(
            """INSERT INTO customer_details (id, name, email, address, address2, gst_number)
               VALUES (%s, %s, %s, %s, %s, %s)""",
                (auto_id, customer_name, customer_email, customer_addresses[0], customer_addresses[1], req.gst_number),
        )
        cursor.execute(
            """INSERT INTO customer_purchase_counts
               (customer_id, total_order_count, customer_type, first_purchase_date)
               VALUES (%s, 0, 'NEW', CURRENT_DATE)""",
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
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))


@app.put("/customer/update-profile")
def update_customer_profile(req: CustomerProfileUpdateRequest, db=Depends(get_db)):
    if not req.customer_id or not req.current_name:
        raise HTTPException(status_code=400, detail="Customer ID and current name are required.")

    cursor = db.cursor()
    try:
        cursor.execute("SELECT * FROM customer_details WHERE UPPER(TRIM(id)) = UPPER(%s) FOR UPDATE", (req.customer_id.strip(),))
        customer = cursor.fetchone()
        if not customer:
            raise HTTPException(status_code=404, detail="Customer ID not found.")
        if normalize_customer_value(customer["name"]) != normalize_customer_value(req.current_name):
            raise HTTPException(status_code=403, detail="Customer ID and current name do not match.")

        next_name = " ".join((req.name or customer["name"] or "").split())
        next_email = (req.email or customer["email"] or "").strip()
        if not next_name or not next_email:
            raise HTTPException(status_code=400, detail="Name and email cannot be empty.")

        cursor.execute(
            """UPDATE customer_details
               SET name = %s, email = %s, address = %s, address2 = %s, gst_number = %s
               WHERE id = %s""",
            (
                next_name,
                next_email,
                (req.address if req.address is not None else customer.get("address")) or "",
                (req.address2 if req.address2 is not None else customer.get("address2")) or "",
                (req.gst_number if req.gst_number is not None else customer.get("gst_number")) or "",
                customer["id"],
            ),
        )
        db.commit()
        cursor.execute("SELECT * FROM customer_details WHERE id = %s", (customer["id"],))
        updated = cursor.fetchone()
        return {"status": "SUCCESS", "message": "Profile updated successfully.", "customer": updated}
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/admin/customer/register")
def register_customer(cust: AdminCustomerRegister, db=Depends(get_db)):
    cursor = db.cursor()
    try:
        cursor.execute("SELECT * FROM customer_details WHERE UPPER(TRIM(id)) = UPPER(%s) FOR UPDATE", (cust.id.strip(),))
        existing_customer = cursor.fetchone()
        if existing_customer:
            if (normalize_customer_value(existing_customer["name"]) != normalize_customer_value(cust.name)
                    or normalize_customer_value(existing_customer["email"]) != normalize_customer_value(cust.email)):
                raise HTTPException(status_code=409, detail="An existing customer ID cannot be changed to a different name or email. Use a new customer ID.")
            cursor.execute(
                "UPDATE customer_details SET address = %s, address2 = %s, gst_number = %s WHERE id = %s",
                (cust.address, cust.address2, cust.gst_number, existing_customer["id"]),
            )
        else:
            cursor.execute(
                """INSERT INTO customer_details (id, name, email, address, address2, gst_number)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (cust.id.strip(), cust.name.strip(), cust.email.strip(), cust.address, cust.address2, cust.gst_number),
            )
        cursor.execute(
            """INSERT INTO customer_purchase_counts
               (customer_id, total_order_count, customer_type, first_purchase_date)
               VALUES (%s, 0, 'NEW', CURRENT_DATE)
               ON CONFLICT DO NOTHING""",
            (cust.id.strip(),)
        )
        db.commit()
        return {"status": "SUCCESS", "message": f"Customer {cust.id.strip()} registered successfully!"}
    except HTTPException:
        db.rollback()
        raise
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
    if file.content_type and not file.content_type.startswith("image/"):
        raise HTTPException(status_code=415, detail="Only image uploads are supported.")

    contents = await file.read()
    if not contents:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as temp_file:
            temp_file.write(contents)
            temp_path = temp_file.name

        ocr_processor = ocr_engine.InvoiceOCREngine()
        extracted_raw = ocr_processor.extract_items_from_image(temp_path)
        recognized_lines = ocr_processor.recognized_lines
        unparsed_lines = [
            {
                "line_index": index,
                "text": line["text"],
                "parser_reason": line.get("parse_reason"),
            }
            for index, line in enumerate(recognized_lines)
            if not line.get("is_item_candidate")
        ]
        if unparsed_lines:
            try:
                groq_explanations = matcher.llm_client.explain_unparsed_lines(unparsed_lines)
                for line in unparsed_lines:
                    recognized_lines[line["line_index"]]["groq_reasoning"] = groq_explanations[line["line_index"]]
                    recognized_lines[line["line_index"]]["groq_status"] = "received"
            except RuntimeError as exc:
                for line in unparsed_lines:
                    recognized_lines[line["line_index"]]["groq_status"] = "failed"
                    recognized_lines[line["line_index"]]["groq_error"] = str(exc)

        surrounding_items = [str(item["item_name"]) for item in extracted_raw]
        processed_items = []
        requested_by_item = {}

        for item in extracted_raw:
            result = matcher.match_item(
                db,
                str(item["item_name"]),
                int(item["quantity"]),
                surrounding_items,
                item.get("bounding_box"),
            )
            result_data = result.model_dump(mode="json", exclude_none=True)
            if result.status == "MATCHED":
                # Several slip lines can request the same godown item; check the running total, not each line alone.
                total_requested = requested_by_item.get(result.godown_item_id, 0) + result.requested_qty
                requested_by_item[result.godown_item_id] = total_requested
                if result.available_qty <= 0:
                    result_data["status"] = "UNRESOLVED"
                    result_data["reason"] = f"'{result.godown_item}' is out of stock in the godown."
                elif total_requested > result.available_qty:
                    result_data["status"] = "UNRESOLVED"
                    result_data["reason"] = (
                        f"Insufficient stock (Available: {result.available_qty}, "
                        f"Requested across slip: {total_requested})"
                    )
            processed_items.append(result_data)

        cursor = db.cursor()
        cursor.execute(
            "SELECT id, item, quantity, price, gst_percentage "
            "FROM godown_stock WHERE quantity > 0 ORDER BY item ASC"
        )
        return {
            "extracted_items": processed_items,
            "recognized_lines": recognized_lines,
            "extraction_percentage": ocr_processor.extraction_percentage,
            "ocr_confidence": ocr_processor.confidence,
            "available_godown_catalog": cursor.fetchall(),
        }
    except HTTPException:
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"OCR scan failed: {exc}")
    finally:
        if temp_path:
            try:
                os.unlink(temp_path)
            except OSError:
                pass

@app.post("/order/finalize")
def finalize_order(req: FinalizeOrderRequest, db=Depends(get_db)):
    cursor = db.cursor()
    try:
        cursor.execute(
            "SELECT email, name, gst_number, address, address2 FROM customer_details WHERE id = %s",
            (req.customer_id,),
        )
        cust_info = cursor.fetchone()
        if not cust_info:
            raise HTTPException(status_code=404, detail="Customer ID not found.")
        saved_addresses = [
            address.strip() for address in (cust_info.get("address"), cust_info.get("address2"))
            if address and address.strip()
        ]
        delivery_address = req.delivery_address.strip() if req.delivery_address is not None else (saved_addresses[0] if saved_addresses else "")
        if req.delivery_address is not None:
            address_is_saved = any(
                normalize_customer_value(delivery_address) == normalize_customer_value(address)
                for address in saved_addresses
            )
            if (saved_addresses and not address_is_saved) or (not saved_addresses and delivery_address):
                raise HTTPException(status_code=400, detail="Choose one of this customer's saved addresses.")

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

        db.commit()

        email_sent = False
        if cust_info and cust_info['email']:
            invoice_items = [
                {
                    "item_name": item.item_name,
                    "quantity": item.quantity,
                    "unit_price": item.unit_price,
                    "line_total": item.quantity * item.unit_price * (1 + item.gst_percentage / 100),
                }
                for item in req.items
            ]
            email_sent = smtp_service.send_invoice_email(
                recipient_email=cust_info['email'],
                customer_name=cust_info['name'],
                bill_number=bill_num,
                items=invoice_items,
                subtotal=subtotal,
                total_gst=total_gst,
                grand_total=grand_total,
                customer_id=req.customer_id,
                gst_number=cust_info['gst_number'],
                address=delivery_address,
            )

        return {"status": "SUCCESS", "bill_number": bill_num, "grand_total": grand_total,
                "email_sent": email_sent}

    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/admin/audit-logs")
def get_audit_logs(db=Depends(get_db)):
    cursor = db.cursor()
    cursor.execute("SELECT * FROM order_edit_history ORDER BY edited_at DESC")
    return cursor.fetchall()