ALTER TABLE marketplace_sync_jobs DROP CONSTRAINT IF EXISTS marketplace_sync_jobs_domain_check;
ALTER TABLE marketplace_sync_jobs ADD CONSTRAINT marketplace_sync_jobs_domain_check
    CHECK (domain IN ('products', 'orders', 'views', 'all'));

CREATE TABLE IF NOT EXISTS marketplace_product_views (
    account_id UUID NOT NULL REFERENCES marketplace_sellers(account_id) ON DELETE CASCADE,
    product_id TEXT NOT NULL,
    day DATE NOT NULL,
    views BIGINT NOT NULL CHECK (views >= 0),
    PRIMARY KEY (account_id, product_id, day)
);
CREATE INDEX IF NOT EXISTS marketplace_product_views_days_idx
    ON marketplace_product_views (account_id, day);

CREATE TABLE IF NOT EXISTS product_planning (
    account_id UUID NOT NULL REFERENCES farm_accounts(id) ON DELETE CASCADE,
    product_id TEXT NOT NULL,
    unit_cost NUMERIC(16, 2),
    stock_threshold NUMERIC(15, 3),
    description_draft TEXT,
    sales_review TEXT,
    stock_plan TEXT,
    PRIMARY KEY (account_id, product_id)
);

CREATE TABLE IF NOT EXISTS marketplace_sales_coverage (
    account_id UUID PRIMARY KEY REFERENCES farm_accounts(id) ON DELETE CASCADE,
    starts DATE NOT NULL,
    ends DATE NOT NULL CHECK (ends >= starts)
);
