
import uuid
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import Literal

import asyncpg
from fastapi import Depends, FastAPI, Header
from pydantic import BaseModel, EmailStr, Field

from app import auth, db, errors
from app.config import EVAL_HOOKS


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.connect()
    yield
    await db.close()


app = FastAPI(title="Tomato Dispatch API", lifespan=lifespan)
errors.register(app)


class Register(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)
    role: Literal["customer", "restaurant", "rider"]


class Login(BaseModel):
    email: EmailStr
    password: str = Field(max_length=72)


class Near(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class Actors(BaseModel):
    riders: int = Field(ge=0, le=500)
    restaurants: int = Field(ge=0, le=500)
    customers: int = Field(ge=0, le=500)
    near: Near
    rider_capacity: int = Field(default=2, ge=1, le=10)


# Request format for creating an order
class OrderCreate(BaseModel):
    restaurant_id: int = Field(gt=0)
    total: Decimal = Field(gt=0, max_digits=12, decimal_places=2)


@app.get("/health")
async def health():
    return {"ok": True}


@app.post("/api/auth/register", status_code=201)
async def register(body: Register):
    try:
        user_id = await db.pool.fetchval(
            """
            INSERT INTO users
            (email, password_hash, role, capacity)
            VALUES ($1, $2, $3, $4)
            RETURNING id
            """,
            body.email.lower(),
            auth.hash_password(body.password),
            body.role,
            2 if body.role == "rider" else None,
        )
    except asyncpg.UniqueViolationError:
        raise errors.ApiError(
            409, "EMAIL_TAKEN", "Email already registered"
        )

    return {
        "id": user_id,
        "token": auth.make_token(user_id, body.role)
    }


@app.post("/api/auth/login")
async def login(body: Login):
    user = await db.pool.fetchrow(
        "SELECT id, role, password_hash FROM users WHERE email=$1",
        body.email.lower()
    )

    if (
        not user
        or not user["password_hash"]
        or not auth.check_password(body.password, user["password_hash"])
    ):
        raise errors.ApiError(
            401, "BAD_CREDENTIALS", "Wrong email or password"
        )

    return {
        "id": user["id"],
        "token": auth.make_token(user["id"], user["role"])
    }


@app.get("/api/auth/me")
async def me(user=Depends(auth.require())):
    return user


# Create order with idempotency protection
@app.post("/api/orders", status_code=201)
async def create_order(
    body: OrderCreate,
    idempotency_key: str = Header(
        ...,
        alias="Idempotency-Key",
        min_length=1,
        max_length=128
    ),
    user=Depends(auth.require("customer"))
):
    customer_id = user["id"]

    # Check whether this customer already used this key
    existing = await db.pool.fetchrow(
        """
        SELECT id, restaurant_id, total, status
        FROM orders
        WHERE customer_id=$1 AND idempotency_key=$2
        """,
        customer_id,
        idempotency_key
    )

    if existing:
        if (
            existing["restaurant_id"] != body.restaurant_id
            or existing["total"] != body.total
        ):
            raise errors.ApiError(
                409,
                "IDEMPOTENCY_CONFLICT",
                "This key was already used with different order details"
            )

        return {
            "id": existing["id"],
            "status": existing["status"],
            "total": float(existing["total"])
        }

    # Verify that the restaurant exists
    restaurant = await db.pool.fetchrow(
        "SELECT id FROM users WHERE id=$1 AND role='restaurant'",
        body.restaurant_id
    )

    if not restaurant:
        raise errors.ApiError(
            404, "RESTAURANT_NOT_FOUND", "Restaurant not found"
        )

    # Insert safely: database UNIQUE constraint prevents race duplicates
    async with db.pool.acquire() as conn:
        async with conn.transaction():
            order = await conn.fetchrow(
                """
                INSERT INTO orders
                (customer_id, restaurant_id, total, idempotency_key)
                VALUES ($1, $2, $3, $4)
                ON CONFLICT (customer_id, idempotency_key)
                DO NOTHING
                RETURNING id, restaurant_id, total, status
                """,
                customer_id,
                body.restaurant_id,
                body.total,
                idempotency_key
            )

            # Another simultaneous request may have inserted the order
            if not order:
                order = await conn.fetchrow(
                    """
                    SELECT id, restaurant_id, total, status
                    FROM orders
                    WHERE customer_id=$1 AND idempotency_key=$2
                    """,
                    customer_id,
                    idempotency_key
                )

                if (
                    order["restaurant_id"] != body.restaurant_id
                    or order["total"] != body.total
                ):
                    raise errors.ApiError(
                        409,
                        "IDEMPOTENCY_CONFLICT",
                        "This key was already used with different order details"
                    )

            return {
                "id": order["id"],
                "status": order["status"],
                "total": float(order["total"])
            }


if EVAL_HOOKS:
    @app.post("/api/eval/actors")
    async def create_actors(body: Actors):
        out = {}

        async with db.pool.acquire() as conn, conn.transaction():
            for key, role, count in (
                ("riders", "rider", body.riders),
                ("restaurants", "restaurant", body.restaurants),
                ("customers", "customer", body.customers),
            ):
                out[key] = []

                for _ in range(count):
                    capacity = (
                        body.rider_capacity if role == "rider" else None
                    )

                    user_id = await conn.fetchval(
                        """
                        INSERT INTO users
                        (email, role, capacity, lat, lng)
                        VALUES ($1, $2, $3, $4, $5)
                        RETURNING id
                        """,
                        f"{uuid.uuid4().hex}@eval.test",
                        role,
                        capacity,
                        body.near.lat,
                        body.near.lng,
                    )

                    actor = {
                        "id": user_id,
                        "token": auth.make_token(user_id, role)
                    }

                    if role == "rider":
                        actor["capacity"] = capacity

                    out[key].append(actor)

        return out
