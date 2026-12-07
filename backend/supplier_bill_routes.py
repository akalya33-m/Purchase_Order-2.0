"""HTTP endpoints for scanning and confirming supplier purchase bills."""

import os
import tempfile
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from backend import supplier_bill_service as service

MAX_UPLOAD_BYTES = 10 * 1024 * 1024


# Request models validate bill rows before any stock changes are attempted.
class SupplierBillRow(BaseModel):
    item_name: str
    quantity: int
    unit_cost: float = 0.0
    godown_item_id: Optional[int] = None
    gst_percentage: Optional[float] = None


class SupplierBillConfirmRequest(BaseModel):
    role: str = "admin"
    password: str
    supplier_name: str
    invoice_number: str
    bill_date: Optional[str] = None
    items: List[SupplierBillRow]


def create_supplier_bill_router(get_db, authorize) -> APIRouter:
    """`authorize(role, password)` must raise HTTPException and return the normalized role."""
    router = APIRouter(prefix="/admin/supplier-bill", tags=["supplier-bill"])

    # Scan parses the uploaded image and returns a draft for human verification.
    @router.post("/scan")
    def scan_supplier_bill(
        role: str = Form("admin"),
        password: str = Form(...),
        file: UploadFile = File(...),
        db=Depends(get_db),
    ):
        authorize(role, password)
        if file.content_type and not file.content_type.startswith("image/"):
            raise HTTPException(status_code=415, detail="Only image uploads are supported.")
        contents = file.file.read(MAX_UPLOAD_BYTES + 1)
        if not contents:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")
        if len(contents) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Image is larger than 10 MB.")

        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as temp_file:
                temp_file.write(contents)
                temp_path = temp_file.name
            parsed = service.scan_supplier_bill(temp_path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Supplier bill scan failed: {exc}")
        finally:
            if temp_path:
                try:
                    os.unlink(temp_path)
                except OSError:
                    pass

        items = service.match_items_to_stock(db, parsed.items)
        duplicate = service.bill_already_recorded(db, parsed.supplier_name, parsed.invoice_number)
        return {
            "supplier_name": parsed.supplier_name,
            "invoice_number": parsed.invoice_number,
            "bill_date": parsed.bill_date,
            "header_found": parsed.header_found,
            "warnings": parsed.warnings,
            "already_recorded": duplicate,
            "items": items,
        }

    # Confirm persists only the reviewed bill and then applies its stock changes.
    @router.post("/confirm")
    def confirm_supplier_bill(req: SupplierBillConfirmRequest, db=Depends(get_db)):
        role = authorize(req.role, req.password)
        rows = [
            service.BillRow(r.item_name, r.quantity, r.unit_cost, r.godown_item_id, r.gst_percentage)
            for r in req.items
        ]
        result = service.apply_bill_to_stock(
            db,
            supplier_name=req.supplier_name,
            invoice_number=req.invoice_number,
            bill_date=req.bill_date,
            uploaded_by=role,
            rows=rows,
        )
        return {"status": "SUCCESS", **result}

    return router
