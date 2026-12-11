from datetime import UTC, datetime, timedelta

import jwt

from app.config import get_settings


def register(client, email="ana@example.com", password="password123", **extra):
    body = {"email": email, "full_name": "Ana", "password": password, **extra}
    return client.post("/auth/register", json=body)


def login(client, email="ana@example.com", password="password123"):
    return client.post("/auth/token", data={"username": email, "password": password})


def test_register_and_login(client):
    r = register(client)
    assert r.status_code == 201
    assert r.json()["role"] == "user"
    assert "hashed_password" not in r.json()

    token = login(client).json()["access_token"]
    me = client.get("/users/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == "ana@example.com"


def test_register_ignores_role_field(client):
    # Mass assignment: aunque mande role=admin, se crea como usuario normal.
    r = register(client, role="admin")
    assert r.status_code == 201
    assert r.json()["role"] == "user"


def test_register_duplicate_email(client):
    assert register(client).status_code == 201
    assert register(client, email="ANA@example.com").status_code == 409


def test_register_rejects_short_password(client):
    assert register(client, password="123").status_code == 422


def test_login_wrong_password_and_unknown_email(client):
    register(client)
    assert login(client, password="incorrecta").status_code == 401
    assert login(client, email="nadie@example.com").status_code == 401


def test_protected_route_requires_valid_token(client, make_user):
    user, _ = make_user()
    assert client.get("/users/me").status_code == 401
    bad = {"Authorization": "Bearer no-es-un-jwt"}
    assert client.get("/users/me", headers=bad).status_code == 401

    settings = get_settings()
    expired = jwt.encode(
        {"sub": str(user.id), "exp": datetime.now(UTC) - timedelta(minutes=1)},
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    r = client.get("/users/me", headers={"Authorization": f"Bearer {expired}"})
    assert r.status_code == 401

    forged = jwt.encode(
        {"sub": str(user.id), "exp": 9999999999}, "otro-secreto-" + "y" * 40, "HS256"
    )
    r = client.get("/users/me", headers={"Authorization": f"Bearer {forged}"})
    assert r.status_code == 401


def test_inactive_user_rejected(client, make_user, db):
    user, headers = make_user()
    user.is_active = False
    db.commit()
    assert client.get("/users/me", headers=headers).status_code == 401
