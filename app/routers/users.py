from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select

from app.deps import CurrentUser, DbSession, require_roles
from app.models import Role, User
from app.schemas import RoleUpdate, UserOut

router = APIRouter(prefix="/users", tags=["users"])

AdminUser = Annotated[User, Depends(require_roles(Role.ADMIN))]


@router.get("/me", response_model=UserOut)
def read_me(user: CurrentUser) -> User:
    return user


@router.get("", response_model=list[UserOut])
def list_users(
    _: AdminUser,
    db: DbSession,
    role: Role | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[User]:
    stmt = select(User).order_by(User.id).limit(limit).offset(offset)
    if role is not None:
        stmt = stmt.where(User.role == role)
    return list(db.scalars(stmt))


@router.patch("/{user_id}/role", response_model=UserOut)
def change_role(user_id: int, data: RoleUpdate, admin: AdminUser, db: DbSession) -> User:
    if user_id == admin.id:
        # Evita que el último admin se quite el rol por accidente.
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No puedes cambiar tu propio rol")
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuario no encontrado")
    user.role = data.role
    db.commit()
    db.refresh(user)
    return user
