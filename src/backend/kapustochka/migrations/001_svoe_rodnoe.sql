CREATE TABLE IF NOT EXISTS connected_marketplaces (
    account_id UUID PRIMARY KEY REFERENCES farm_accounts(id) ON DELETE CASCADE,
    provider TEXT NOT NULL DEFAULT 'svoe_rodnoe' CHECK (provider = 'svoe_rodnoe'),
    mode TEXT NOT NULL DEFAULT 'file' CHECK (mode IN ('file', 'api')),
    active BOOLEAN NOT NULL DEFAULT TRUE,
    last_success_at TIMESTAMPTZ,
    customer_metrics JSONB
);

CREATE TABLE IF NOT EXISTS marketplace_sellers (
    account_id UUID PRIMARY KEY REFERENCES connected_marketplaces(account_id) ON DELETE CASCADE,
    external_id TEXT,
    data JSONB NOT NULL,
    source TEXT NOT NULL,
    imported_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS marketplace_products (
    account_id UUID NOT NULL REFERENCES marketplace_sellers(account_id) ON DELETE CASCADE,
    external_id TEXT NOT NULL,
    data JSONB,
    source_updated_at TIMESTAMPTZ,
    source TEXT NOT NULL,
    imported_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (account_id, external_id)
);

CREATE TABLE IF NOT EXISTS marketplace_orders (
    account_id UUID NOT NULL REFERENCES marketplace_sellers(account_id) ON DELETE CASCADE,
    external_id TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    source_updated_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    status TEXT NOT NULL CHECK (status IN ('pending', 'processing', 'completed', 'cancelled', 'unknown')),
    payment_status TEXT NOT NULL CHECK (payment_status IN ('unpaid','paid','partially_refunded','refunded','unknown')),
    total NUMERIC(16, 2) NOT NULL CHECK (total >= 0),
    refund_amount NUMERIC(16, 2) CHECK (refund_amount >= 0 AND refund_amount <= total),
    data JSONB NOT NULL,
    source TEXT NOT NULL,
    imported_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (account_id, external_id)
);
CREATE INDEX IF NOT EXISTS marketplace_orders_recent_idx
    ON marketplace_orders (account_id, created_at DESC, external_id DESC);

CREATE TABLE IF NOT EXISTS marketplace_order_items (
    account_id UUID NOT NULL,
    order_id TEXT NOT NULL,
    external_id TEXT NOT NULL,
    product_id TEXT NOT NULL,
    quantity NUMERIC(15, 3) NOT NULL CHECK (quantity > 0),
    unit_price NUMERIC(16, 2) CHECK (unit_price >= 0),
    line_total NUMERIC(16, 2) CHECK (line_total >= 0),
    PRIMARY KEY (account_id, order_id, external_id),
    FOREIGN KEY (account_id, order_id) REFERENCES marketplace_orders(account_id, external_id) ON DELETE CASCADE,
    FOREIGN KEY (account_id, product_id) REFERENCES marketplace_products(account_id, external_id)
);

CREATE TABLE IF NOT EXISTS marketplace_promotions (
    account_id UUID NOT NULL REFERENCES marketplace_sellers(account_id) ON DELETE CASCADE,
    external_id TEXT NOT NULL,
    data JSONB NOT NULL,
    source TEXT NOT NULL,
    imported_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (account_id, external_id)
);

CREATE TABLE IF NOT EXISTS marketplace_sync_jobs (
    id UUID PRIMARY KEY,
    account_id UUID NOT NULL REFERENCES connected_marketplaces(account_id) ON DELETE CASCADE,
    domain TEXT NOT NULL CHECK (domain IN ('products', 'orders', 'all')),
    source TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'failed')),
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    imported INTEGER,
    error_code TEXT,
    error_message TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS marketplace_sync_running_idx
    ON marketplace_sync_jobs (account_id) WHERE status = 'running';
CREATE INDEX IF NOT EXISTS marketplace_sync_history_idx
    ON marketplace_sync_jobs (account_id, started_at DESC, id DESC);

CREATE TABLE IF NOT EXISTS marketplace_sync_cursors (
    account_id UUID NOT NULL REFERENCES connected_marketplaces(account_id) ON DELETE CASCADE,
    domain TEXT NOT NULL CHECK (domain IN ('products', 'orders', 'promotions')),
    cursor TEXT NOT NULL,
    PRIMARY KEY (account_id, domain)
);
