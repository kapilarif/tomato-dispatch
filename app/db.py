import asyncpg

from app.config import DATABASE_URL

pool: asyncpg.Pool | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            BIGSERIAL PRIMARY KEY,
    email         TEXT UNIQUE NOT NULL,
    password_hash TEXT,
    role          TEXT NOT NULL CHECK (role IN ('customer','restaurant','rider','admin')),
    capacity      INT CHECK (capacity > 0),
    lat           DOUBLE PRECISION,
    lng           DOUBLE PRECISION
);
"""


async def connect():
    global pool
    pool = await asyncpg.create_pool(DATABASE_URL, min_size=0, max_size=10)
    await pool.execute(SCHEMA)


async def close():
    await pool.close()
