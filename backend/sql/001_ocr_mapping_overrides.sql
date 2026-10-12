CREATE TABLE IF NOT EXISTS ocr_mapping_overrides (
    id SERIAL PRIMARY KEY,
    ocr_raw_text VARCHAR(100) UNIQUE NOT NULL,
    matched_stock_item VARCHAR(100) REFERENCES godown_stock(item) ON DELETE CASCADE
);
