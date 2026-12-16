CREATE TABLE IF NOT EXISTS demo_marketplace_imports (
    account_id UUID PRIMARY KEY REFERENCES farm_accounts(id) ON DELETE CASCADE,
    registered_on DATE NOT NULL,
    next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    attempts INTEGER NOT NULL DEFAULT 0,
    imported_at TIMESTAMPTZ,
    summary JSONB
);
CREATE INDEX IF NOT EXISTS demo_marketplace_pending_idx ON demo_marketplace_imports (next_attempt_at)
    WHERE imported_at IS NULL;
