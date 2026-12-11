"""Crea (o promueve) el usuario admin inicial a partir de ADMIN_EMAIL y ADMIN_PASSWORD.

Uso: python -m scripts.create_admin
"""

import os

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Role, User
from app.security import hash_password


def main() -> None:
    email = os.environ["ADMIN_EMAIL"].lower()
    password = os.environ["ADMIN_PASSWORD"]
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(email=email, full_name="Admin", hashed_password=hash_password(password))
            db.add(user)
        user.role = Role.ADMIN
        db.commit()
        print(f"Admin listo: {email}")


if __name__ == "__main__":
    main()
