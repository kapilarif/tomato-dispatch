from fastapi.testclient import TestClient

from app.main import app


def test_auth_and_eval_hook():
    with TestClient(app) as c:
        body = {"email": f"a{id(c)}@x.com", "password": "password123", "role": "customer"}
        first = c.post("/api/auth/register", json=body)
        assert first.status_code == 201
        assert c.post("/api/auth/register", json=body).json()["error"]["code"] == "EMAIL_TAKEN"
        assert c.post("/api/auth/register", json={**body, "role": "admin"}).status_code == 422
        assert c.get("/api/auth/me").status_code == 401
        token = first.json()["token"]
        assert c.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).json()["role"] == "customer"
        assert c.post("/api/auth/login", json={**body, "password": "wrongpass1"}).status_code == 401
        actors = c.post("/api/eval/actors", json={
            "riders": 2, "restaurants": 1, "customers": 1,
            "near": {"lat": 11.0, "lng": 77.0}, "rider_capacity": 2,
        }).json()
        assert len(actors["riders"]) == 2 and actors["riders"][0]["capacity"] == 2
