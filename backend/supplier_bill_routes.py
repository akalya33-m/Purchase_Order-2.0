"""HTTP endpoints for scanning and confirming supplier purchase bills."""

import os
import tempfile
from typing import List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from backend import supplier_bill_service as service
from backend.image_validation import validate_image_upload

MAX_UPLOAD_BYTES = 10 * 1024 * 1024


# Request models validate bill rows before any stock changes are attempted.
class SupplierBillRow(BaseModel):
    item_name: str = Field(min_length=1, max_length=200)
    quantity: int = Field(gt=0, le=1_000_000)
    unit_cost: float = Field(default=0.0, ge=0, allow_inf_nan=False)
    godown_item_id: Optional[int] = Field(default=None, gt=0)
    gst_percentage: Optional[float] = Field(default=None, ge=0, le=100, allow_inf_nan=False)


class SupplierBillConfirmRequest(BaseModel):
    supplier_name: str = Field(min_length=1, max_length=200)
    invoice_number: str = Field(min_length=1, max_length=100)
    bill_date: Optional[str] = Field(default=None, max_length=30)
    items: List[SupplierBillRow] = Field(min_length=1, max_length=500)


def create_supplier_bill_router(get_db, authorize) -> APIRouter:
    """Protect supplier-bill operations with the shared bearer-token dependency."""
    router = APIRouter(prefix="/admin/supplier-bill", tags=["supplier-bill"])

    # Scan parses the uploaded image and returns a draft for human verification.
    @router.post("/scan", dependencies=[Depends(authorize)])
    def scan_supplier_bill(
        file: UploadFile = File(...),
        db=Depends(get_db),
    ):
        contents = file.file.read(MAX_UPLOAD_BYTES + 1)
        validate_image_upload(contents, file.content_type, MAX_UPLOAD_BYTES)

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
    def confirm_supplier_bill(
        req: SupplierBillConfirmRequest,
        role: str = Depends(authorize),
        db=Depends(get_db),
    ):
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
