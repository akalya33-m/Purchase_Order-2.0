-- SmartFlow initial PostgreSQL schema.
-- Safe to run against an existing application database: only missing objects
-- are added, and existing inventory, customer, order, and supplier data remains.
-- The ledger lets the deployment runner skip this version after it succeeds.
CREATE TABLE IF NOT EXISTS app_schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

DO $migration$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM app_schema_migrations WHERE version = '001_initial_schema'
    ) THEN
        -- pg_trgm supports the database's fuzzy inventory-name candidate lookup.
        CREATE EXTENSION IF NOT EXISTS pg_trgm;

        -- Inventory and customer profiles.
        CREATE TABLE IF NOT EXISTS godown_stock (
            id BIGSERIAL PRIMARY KEY,
            item TEXT NOT NULL UNIQUE,
            quantity INTEGER NOT NULL DEFAULT 0,
            price NUMERIC(12,2) NOT NULL DEFAULT 0,
            gst_percentage NUMERIC(5,2) NOT NULL DEFAULT 0,
            cost_price NUMERIC(12,2)
        );
        ALTER TABLE godown_stock
            ADD COLUMN IF NOT EXISTS cost_price NUMERIC(12,2);

        CREATE TABLE IF NOT EXISTS customer_details (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT NOT NULL DEFAULT '',
            address TEXT NOT NULL DEFAULT '',
            address2 TEXT NOT NULL DEFAULT '',
            gst_number TEXT NOT NULL DEFAULT ''
        );
        ALTER TABLE customer_details
            ADD COLUMN IF NOT EXISTS address2 TEXT NOT NULL DEFAULT '';

        CREATE TABLE IF NOT EXISTS customer_purchase_counts (
            customer_id TEXT PRIMARY KEY,
            total_order_count INTEGER NOT NULL DEFAULT 0,
            customer_type VARCHAR(16) NOT NULL DEFAULT 'NEW',
            first_purchase_date DATE,
            last_purchase_date DATE
        );

        -- Completed bills, bill lines, and stock-edit audit history.
        CREATE TABLE IF NOT EXISTS purchase_orders (
            bill_number VARCHAR(50) PRIMARY KEY,
            customer_id TEXT,
            purchase_date DATE NOT NULL,
            subtotal NUMERIC(12,2) NOT NULL DEFAULT 0,
            total_gst NUMERIC(12,2) NOT NULL DEFAULT 0,
            grand_total NUMERIC(12,2) NOT NULL DEFAULT 0,
            status VARCHAR(32) NOT NULL DEFAULT 'FINALIZED'
        );

        CREATE TABLE IF NOT EXISTS purchase_order_items (
            id BIGSERIAL PRIMARY KEY,
            bill_number VARCHAR(50) NOT NULL
                REFERENCES purchase_orders(bill_number) ON DELETE CASCADE,
            item_name TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            unit_price NUMERIC(12,2) NOT NULL,
            gst_percentage NUMERIC(5,2) NOT NULL,
            gst_amount NUMERIC(12,2) NOT NULL,
            line_total NUMERIC(12,2) NOT NULL
        );

        CREATE TABLE IF NOT EXISTS order_edit_history (
            id BIGSERIAL PRIMARY KEY,
            bill_number VARCHAR(50) NOT NULL,
            edit_stage VARCHAR(32) NOT NULL,
            item_name TEXT NOT NULL,
            old_quantity INTEGER NOT NULL,
            new_quantity INTEGER NOT NULL,
            delta_stock INTEGER NOT NULL,
            edited_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );

        -- Customer workflow events and item-matching overrides.
        CREATE TABLE IF NOT EXISTS customer_order_activity (
            id BIGSERIAL PRIMARY KEY,
            session_id UUID NOT NULL,
            event_type VARCHAR(32) NOT NULL,
            customer_id TEXT,
            item_name VARCHAR(200),
            quantity INTEGER,
            previous_quantity INTEGER,
            channel VARCHAR(16),
            bill_number VARCHAR(100),
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        -- These indexes support session funnel and date-range activity reports.
        CREATE INDEX IF NOT EXISTS idx_customer_order_activity_session
            ON customer_order_activity (session_id, event_type);
        CREATE INDEX IF NOT EXISTS idx_customer_order_activity_created
            ON customer_order_activity (created_at);

        CREATE TABLE IF NOT EXISTS ocr_mapping_overrides (
            id BIGSERIAL PRIMARY KEY,
            ocr_raw_text TEXT NOT NULL,
            matched_stock_item TEXT NOT NULL
        );

        -- Supplier invoices and the stock changes made when they are confirmed.
        CREATE TABLE IF NOT EXISTS supplier_bills (
            id BIGSERIAL PRIMARY KEY,
            supplier_name TEXT NOT NULL,
            invoice_number TEXT NOT NULL,
            bill_date DATE,
            uploaded_by TEXT NOT NULL,
            created_at TIMESTAMP NOT NULL DEFAULT NOW()
        );
        -- Normalize both identifiers so case/spacing variants cannot duplicate a bill.
        CREATE UNIQUE INDEX IF NOT EXISTS ux_supplier_bills_invoice
            ON supplier_bills (LOWER(TRIM(supplier_name)), LOWER(TRIM(invoice_number)));

        CREATE TABLE IF NOT EXISTS supplier_bill_items (
            id BIGSERIAL PRIMARY KEY,
            bill_id BIGINT NOT NULL
                REFERENCES supplier_bills(id) ON DELETE CASCADE,
            item_name TEXT NOT NULL,
            quantity INTEGER NOT NULL CHECK (quantity > 0),
            unit_cost NUMERIC(12,2) NOT NULL DEFAULT 0,
            godown_item_id BIGINT,
            is_new_item BOOLEAN NOT NULL DEFAULT FALSE
        );

        CREATE TABLE IF NOT EXISTS supplier_bill_stock_log (
            id BIGSERIAL PRIMARY KEY,
            bill_id BIGINT NOT NULL
                REFERENCES supplier_bills(id) ON DELETE CASCADE,
            godown_item_id BIGINT,
            item_name TEXT NOT NULL,
            extracted_quantity INTEGER NOT NULL,
            stock_before INTEGER NOT NULL,
            stock_after INTEGER NOT NULL,
            is_new_item BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TIMESTAMP NOT NULL DEFAULT NOW()
        );

        INSERT INTO app_schema_migrations (version)
        VALUES ('001_initial_schema')
        ON CONFLICT (version) DO NOTHING;
    END IF;
END
$migration$;
