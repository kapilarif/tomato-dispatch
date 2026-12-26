
import asyncpg

from app.config import DATABASE_URL

pool: asyncpg.Pool | None = None

SCHEMA = """
-- 1. Users: customers, restaurants, riders and admins
CREATE TABLE IF NOT EXISTS users (
    id            BIGSERIAL PRIMARY KEY,
    email         TEXT UNIQUE NOT NULL,
    password_hash TEXT,
    role          TEXT NOT NULL CHECK (
        role IN ('customer', 'restaurant', 'rider', 'admin')
    ),
    capacity      INT CHECK (capacity > 0),
    lat           DOUBLE PRECISION,
    lng           DOUBLE PRECISION
);

-- 2. Orders
CREATE TABLE IF NOT EXISTS orders (
    id                BIGSERIAL PRIMARY KEY,
    customer_id       BIGINT NOT NULL REFERENCES users(id),
    restaurant_id     BIGINT NOT NULL REFERENCES users(id),
    assigned_rider_id BIGINT REFERENCES users(id),
    total             NUMERIC(12, 2) NOT NULL CHECK (total >= 0),
    status            TEXT NOT NULL DEFAULT 'PLACED'
                      CHECK (status IN (
                          'PLACED', 'ACCEPTED', 'READY',
                          'PICKED_UP', 'DELIVERED', 'CANCELLED'
                      )),
    payment_status    TEXT NOT NULL DEFAULT 'PENDING'
                      CHECK (payment_status IN (
                          'PENDING', 'SUCCEEDED', 'FAILED'
                      )),
    idempotency_key   TEXT NOT NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (customer_id, idempotency_key)
);

-- 3. Rider locations
CREATE TABLE IF NOT EXISTS rider_locations (
    rider_id   BIGINT PRIMARY KEY REFERENCES users(id),
    lat        DOUBLE PRECISION NOT NULL,
    lng        DOUBLE PRECISION NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 4. Rider offers
CREATE TABLE IF NOT EXISTS rider_offers (
    id         BIGSERIAL PRIMARY KEY,
    order_id   BIGINT NOT NULL REFERENCES orders(id),
    rider_id   BIGINT NOT NULL REFERENCES users(id),
    status     TEXT NOT NULL DEFAULT 'PENDING'
               CHECK (status IN (
                   'PENDING', 'ACCEPTED', 'REJECTED', 'EXPIRED'
               )),
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (order_id, rider_id)
);

-- 5. Payment records
CREATE TABLE IF NOT EXISTS payments (
    id             BIGSERIAL PRIMARY KEY,
    order_id       BIGINT NOT NULL REFERENCES orders(id),
    webhook_event_id TEXT UNIQUE NOT NULL,
    amount         NUMERIC(12, 2) NOT NULL,
    status         TEXT NOT NULL DEFAULT 'SUCCEEDED',
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 6. Dispatch queue
CREATE TABLE IF NOT EXISTS dispatch_jobs (
    id         BIGSERIAL PRIMARY KEY,
    order_id   BIGINT NOT NULL REFERENCES orders(id),
    status     TEXT NOT NULL DEFAULT 'PENDING'
               CHECK (status IN ('PENDING', 'PROCESSING', 'DONE')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (order_id)
);

-- 7. Order tracking events
CREATE TABLE IF NOT EXISTS order_events (
    id         BIGSERIAL PRIMARY KEY,
    order_id   BIGINT NOT NULL REFERENCES orders(id),
    event_type TEXT NOT NULL,
    data       JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 8. Performance indexes
CREATE INDEX IF NOT EXISTS idx_orders_customer
    ON orders(customer_id);

CREATE INDEX IF NOT EXISTS idx_orders_status
    ON orders(status);

CREATE INDEX IF NOT EXISTS idx_offers_rider_status
    ON rider_offers(rider_id, status);

CREATE INDEX IF NOT EXISTS idx_dispatch_status
    ON dispatch_jobs(status);

CREATE INDEX IF NOT EXISTS idx_order_events_order
    ON order_events(order_id);
"""


async def connect():
    global pool
    pool = await asyncpg.create_pool(
        DATABASE_URL,
        min_size=0,
        max_size=10
    )
    await pool.execute(SCHEMA)


async def close():
    global pool
    if pool is not None:
        await pool.close()
        pool = None
