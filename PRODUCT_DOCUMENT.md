# SmartFlow Billing & Inventory ERP

## Product Document

**Document version:** 1.0  
**Status:** Implemented product baseline / proposed roadmap  
**Platform:** Web application  
**Repository:** Purchase_Order-2.0

Walk-in point-of-sale and backup/recovery are documented requirements and proposed work; this document does not claim they are implemented in the current application.

---

## 1. Product Summary

SmartFlow is a billing and inventory ERP for a stationery or general merchandise business. It combines customer management, OCR-assisted and manual order entry, inventory control, supplier-bill processing, live object detection, sales reporting, and owner notifications in a single browser workspace.

The product reduces manual work and helps staff keep catalog stock, purchase information, customer profiles, and order history synchronized.

### Primary users

- **Customers or kiosk users:** Verify/create a profile and place an order.
- **Admin:** Manage inventory, customers, supplier bills, reports, and audit history.
- **Authorized person:** Perform approved stock and supplier-bill operations.
- **Owner:** Receive low-stock and live-detection notifications and review business reports.

---

## 2. Problem Statement

Small merchandise businesses often maintain stock, supplier purchases, customer orders, and sales records in separate spreadsheets or paper documents. This creates:

- Duplicate or inconsistent item records.
- Slow manual order entry.
- Stock errors and insufficient-quantity surprises.
- Difficulty tracing a bill or inventory adjustment.
- Delayed supplier restocking decisions.
- Limited visibility into sales, customers, and profitability.

SmartFlow provides a shared workflow and transaction record for these activities.

---

## 3. Product Goals

1. Let staff create a customer order with OCR or manual catalog selection.
2. Prevent stock and billing inconsistencies by validating quantities and catalog prices.
3. Make supplier-bill entry faster while retaining human review.
4. Give admins clear control over stock, GST, customers, and purchase records.
5. Provide sales and customer reports for operational decisions.
6. Support live webcam detection as an item-identification and notification aid.
7. Maintain audit trails for stock and order edits.
8. Support fast counter sales for walk-in customers without requiring customer-side web access or OCR.
9. Protect business data and provide a tested recovery path for loss or corruption.

### Success measures

- Percentage of order lines that match automatically from an uploaded slip.
- OCR extraction and catalog-matching accuracy.
- Supplier-bill parsing accuracy for item, quantity, cost, and GST fields.
- Reduction in time required to create an order or enter a supplier bill.
- Percentage of attempted orders blocked when stock is insufficient.
- Timeliness of low-stock and detection notifications.
- Completeness of audit records for stock and order changes.

---

## 4. Product Scope

### 4.1 Customer kiosk

- Verify an existing customer by customer ID and name.
- Register a new customer profile.
- Update an existing customer profile.
- Select OCR or manual order-entry mode.
- Upload an order-slip image and extract item text.
- Search and select catalog items manually.
- Resolve unmatched, low-confidence, quantity-required, or out-of-stock lines.
- Select a delivery or invoice address.
- Review quantities and order totals.
- Finalize an order and deduct inventory.
- Email a receipt or bill through configured SMTP settings.

### 4.2 Inventory and catalog management

- View the godown stock catalog.
- Update stock quantity, selling price, and GST.
- Add a new catalog item.
- Delete a catalog item.
- Identify low-stock items.
- Alert the owner when low-stock thresholds are reached.

### 4.3 Supplier-bill processing

- Upload a supplier bill image of up to 10 MB.
- Extract supplier name, invoice number, bill date, item, quantity, unit cost, and optional GST.
- Match extracted items to existing catalog items.
- Detect invoices that have already been recorded.
- Allow human editing and stock-item selection before confirmation.
- Add quantities to an existing item or create a new catalog item.
- Set a new item's default selling price at cost plus ₹2.
- Preserve existing selling price and GST for matched catalog items.
- Reject invalid quantities or duplicate confirmation attempts.

### 4.4 Sales and reporting

- View sales-ranked items for a date range.
- View customers ranked by bill count.
- View monthly sales including GST.
- Estimate gross profit using current catalog purchase costs.
- Identify how many sales lines contribute to the profit estimate.
- Review previous customer order activity.
- View order and stock-edit audit history.

### 4.6 Walk-in point-of-sale

- Let staff start a counter sale from the shop's cashier/admin interface; the customer does not need to use the website or OCR.
- Find products by barcode scan, SKU, or catalog search and enter quantities.
- Allow checkout without a customer profile, with an optional customer lookup or registration.
- Recheck current prices, GST, and available stock at checkout; show the total before confirmation.
- On confirmation, create the same order, bill, stock deduction, and audit records as other sales, as one transaction.
- Provide a receipt for the customer and a searchable sale record for staff.
- Treat OCR as an optional input method, never as a prerequisite for recording a sale.

If the network or server is unavailable, the baseline system must clearly block online checkout rather than claim a sale was saved. Staff need a documented numbered-paper-receipt and later-entry/reconciliation procedure. A future offline-capable mode may queue sales locally, but must prevent duplicate synchronization and resolve stock conflicts before claiming that stock is authoritative.

### 4.7 Data protection and recovery

- Restrict customer, sales, supplier, and inventory data to authenticated, authorized roles.
- Back up the database on a defined schedule to encrypted storage separate from the production server.
- Retain backups according to a documented retention policy and protect them from ordinary application-user deletion or alteration.
- Monitor backup completion and failures, and alert an administrator when a backup is missed or invalid.
- Verify backups regularly by restoring them into an isolated environment; a backup is not considered usable until restoration is tested.
- Define business-approved recovery point and recovery time objectives (RPO/RTO) before production deployment.
- Preserve audit and transaction history needed to investigate accidental edits, data loss, or suspected corruption.
- Provide a documented recovery runbook: stop writes when corruption is suspected, preserve the affected database and logs, restore a verified backup to an isolated instance, validate record counts and key business totals, reconcile changes since the backup from trusted transaction/audit records, then authorize the restored system for use.
- Never silently replace corrupted production data or report a successful recovery before validation. Record the incident, recovery point, actions, and any unrecoverable transactions.

---

## 5. User Workflows

### 5.1 Customer order

1. Customer selects existing or new registration.
2. Existing customer ID and name are verified, or a new profile is created.
3. Customer chooses OCR or manual order entry.
4. OCR mode uploads a slip and resolves unmatched lines; manual mode searches the catalog.
5. Customer reviews selected items and quantities.
6. Finalize validates stock and prices.
7. The system creates the bill, deducts stock, updates customer metrics, and records the session.
8. A confirmation and receipt are shown or sent by email.

### 5.2 Supplier purchase

1. An admin or authorized person opens Supplier Bill Upload.
2. The bill is scanned; metadata and item rows are extracted.
3. The system checks duplicate invoices and matches item names to inventory.
4. The operator reviews supplier details, quantities, costs, GST, and item mappings.
5. The operator confirms the purchase.
6. Stock quantities are updated or new items are created.
7. Supplier-bill data and stock results are retained.

### 5.3 Walk-in counter sale

1. Staff opens Counter Sale and starts a new sale; a customer profile is optional.
2. Staff scans a barcode or searches the catalog, then enters each quantity.
3. The system displays the current item prices, GST, availability, and running total.
4. At checkout, the system revalidates stock and prices and clearly reports any changed or unavailable item.
5. Staff confirms payment/sale; the system writes the bill, stock movement, and audit event atomically.
6. The system displays a receipt and leaves the sale available in sales history.

### 5.4 Backup and recovery

1. Scheduled database backups run automatically and are copied to protected, separate storage.
2. Backup monitoring reports success or alerts the administrator to a failure.
3. A suspected loss or corruption triggers the recovery runbook; the affected data is preserved and writes are paused if needed.
4. An administrator restores a verified backup to an isolated instance and checks its integrity and business totals.
5. Missing transactions are reconciled from trusted records where possible; an authorized person approves return to service and documents the recovery.

---

## 6. Functional Requirements

| ID | Requirement |
|---|---|
| FR-1 | The system must support role-based access for admin and authorized-person operations. |
| FR-2 | The customer kiosk must verify or register a customer profile before processing an order; a walk-in counter sale may omit the customer profile. |
| FR-3 | The OCR workflow must report extracted text, match status, confidence, and matching trace. |
| FR-4 | Unmatched and quantity-required order lines must remain available for human resolution. |
| FR-5 | Finalizing an order must validate item availability and reject insufficient stock. |
| FR-6 | Finalizing an order must deduct stock and create purchase/bill records transactionally. |
| FR-7 | Stock edits must require authenticated role credentials. |
| FR-8 | Supplier-bill scans must accept only image uploads up to 10 MB. |
| FR-9 | Supplier-bill confirmation must require supplier name, invoice number, item names, and valid quantities. |
| FR-10 | Duplicate supplier invoices must be identified and confirmation rejected. |
| FR-11 | Live detection must require at least five consecutive frame appearances for stable item inclusion. |
| FR-12 | Live detection result saving must not perform catalog stock lookup or price calculation. |
| FR-13 | Owner email notifications must include detected names only and must escape HTML. |
| FR-14 | Low-stock alerts must be sent to the configured owner address. |
| FR-15 | Sales reports must support date-range filtering. |
| FR-16 | Stock and order edit actions must be available in audit history. |
| FR-17 | Staff must be able to create a walk-in counter sale without customer-side web use or OCR. |
| FR-18 | Counter sales must support barcode/SKU/catalog search, optional customer association, and quantity entry. |
| FR-19 | Checkout must revalidate stock and catalog prices and atomically create the bill, stock movement, and audit record. |
| FR-20 | The system must clearly report when checkout cannot be saved because the backend or database is unavailable. |
| FR-21 | Production deployments must run scheduled encrypted database backups to separate protected storage and alert on backup failures. |
| FR-22 | Administrators must be able to follow a documented, tested backup-restoration and corruption-recovery procedure. |
| FR-23 | Recovery procedures must verify restored data before production use and document the recovery point and unreconciled transactions. |
| FR-24 | Production operations must define and monitor approved RPO and RTO targets. |

---

## 7. System Architecture

### Frontend

- Vue 3 single-page application.
- Vite development/build tooling.
- Axios for API calls.
- Tabbed workspaces for customer and admin flows.

### Backend

- Python FastAPI application.
- PaddleOCR for document/text extraction.
- Hybrid catalog matching with database and LLM-assisted resolution.
- SMTP integration for receipt and owner notifications.
- Psycopg2 PostgreSQL access.

### Data stores

- `godown_stock`: catalog name, quantity, prices, GST, and cost price.
- `customer_details`: customer identity and addresses.
- `purchase_orders`: finalized billing headers.
- `purchase_order_items`: bill line items.
- `supplier_bills`: supplier purchase records.
- `customer_order_activity`: browsing, resolution, and order events.
- `order_edit_history`: pre/post-billing edits and stock deltas.

PostgreSQL is the source of truth for inventory and billing data.

### External integrations

- PostgreSQL.
- PaddleOCR.
- SMTP email service.
- Optional Groq/LLM catalog-matching integration.

---

## 8. API Surface

Representative endpoints include:

- `POST /customer/verify-or-register`
- `PUT /customer/update-profile`
- `POST /admin/customer/register`
- `POST /ocr/scan`
- `POST /order/finalize`
- `POST /customer/order-activity`
- `GET /admin/stock`
- `PUT /admin/stock/update`
- `POST /admin/stock/add`
- `DELETE /admin/stock/delete`
- `POST /admin/supplier-bill/scan`
- `POST /admin/supplier-bill/confirm`
- `GET /admin/reports/sales`
- `GET /admin/reports/owner`
- `GET /admin/audit-logs`

FastAPI interactive documentation is available from the running backend.

---

## 9. Non-Functional Requirements

### Security

- Require server-side authentication and role-based authorization for admin, staff, and other privileged actions; do not rely on a password passed with each request.
- Use least-privilege database/application accounts, HTTPS, trusted CORS origins, secure session handling, and rate limits for authentication and sensitive endpoints.
- Store secrets in a production secret manager or protected deployment configuration, rotate them, and never commit or log passwords, tokens, or SMTP/database credentials.
- Validate and limit uploaded files, protect destructive operations with confirmation, and record privileged changes in an access-controlled audit trail.
- Collect only the customer information needed for business use and restrict access and retention accordingly.

### Reliability

- Use database transactions for billing and stock adjustments.
- Roll back failed inserts/updates.
- Report partial email failures after the database operation succeeds.
- Handle OCR/model/database availability failures with explicit user-facing errors.
- Do not show a sale as completed unless its durable database transaction succeeds.
- Make retry behavior safe against duplicate order submission and duplicate stock deductions.

### Performance

- Reuse loaded OCR models instead of initializing per request.
- Paginate or limit report and record queries.

### Privacy and data

- Collect customer address and GST data only for business and delivery use.
- Retain detection sessions and uploaded bill results according to a documented retention period.
- Restrict report and customer data to authorized roles.
- Protect backups with encryption in transit and at rest, separate access controls, and a retention/deletion policy.
- Keep operational logs free of credentials and unnecessary customer data; protect audit records from ordinary users changing them.

### Backup, integrity, and disaster recovery

- Set the backup schedule, retention, RPO, and RTO based on the shop's acceptable data loss and downtime; document the approved values before production.
- Keep automated backups separate from the production database/server, monitor backup jobs, and periodically test restore and integrity checks.
- For PostgreSQL, use consistent database backups; enable point-in-time recovery/WAL archiving if the approved RPO requires recovery to a point between full backups.
- On suspected corruption, stop or restrict writes, preserve the original database and logs for investigation, restore to an isolated instance, and verify database integrity, order/stock consistency, and totals before cutover.
- Reconcile transactions after the recovery point from trusted sources such as durable transaction records, numbered receipts, or verified audit logs. Flag anything that cannot be reconstructed for manual review.
- Document ownership, escalation contacts, restore steps, validation checks, and recovery completion. Test the runbook periodically.

### Operational continuity

- Provide a staff-facing counter-sale workflow so every walk-in sale can be recorded through the same inventory and billing controls without OCR.
- The online baseline requires connectivity to the application and database. Until a tested offline mode exists, use a numbered manual receipt and reconcile it promptly after service restoration; do not assume offline sales have updated stock.

### Availability

- Supplier/OCR scans should return explicit upload, parsing, or service errors.

---

## 10. Current Constraints and Risks

- OCR accuracy depends on image quality, bill layout, and text confidence.
- Profit estimates use current purchase costs and exclude expenses and returns.
- Password-only authorization is not equivalent to an identity-aware authentication system.
- Walk-in counter checkout is a required workflow; it must not depend on a customer using the kiosk, uploading a slip, or having an account.
- The application has no documented offline transaction queue in the baseline. A paper receipt and reconciliation process is required during outages.
- Backup frequency and retention alone do not ensure recoverability; restore testing, integrity validation, and an assigned recovery owner are required.
- Environment-dependent database and SMTP configuration must be validated at deployment.
- Reports and large tables may require pagination and index optimization as data grows.
- Supplier parsing may require human review for wrapped names, ambiguous quantities, and missing headers.

---

## 11. Release Scope

### Included in the baseline

- Customer registration, verification, and profile updates.
- OCR and manual order entry.
- Stock validation and finalized bill creation.
- Admin inventory operations.
- Supplier-bill OCR, review, duplicate detection, and stock updates.
- Live webcam detection and stable item tracking.
- Detected-item save and owner email workflow.
- Sales, owner, and audit reports.

### Recommended before public production

- Replace password parameters with authenticated sessions or OAuth/JWT.
- Move secrets to a production secret store.
- Add role-scoped API authorization and CSRF/rate controls.
- Add automated deployment and database migrations.
- Improve image upload limits and malware validation.
- Add full end-to-end and browser tests.
- Define data retention and backup policies.
- Implement and regularly test encrypted off-host backups, restore validation, and a corruption/loss recovery runbook with approved RPO/RTO targets.
- Implement a staff-facing walk-in counter-sale workflow with optional customer association and no OCR dependency.
- Add structured logging and monitoring.
- Add pagination and search for inventory, audit logs, and reports.
- Add confirmation before destructive inventory deletion.

---

## 12. Roadmap

### Near term

- Improve OCR metrics and confidence explanations.
- Add bill preview and downloadable PDF invoices.
- Add supplier-bill status, search, and invoice history.
- Add low-stock thresholds per item.
- Add barcode/SKU catalog lookup and receipt printing for counter sales.

### Medium term

- Add barcode/QR support.
- Add purchase and sales export to CSV/PDF.
- Add return/refund workflows.
- Add multi-location stock and stock-transfer support.
- Add dashboards with configurable KPIs.

### Long term

- Add cloud deployment and multi-tenant support.
- Add demand forecasting and replenishment suggestions.
- Add mobile/PWA support.
- Add notification preferences and operational alerts.
- Integrate accounting or GST filing tools.

---

## 13. Acceptance Criteria

A release is acceptable when:

1. An existing or new customer can complete an order using OCR or manual entry.
2. Orders cannot be finalized when stock is insufficient or catalog prices are invalid.
3. Supplier bills can be scanned, reviewed, confirmed, and reflected in inventory.
4. Admin and authorized users can update stock with valid credentials.
5. Live detection displays bounding boxes and requires stable consecutive detections.
6. Generate Bill saves item names/counts and reports owner-email success or failure.
7. Sales and owner reports respect the selected date range.
8. Database changes are rolled back on failed order or supplier transactions.
9. Existing automated tests pass under the configured environment.
10. Staff can record a walk-in sale without requiring a customer account, web access, or OCR, and successful checkout updates the bill, stock, and audit history consistently.
11. A production backup can be restored in an isolated environment and passes documented integrity and business-total checks.
12. Staff have a documented outage process for numbered manual receipts and later reconciliation; production recovery targets and contacts are recorded.

---

## 14. Key Configuration

| Setting | Purpose |
|---|---|
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` | PostgreSQL connection |
| `ADMIN_PASSWORD` | Admin operations |
| `AUTHORIZED_PASSWORD` | Authorized-person operations |
| `ADMIN_SESSION_SECRET` | Sign short-lived admin bearer sessions |
| `OWNER_EMAIL` | Low-stock and detection notifications |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | Email delivery |
| `GROQ_API_KEY` / Groq settings | Optional LLM-assisted catalog matching |

Database and SMTP settings must be validated before deploying the application.
