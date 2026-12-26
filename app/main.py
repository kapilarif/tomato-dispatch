import uuid
from contextlib import asynccontextmanager
from typing import Literal

import asyncpg
from fastapi import Depends, FastAPI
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
    # admin is deliberately not allowed: nobody can sign up as admin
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


@app.get("/health")
async def health():
    # no database call here, so uptime pings do not wake Neon
    return {"ok": True}


@app.post("/api/auth/register", status_code=201)
async def register(body: Register):
    try:
        user_id = await db.pool.fetchval(
            "INSERT INTO users (email, password_hash, role, capacity) VALUES ($1,$2,$3,$4) RETURNING id",
            body.email.lower(), auth.hash_password(body.password), body.role,
            2 if body.role == "rider" else None,
        )
    except asyncpg.UniqueViolationError:
        raise errors.ApiError(409, "EMAIL_TAKEN", "Email already registered")
    return {"id": user_id, "token": auth.make_token(user_id, body.role)}


@app.post("/api/auth/login")
async def login(body: Login):
    user = await db.pool.fetchrow(
        "SELECT id, role, password_hash FROM users WHERE email=$1", body.email.lower()
    )
    if not user or not user["password_hash"] or not auth.check_password(body.password, user["password_hash"]):
        raise errors.ApiError(401, "BAD_CREDENTIALS", "Wrong email or password")
    return {"id": user["id"], "token": auth.make_token(user["id"], user["role"])}


@app.get("/api/auth/me")
async def me(user=Depends(auth.require())):
    return user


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
                    capacity = body.rider_capacity if role == "rider" else None
                    user_id = await conn.fetchval(
                        "INSERT INTO users (email, role, capacity, lat, lng) VALUES ($1,$2,$3,$4,$5) RETURNING id",
                        f"{uuid.uuid4().hex}@eval.test", role, capacity, body.near.lat, body.near.lng,
                    )
                    actor = {"id": user_id, "token": auth.make_token(user_id, role)}
                    if role == "rider":
                        actor["capacity"] = capacity
                    out[key].append(actor)
        return out
