CREATE TABLE wallets (
    id uuid PRIMARY KEY,
    role varchar(16) NOT NULL CHECK (role IN ('BUYER', 'MERCHANT')),
    label varchar(64) NOT NULL,
    initial_balance bigint NOT NULL CHECK (initial_balance BETWEEN 0 AND 1000000000000),
    balance bigint NOT NULL CHECK (balance BETWEEN 0 AND 1000000000000),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE payments (
    id uuid PRIMARY KEY,
    request_key varchar(128) NOT NULL UNIQUE CHECK (request_key ~ '^[A-Za-z0-9_-]{8,128}$'),
    buyer_wallet_id uuid NOT NULL REFERENCES wallets(id),
    merchant_wallet_id uuid NOT NULL REFERENCES wallets(id),
    amount bigint NOT NULL CHECK (amount BETWEEN 1 AND 1000000000),
    fault_mode varchar(32) NOT NULL CHECK (fault_mode IN ('NONE','AFTER_BUYER_DEBIT')),
    status varchar(16) NOT NULL CHECK (status IN ('PROCESSING','SUCCEEDED','REJECTED','ROLLED_BACK','FAILED')),
    execution_token uuid,
    result_code varchar(48),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    completed_at timestamptz,
    CHECK (buyer_wallet_id <> merchant_wallet_id),
    CHECK ((status = 'PROCESSING' AND execution_token IS NOT NULL AND completed_at IS NULL AND result_code IS NULL)
        OR (status <> 'PROCESSING' AND execution_token IS NULL AND completed_at IS NOT NULL AND result_code IS NOT NULL))
);
CREATE TABLE transfers (
    id uuid PRIMARY KEY,
    payment_id uuid NOT NULL UNIQUE REFERENCES payments(id),
    buyer_wallet_id uuid NOT NULL REFERENCES wallets(id),
    merchant_wallet_id uuid NOT NULL REFERENCES wallets(id),
    amount bigint NOT NULL CHECK (amount BETWEEN 1 AND 1000000000),
    buyer_balance_before bigint NOT NULL CHECK (buyer_balance_before BETWEEN 0 AND 1000000000000),
    buyer_balance_after bigint NOT NULL CHECK (buyer_balance_after BETWEEN 0 AND 1000000000000),
    merchant_balance_before bigint NOT NULL CHECK (merchant_balance_before BETWEEN 0 AND 1000000000000),
    merchant_balance_after bigint NOT NULL CHECK (merchant_balance_after BETWEEN 0 AND 1000000000000),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK (buyer_wallet_id <> merchant_wallet_id),
    CHECK (buyer_balance_before - buyer_balance_after = amount),
    CHECK (merchant_balance_after - merchant_balance_before = amount)
);
CREATE TABLE payment_attempts (
    id uuid PRIMARY KEY,
    payment_id uuid NOT NULL REFERENCES payments(id),
    request_id uuid NOT NULL UNIQUE,
    kind varchar(16) NOT NULL CHECK (kind IN ('EXECUTE','REPLAY','CONFLICT','RECONCILE')),
    execution_token uuid,
    request_payload jsonb NOT NULL CHECK (jsonb_typeof(request_payload) = 'object'),
    outcome varchar(24) NOT NULL CHECK (outcome IN ('STARTED','SUCCEEDED','REJECTED','ROLLED_BACK','FAILED','REPLAYED','IN_PROGRESS','KEY_CONFLICT','UNCONFIRMED','RECONCILED')),
    error_code varchar(48),
    observed_payment_status varchar(16) NOT NULL CHECK (observed_payment_status IN ('PROCESSING','SUCCEEDED','REJECTED','ROLLED_BACK','FAILED')),
    instance_id varchar(32) NOT NULL,
    stages jsonb NOT NULL CHECK (jsonb_typeof(stages) = 'array'),
    started_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    finished_at timestamptz,
    CHECK ((outcome IN ('STARTED','UNCONFIRMED') AND finished_at IS NULL)
        OR (outcome NOT IN ('STARTED','UNCONFIRMED') AND finished_at IS NOT NULL))
);
CREATE INDEX payments_created_idx ON payments(created_at DESC, id DESC);
CREATE INDEX payments_status_idx ON payments(status, created_at);
CREATE INDEX payments_buyer_idx ON payments(buyer_wallet_id);
CREATE INDEX payments_merchant_idx ON payments(merchant_wallet_id);
CREATE INDEX attempts_payment_idx ON payment_attempts(payment_id, started_at DESC, id DESC);
CREATE INDEX transfers_buyer_idx ON transfers(buyer_wallet_id);
CREATE INDEX transfers_merchant_idx ON transfers(merchant_wallet_id);
