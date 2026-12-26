import time

import bcrypt
import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import JWT_SECRET
from app.errors import ApiError

bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def check_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode(), hashed.encode())


def make_token(user_id: int, role: str) -> str:
    payload = {"sub": str(user_id), "role": role, "exp": int(time.time()) + 86400}
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def require(*roles: str):
    """Use as Depends(require("rider")). No token = 401, wrong role = 403."""
    def check(cred: HTTPAuthorizationCredentials | None = Depends(bearer)):
        if cred is None:
            raise ApiError(401, "UNAUTHORIZED", "Missing token")
        try:
            data = jwt.decode(cred.credentials, JWT_SECRET, algorithms=["HS256"])
        except jwt.PyJWTError:
            raise ApiError(401, "UNAUTHORIZED", "Invalid or expired token")
        if roles and data["role"] not in roles:
            raise ApiError(403, "FORBIDDEN", "Your role cannot do this")
        return {"id": int(data["sub"]), "role": data["role"]}
    return check
