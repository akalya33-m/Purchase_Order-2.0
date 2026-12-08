"""FastAPI routes for customer orders, inventory administration, and reporting."""

import os
import tempfile
from datetime import date
from typing import List, Literal, Optional
from uuid import UUID
from dotenv import load_dotenv
from fastapi import FastAPI, UploadFile, File, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from backend import ocr_engine
from backend.admin_auth import (
    ACCESS_TOKEN_TTL_SECONDS,
    authenticate_operator,
    issue_access_token,
    require_stock_operator,
)
from backend.database import connect_database
from backend.image_validation import validate_image_upload
from backend.matching_service import HybridMatcher
from backend import smtp_service
from backend.supplier_bill_routes import create_supplier_bill_router

# Local development reads backend/.env; hosted deployments inject these settings.
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
OWNER_EMAIL = os.getenv("OWNER_EMAIL", "").strip()
LOW_STOCK_THRESHOLD = 5
FRONTEND_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "FRONTEND_ORIGINS",
        "http://localhost:5173,http://localhost:5174",
    ).split(",")
    if origin.strip()
]
app = FastAPI(title="Stationery Inventory & Billing System API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=FRONTEND_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

matcher = HybridMatcher()

def get_db():
    """Provide one request-scoped database connection and always close it."""
    conn = connect_database()
    try:
        yield conn
    finally:
        conn.close()

# Request schemas validate API payloads before route handlers touch the database.
class CustomerRegistrationRequest(BaseModel):
    is_new: bool
    name: Optional[str] = Field(default="", max_length=200)
    email: Optional[str] = Field(default="", max_length=320)
    address: Optional[str] = Field(default="", max_length=500)
    address2: Optional[str] = Field(default="", max_length=500)
    gst_number: Optional[str] = Field(default="", max_length=30)
    customer_id: Optional[str] = Field(default=None, max_length=100)

class AdminCustomerRegister(BaseModel):
    id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=1, max_length=320)
    address: Optional[str] = Field(default="", max_length=500)
    address2: Optional[str] = Field(default="", max_length=500)
    gst_number: Optional[str] = Field(default="", max_length=30)

class CartItem(BaseModel):
    item_name: str = Field(min_length=1, max_length=200)
    quantity: int = Field(ge=1, le=1_000_000)
    unit_price: float = Field(ge=0, allow_inf_nan=False)
    gst_percentage: float = Field(ge=0, le=100, allow_inf_nan=False)

class PreBillingEditRequest(BaseModel):
    bill_number: Optional[str] = Field(default="PRE-DRAFT", max_length=100)
    edit_stage: Literal["PRE_BILLING", "POST_BILLING"]
    item_name: str = Field(min_length=1, max_length=200)
    old_quantity: int = Field(ge=0, le=1_000_000)
    new_quantity: int = Field(ge=0, le=1_000_000)

class FinalizeOrderRequest(BaseModel):
    customer_id: str = Field(min_length=1, max_length=100)
    delivery_address: Optional[str] = Field(default=None, max_length=500)
    items: List[CartItem] = Field(min_length=1, max_length=500)
    edit_logs: List[PreBillingEditRequest] = Field(default_factory=list, max_length=1000)
    session_id: Optional[UUID] = None
    order_mode: Optional[Literal["ocr", "manual"]] = None

class OrderActivityRequest(BaseModel):
    session_id: UUID
    event_type: Literal[
        "session_started",
        "order_mode_selected",
        "item_searched",
        "item_requested",
        "item_added",
        "item_quantity_changed",
        "item_removed",
        "item_unavailable",
        "item_unmatched",
        "item_skipped",
        "checkout_started",
    ]
    customer_id: Optional[str] = Field(default=None, max_length=100)
    item_name: Optional[str] = Field(default=None, max_length=200)
    quantity: Optional[int] = Field(default=None, ge=0, le=1000000)
    previous_quantity: Optional[int] = Field(default=None, ge=0, le=1000000)
    channel: Optional[Literal["ocr", "manual"]] = None

class UpdateStockRequest(BaseModel):
    item_id: int = Field(gt=0)
    quantity: int = Field(ge=0, le=1_000_000)
    gst_percentage: float = Field(ge=0, le=100, allow_inf_nan=False)
    price: float = Field(ge=0, allow_inf_nan=False)

class AddStockRequest(BaseModel):
    item: str = Field(min_length=1, max_length=200)
    quantity: int = Field(ge=0, le=1_000_000)
    price: float = Field(ge=0, allow_inf_nan=False)
    gst_percentage: float = Field(ge=0, le=100, allow_inf_nan=False)

class DeleteStockRequest(BaseModel):
    item_id: int = Field(gt=0)

class AdminAuthRequest(BaseModel):
    role: Literal["admin", "authorized_person"]
    password: str = Field(min_length=1, max_length=256)

class CustomerProfileUpdateRequest(BaseModel):
    customer_id: str = Field(min_length=1, max_length=100)
    current_name: str = Field(min_length=1, max_length=200)
    name: Optional[str] = Field(default="", max_length=200)
    email: Optional[str] = Field(default="", max_length=320)
    address: Optional[str] = Field(default="", max_length=500)
    address2: Optional[str] = Field(default="", max_length=500)
    gst_number: Optional[str] = Field(default="", max_length=30)
# Shared helpers for customer identity checks, low-stock alerts, and admin authorization.

def normalize_customer_value(value):
    return " ".join(str(value or "").split()).casefold()


def _fetch_low_stock_items(cursor):
    cursor.execute(
        """SELECT item, quantity
           FROM godown_stock
           WHERE quantity <= %s
           ORDER BY item ASC""",
        (LOW_STOCK_THRESHOLD,),
    )
    return cursor.fetchall()


def _send_low_stock_alert(items):
    if not OWNER_EMAIL or not items:
        return False
    return smtp_service.send_low_stock_email(
        recipient_email=OWNER_EMAIL,
        items=[
            {"item_name": item["item"], "remaining_quantity": item["quantity"]}
            for item in items
        ],
    )


app.include_router(create_supplier_bill_router(get_db, require_stock_operator))


# Admin access and inventory endpoints are protected before exposing or changing stock.
@app.post("/admin/auth/verify")
def verify_admin_access(req: AdminAuthRequest):
    role = authenticate_operator(req.role, req.password)
    token = issue_access_token(role)
    return {
        "status": "SUCCESS",
        "role": role,
        "access_token": token,
        "token_type": "bearer",
        "expires_in": ACCESS_TOKEN_TTL_SECONDS,
    }

@app.put("/admin/stock/update", dependencies=[Depends(require_stock_operator)])
def update_stock_item(
    req: UpdateStockRequest,
    db=Depends(get_db),
):
        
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

@app.post("/admin/stock/add", dependencies=[Depends(require_stock_operator)])
def add_new_stock_item(
    req: AddStockRequest,
    db=Depends(get_db),
):
        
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

@app.delete("/admin/stock/delete", dependencies=[Depends(require_stock_operator)])
def delete_stock_item(
    req: DeleteStockRequest,
    db=Depends(get_db),
):
    cursor = db.cursor()
    try:
        cursor.execute(
            "DELETE FROM godown_stock WHERE id = %s RETURNING item",
            (req.item_id,),
        )
        deleted_item = cursor.fetchone()
        if not deleted_item:
            db.rollback()
            raise HTTPException(status_code=404, detail="Stock item not found.")
        db.commit()
        return {
            "status": "SUCCESS",
            "message": f"Deleted '{deleted_item['item']}' and its godown stock.",
        }
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))

    
# Customer self-service keeps registration, identity verification, and profile
# updates in the same flow so bills can be tied to a known customer record.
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

# Admin customer registration and stock catalog reads support the management panel;
# the public catalog intentionally returns no purchase-cost information.
@app.post("/admin/customer/register", dependencies=[Depends(require_stock_operator)])
def register_customer(
    cust: AdminCustomerRegister,
    db=Depends(get_db),
):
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

@app.get("/catalog/stock")
def get_public_stock_catalog(db=Depends(get_db)):
    cursor = db.cursor()
    cursor.execute(
        "SELECT id, item, quantity, price, gst_percentage FROM godown_stock ORDER BY item ASC"
    )
    return cursor.fetchall()


@app.get("/admin/stock", dependencies=[Depends(require_stock_operator)])
def get_godown_stock(
    db=Depends(get_db),
):
    cursor = db.cursor()
    cursor.execute("SELECT * FROM godown_stock ORDER BY item ASC")
    return cursor.fetchall()

# OCR scan parses the uploaded slip, matches candidates, and returns both
# confident results and uncertain rows for the customer's manual review.
@app.post("/ocr/scan")
async def ocr_scan_and_match(file: UploadFile = File(...), db=Depends(get_db)):
    max_upload_bytes = 10 * 1024 * 1024
    contents = await file.read(max_upload_bytes + 1)
    validate_image_upload(contents, file.content_type, max_upload_bytes)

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

        def same_physical_row(first, second):
            first_box = first.get("bounding_box")
            second_box = second.get("bounding_box")
            if not first_box or not second_box:
                return False
            overlap = max(
                0.0,
                min(first_box[3], second_box[3]) - max(first_box[1], second_box[1]),
            )
            first_height = max(first_box[3] - first_box[1], 1.0)
            second_height = max(second_box[3] - second_box[1], 1.0)
            return overlap / min(first_height, second_height) >= 0.45

        def append_result(result_data):
            duplicate_index = next(
                (
                    index for index, existing in enumerate(processed_items)
                    if existing.get("godown_item_id")
                    and existing.get("godown_item_id") == result_data.get("godown_item_id")
                    and same_physical_row(existing, result_data)
                ),
                None,
            )
            if duplicate_index is None:
                processed_items.append(result_data)
                return
            existing = processed_items[duplicate_index]
            existing_rank = (
                existing.get("status") == "MATCHED",
                existing.get("confidence", 0.0),
            )
            current_rank = (
                result_data.get("status") == "MATCHED",
                result_data.get("confidence", 0.0),
            )
            if current_rank > existing_rank:
                processed_items[duplicate_index] = result_data

        quantity_pending_lines = [
            line for line in recognized_lines
            if not line.get("is_item_candidate")
            and line.get("item_name")
            and (
                line.get("quantity_review_required")
                or line.get("parse_reason")
                == "No quantity was recognized at the end of this OCR line."
            )
        ]
        for line in quantity_pending_lines:
            result = matcher.match_item(
                db,
                str(line["item_name"]),
                1,
                surrounding_items,
                line.get("bounding_box"),
            )
            result_data = result.model_dump(mode="json", exclude_none=True)
            if result.status == "MATCHED":
                result_data["status"] = "QUANTITY_REQUIRED"
                result_data["requested_qty"] = None
                result_data["reason"] = (
                    "Conflicting quantities were detected. Enter the quantity to continue."
                    if line.get("quantity_review_required")
                    else "Item matched. Enter the quantity to continue."
                )
                line["quantity_pending"] = True
                append_result(result_data)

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
            append_result(result_data)

        processed_items.sort(
            key=lambda item: (
                (item.get("bounding_box") or [0.0, 0.0])[1],
                (item.get("bounding_box") or [0.0, 0.0])[0],
            )
        )

        cursor = db.cursor()
        cursor.execute(
            "SELECT id, item, quantity, price, gst_percentage "
            "FROM godown_stock WHERE quantity > 0 AND price > 0 ORDER BY item ASC"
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

# Finalize is the point where reviewed cart lines become a bill, inventory is
# decremented, customer metrics are updated, and receipts/stock alerts are sent.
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

        item_names = [i.item_name for i in req.items]
        cursor.execute(
            "SELECT item FROM godown_stock WHERE item = ANY(%s) AND price <= 0",
            (item_names,),
        )
        unpriced = [row["item"] for row in cursor.fetchall()]
        if unpriced:
            raise HTTPException(
                status_code=400,
                detail=f"Selling price is not set yet for: {', '.join(unpriced)}. Ask an admin to set it.",
            )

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
        if req.session_id:
            cursor.execute(
                """INSERT INTO customer_order_activity
                   (session_id, event_type, customer_id, channel, bill_number)
                   VALUES (%s, 'bill_completed', %s, %s, %s)""",
                (str(req.session_id), req.customer_id, req.order_mode, bill_num),
            )

        for item in req.items:
            gst_amt = (item.quantity * item.unit_price * item.gst_percentage) / 100
            line_tot = (item.quantity * item.unit_price) + gst_amt
            
            cursor.execute(
                """INSERT INTO purchase_order_items (bill_number, item_name, quantity, unit_price, gst_percentage,                 gst_amount, line_total)
                                   VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                                (bill_num, item.item_name, item.quantity, item.unit_price, item.gst_percentage, gst_amt, line_tot)
            )
            cursor.execute(
                """UPDATE godown_stock
                   SET quantity = quantity - %s
                   WHERE item = %s""",
                (item.quantity, item.item_name),
            )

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

        low_stock_items = _fetch_low_stock_items(cursor)

        db.commit()

        low_stock_email_sent = _send_low_stock_alert(low_stock_items)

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
                "email_sent": email_sent, "low_stock_email_sent": low_stock_email_sent}

    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        try:
            low_stock_items = _fetch_low_stock_items(db.cursor())
            _send_low_stock_alert(low_stock_items)
        except Exception as alert_error:
            print(f"Failed to check/send low-stock alert after order failure: {alert_error}")
        raise HTTPException(status_code=500, detail=str(e))

# The kiosk records workflow events separately from completed bills so reports
# can show searches, cart changes, and requests that did not become purchases.
@app.post("/customer/order-activity")
def record_order_activity(req: OrderActivityRequest, db=Depends(get_db)):
    cursor = db.cursor()
    try:
        cursor.execute(
            """INSERT INTO customer_order_activity
               (session_id, event_type, customer_id, item_name, quantity,
                previous_quantity, channel)
               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (
                str(req.session_id),
                req.event_type,
                req.customer_id,
                req.item_name,
                req.quantity,
                req.previous_quantity,
                req.channel,
            ),
        )
        db.commit()
        return {"status": "SUCCESS"}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Unable to record order activity: {e}")

# Sales reports combine finalized billing totals with customer activity events
# to show revenue, product interest, unfulfilled requests, and order completion.
@app.get("/admin/reports/sales", dependencies=[Depends(require_stock_operator)])
def get_sales_report(
    from_date: date,
    to_date: date,
    db=Depends(get_db),
):
    if from_date > to_date:
        raise HTTPException(status_code=400, detail="Start date must be on or before end date.")

    cursor = db.cursor()
    try:
        cursor.execute(
            """SELECT COUNT(*) AS order_count,
                      COALESCE(SUM(grand_total), 0) AS revenue,
                      COALESCE(SUM(total_gst), 0) AS gst_collected
               FROM purchase_orders
               WHERE purchase_date >= %s AND purchase_date <= %s
                 AND status IN ('FINALIZED', 'EDITED')""",
            (from_date, to_date),
        )
        totals = cursor.fetchone()

        cursor.execute(
            """SELECT purchase_date, COUNT(*) AS order_count,
                      COALESCE(SUM(grand_total), 0) AS revenue
               FROM purchase_orders
               WHERE purchase_date >= %s AND purchase_date <= %s
                 AND status IN ('FINALIZED', 'EDITED')
               GROUP BY purchase_date ORDER BY purchase_date""",
            (from_date, to_date),
        )
        daily_sales = [
            {
                "date": row["purchase_date"].isoformat(),
                "order_count": int(row["order_count"]),
                "revenue": float(row["revenue"]),
            }
            for row in cursor.fetchall()
        ]

        cursor.execute(
            """SELECT order_item.item_name,
                      SUM(order_item.quantity) AS purchased_quantity,
                      COALESCE(SUM(order_item.line_total), 0) AS sales_value
               FROM purchase_order_items AS order_item
               JOIN purchase_orders AS orders USING (bill_number)
               WHERE orders.purchase_date >= %s AND orders.purchase_date <= %s
                 AND orders.status IN ('FINALIZED', 'EDITED')
               GROUP BY order_item.item_name
               ORDER BY purchased_quantity DESC LIMIT 10""",
            (from_date, to_date),
        )
        purchased_items = {
            row["item_name"]: {
                "purchased_quantity": int(row["purchased_quantity"]),
                "sales_value": float(row["sales_value"]),
            }
            for row in cursor.fetchall()
        }

        cursor.execute(
            """SELECT item_name, COUNT(DISTINCT session_id) AS searched_sessions
               FROM customer_order_activity
               WHERE event_type = 'item_searched'
                 AND created_at >= %s AND created_at < %s + INTERVAL '1 day'
                 AND item_name IS NOT NULL
               GROUP BY item_name ORDER BY searched_sessions DESC LIMIT 10""",
            (from_date, to_date),
        )
        searched_items = {
            row["item_name"]: int(row["searched_sessions"])
            for row in cursor.fetchall()
        }

        cursor.execute(
            """SELECT item_name,
                      SUM(CASE
                            WHEN event_type = 'item_requested' THEN COALESCE(quantity, 0)
                            WHEN event_type = 'item_quantity_changed'
                              THEN GREATEST(COALESCE(quantity, 0) - COALESCE(previous_quantity, 0), 0)
                            ELSE 0
                          END) AS requested_quantity
               FROM customer_order_activity
               WHERE event_type IN ('item_requested', 'item_quantity_changed')
                 AND created_at >= %s AND created_at < %s + INTERVAL '1 day'
                 AND item_name IS NOT NULL
               GROUP BY item_name ORDER BY requested_quantity DESC LIMIT 10""",
            (from_date, to_date),
        )
        item_interest = {
            row["item_name"]: {
                **purchased_items.get(row["item_name"], {}),
                "item_name": row["item_name"],
                "requested_quantity": int(row["requested_quantity"]),
                "searched_sessions": searched_items.get(row["item_name"], 0),
                "purchased_quantity": purchased_items.get(row["item_name"], {}).get("purchased_quantity", 0),
                "sales_value": purchased_items.get(row["item_name"], {}).get("sales_value", 0.0),
            }
            for row in cursor.fetchall()
        }
        for item_name, purchased in purchased_items.items():
            item_interest.setdefault(
                item_name,
                {
                    "item_name": item_name,
                    "requested_quantity": 0,
                    "searched_sessions": searched_items.get(item_name, 0),
                    **purchased,
                },
            )
        for item_name, searched_sessions in searched_items.items():
            item_interest.setdefault(
                item_name,
                {
                    "item_name": item_name,
                    "requested_quantity": 0,
                    "searched_sessions": searched_sessions,
                    "purchased_quantity": 0,
                    "sales_value": 0.0,
                },
            )
        top_items = sorted(
            item_interest.values(),
            key=lambda item: (
                max(item["searched_sessions"], item["requested_quantity"], item["purchased_quantity"]),
                item["searched_sessions"] + item["requested_quantity"] + item["purchased_quantity"],
            ),
            reverse=True,
        )[:10]

        cursor.execute(
            """SELECT item_name,
                      SUM(CASE
                            WHEN event_type = 'item_removed' THEN COALESCE(quantity, 0)
                            WHEN event_type = 'item_quantity_changed'
                              THEN GREATEST(COALESCE(previous_quantity, 0) - COALESCE(quantity, 0), 0)
                            ELSE 0
                          END) AS removed_quantity
               FROM customer_order_activity
               WHERE event_type IN ('item_removed', 'item_quantity_changed')
                 AND created_at >= %s AND created_at < %s + INTERVAL '1 day'
                 AND item_name IS NOT NULL
               GROUP BY item_name
               HAVING SUM(CASE
                            WHEN event_type = 'item_removed' THEN COALESCE(quantity, 0)
                            WHEN event_type = 'item_quantity_changed'
                              THEN GREATEST(COALESCE(previous_quantity, 0) - COALESCE(quantity, 0), 0)
                            ELSE 0
                          END) > 0
               ORDER BY removed_quantity DESC LIMIT 10""",
            (from_date, to_date),
        )
        removed_items = [
            {"item_name": row["item_name"], "quantity": int(row["removed_quantity"])}
            for row in cursor.fetchall()
        ]

        cursor.execute(
            """SELECT item_name,
                      COUNT(DISTINCT session_id) AS request_count,
                      COUNT(DISTINCT session_id) FILTER (WHERE event_type = 'item_unavailable') AS unavailable_count,
                      COUNT(DISTINCT session_id) FILTER (WHERE event_type = 'item_unmatched') AS unmatched_count,
                      COUNT(DISTINCT session_id) FILTER (WHERE event_type = 'item_skipped') AS skipped_count
               FROM customer_order_activity
               WHERE event_type IN ('item_unavailable', 'item_unmatched', 'item_skipped')
                 AND created_at >= %s AND created_at < %s + INTERVAL '1 day'
                 AND item_name IS NOT NULL
               GROUP BY item_name
               ORDER BY request_count DESC LIMIT 10""",
            (from_date, to_date),
        )
        unfulfilled_items = [
            {
                "item_name": row["item_name"],
                "request_count": int(row["request_count"]),
                "unavailable_count": int(row["unavailable_count"]),
                "unmatched_count": int(row["unmatched_count"]),
                "skipped_count": int(row["skipped_count"]),
            }
            for row in cursor.fetchall()
        ]

        cursor.execute(
            """WITH cohort AS (
                   SELECT session_id, MIN(created_at) AS started_at
                   FROM customer_order_activity
                   WHERE event_type = 'session_started'
                     AND created_at >= %s AND created_at < %s + INTERVAL '1 day'
                   GROUP BY session_id
               ), session_activity AS (
                   SELECT cohort.session_id,
                          BOOL_OR(activity.event_type = 'item_added') AS added_item,
                          BOOL_OR(activity.event_type = 'checkout_started') AS started_checkout,
                          BOOL_OR(activity.event_type = 'bill_completed') AS completed,
                          MAX(activity.created_at) AS last_activity
                   FROM cohort
                   JOIN customer_order_activity AS activity USING (session_id)
                   GROUP BY cohort.session_id
               )
               SELECT COUNT(*) AS started,
                      COUNT(*) FILTER (WHERE added_item) AS added_item,
                      COUNT(*) FILTER (WHERE started_checkout) AS checkout_started,
                      COUNT(*) FILTER (WHERE completed) AS completed,
                      COUNT(*) FILTER (
                          WHERE NOT completed
                            AND last_activity <= NOW() - INTERVAL '30 minutes'
                      ) AS abandoned
               FROM session_activity""",
            (from_date, to_date),
        )
        funnel = {key: int(value) for key, value in cursor.fetchone().items()}

        cursor.execute(
            """SELECT channel, COUNT(DISTINCT session_id) AS sessions
               FROM customer_order_activity
               WHERE event_type = 'order_mode_selected'
                 AND created_at >= %s AND created_at < %s + INTERVAL '1 day'
                 AND channel IS NOT NULL
               GROUP BY channel ORDER BY sessions DESC""",
            (from_date, to_date),
        )
        channels = [
            {"channel": row["channel"], "sessions": int(row["sessions"])}
            for row in cursor.fetchall()
        ]

        cursor.execute(
            """SELECT customer_details.id AS customer_id, customer_details.name,
                      COUNT(*) AS order_count,
                      COALESCE(SUM(purchase_orders.grand_total), 0) AS total_spent
               FROM purchase_orders
               JOIN customer_details ON customer_details.id = purchase_orders.customer_id
               WHERE purchase_orders.purchase_date >= %s AND purchase_orders.purchase_date <= %s
                 AND purchase_orders.status IN ('FINALIZED', 'EDITED')
               GROUP BY customer_details.id, customer_details.name
               HAVING COUNT(*) > 1
               ORDER BY order_count DESC, total_spent DESC LIMIT 10""",
            (from_date, to_date),
        )
        repeat_customers = [
            {
                "customer_id": row["customer_id"],
                "name": row["name"],
                "order_count": int(row["order_count"]),
                "total_spent": float(row["total_spent"]),
            }
            for row in cursor.fetchall()
        ]

        return {
            "summary": {
                "order_count": int(totals["order_count"]),
                "revenue": float(totals["revenue"]),
                "gst_collected": float(totals["gst_collected"]),
                "average_order_value": (
                    float(totals["revenue"]) / int(totals["order_count"])
                    if totals["order_count"] else 0.0
                ),
            },
            "daily_sales": daily_sales,
            "top_items": top_items,
            "removed_items": removed_items,
            "unfulfilled_items": unfulfilled_items,
            "funnel": funnel,
            "channels": channels,
            "repeat_customers": repeat_customers,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Unable to load sales report: {e}")

# Owner summaries provide ranked sales and a clearly scoped estimate of gross
# profit; bill lines without a unique known cost are excluded from that estimate.
@app.get("/admin/reports/owner", dependencies=[Depends(require_stock_operator)])
def get_owner_report(
    from_date: date,
    to_date: date,
    db=Depends(get_db),
):
    if from_date > to_date:
        raise HTTPException(status_code=400, detail="Start date must be on or before end date.")

    cursor = db.cursor()
    try:
        cursor.execute(
            """SELECT i.item_name, SUM(i.quantity) AS quantity, SUM(i.line_total) AS sales
               FROM purchase_order_items i JOIN purchase_orders o USING (bill_number)
               WHERE o.purchase_date BETWEEN %s AND %s AND o.status IN ('FINALIZED', 'EDITED')
               GROUP BY i.item_name ORDER BY quantity DESC, i.item_name""",
            (from_date, to_date),
        )
        items = [
            {"name": row["item_name"], "quantity": int(row["quantity"]), "sales": float(row["sales"])}
            for row in cursor.fetchall()
        ]
        cursor.execute(
            """SELECT o.customer_id, COALESCE(c.name, o.customer_id) AS name,
                      COUNT(*) AS bills, SUM(o.grand_total) AS sales
               FROM purchase_orders o LEFT JOIN customer_details c ON c.id = o.customer_id
               WHERE o.purchase_date BETWEEN %s AND %s AND o.status IN ('FINALIZED', 'EDITED')
               GROUP BY o.customer_id, c.name ORDER BY bills DESC, sales DESC, o.customer_id""",
            (from_date, to_date),
        )
        customers = [
            {"id": row["customer_id"], "name": row["name"], "bills": int(row["bills"]), "sales": float(row["sales"])}
            for row in cursor.fetchall()
        ]
        cursor.execute(
            """SELECT months.month::date AS month, COUNT(o.bill_number) AS bills,
                      COALESCE(SUM(o.grand_total), 0) AS sales
               FROM GENERATE_SERIES(DATE_TRUNC('month', %s::date),
                   DATE_TRUNC('month', %s::date), INTERVAL '1 month') AS months(month)
               LEFT JOIN purchase_orders o
                 ON DATE_TRUNC('month', o.purchase_date) = months.month
                AND o.purchase_date BETWEEN %s AND %s AND o.status IN ('FINALIZED', 'EDITED')
               GROUP BY months.month ORDER BY months.month""",
            (from_date, to_date, from_date, to_date),
        )
        months = [
            {"month": row["month"].isoformat(), "bills": int(row["bills"]), "sales": float(row["sales"])}
            for row in cursor.fetchall()
        ]
        cursor.execute(
            """SELECT COUNT(*) AS total_lines,
                      COUNT(*) FILTER (WHERE stock.matches = 1 AND stock.cost > 0) AS covered_lines,
                      COALESCE(SUM(i.quantity * i.unit_price)
                          FILTER (WHERE stock.matches = 1 AND stock.cost > 0), 0) AS covered_sales,
                      COALESCE(SUM(i.quantity * stock.cost)
                          FILTER (WHERE stock.matches = 1 AND stock.cost > 0), 0) AS estimated_cost
               FROM purchase_order_items i JOIN purchase_orders o USING (bill_number)
               LEFT JOIN LATERAL (
                   SELECT COUNT(*) AS matches,
                          MAX((to_jsonb(s)->>'cost_price')::numeric) AS cost
                   FROM godown_stock s WHERE s.item = i.item_name
               ) stock ON TRUE
               WHERE o.purchase_date BETWEEN %s AND %s AND o.status IN ('FINALIZED', 'EDITED')""",
            (from_date, to_date),
        )
        profit = cursor.fetchone()
        covered = int(profit["covered_lines"])
        return {
            "items": items,
            "customers": customers,
            "months": months,
            "profit": {
                "total_lines": int(profit["total_lines"]),
                "covered_lines": covered,
                "covered_sales": float(profit["covered_sales"]),
                "estimated_cost": float(profit["estimated_cost"]),
                "estimated_gross_profit": (
                    float(profit["covered_sales"] - profit["estimated_cost"]) if covered else None
                ),
            },
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Unable to load owner report: {e}")


# Operational endpoints expose protected edit history and a lightweight
# health response for the hosting provider's uptime check.
@app.get("/admin/audit-logs", dependencies=[Depends(require_stock_operator)])
def get_audit_logs(
    db=Depends(get_db),
):
    cursor = db.cursor()
    cursor.execute("SELECT * FROM order_edit_history ORDER BY edited_at DESC")
    return cursor.fetchall()

@app.get("/healthz")
def health_check():
    return {"status": "ok"}

frontend_dist = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "frontend", "dist")
)
if os.path.isdir(frontend_dist):
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")

# Keep an outer CORS layer so unhandled errors also include CORS headers.
app = CORSMiddleware(
    app=app,
    allow_origins=FRONTEND_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
