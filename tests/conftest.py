import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

# Configura el entorno ANTES de importar la app.
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/tickets_test"
)
os.environ.setdefault("JWT_SECRET", "test-secret-" + "x" * 40)

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.db import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Role, User  # noqa: E402
from app.security import create_access_token, hash_password  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session", autouse=True)
def migrated_db() -> Iterator[None]:
    """Aplica las migraciones reales (downgrade + upgrade también prueba el rollback)."""
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", os.environ["DATABASE_URL"])
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def clean_tables() -> Iterator[None]:
    yield
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE comments, tickets, users RESTART IDENTITY CASCADE"))


@pytest.fixture
def db() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c


Headers = dict[str, str]


@pytest.fixture
def make_user(db: Session) -> Callable[..., tuple[User, Headers]]:
    """Crea un usuario directo en la BD y devuelve (usuario, headers con su token)."""
    counter = {"n": 0}

    def _make(role: Role = Role.USER, name: str | None = None) -> tuple[User, Headers]:
        counter["n"] += 1
        user = User(
            email=f"{role}{counter['n']}@example.com",
            full_name=name or f"{role.title()} {counter['n']}",
            hashed_password=hash_password("password123"),
            role=role,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user, {"Authorization": f"Bearer {create_access_token(user.id)}"}

    return _make
