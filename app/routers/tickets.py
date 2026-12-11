from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import ColumnElement, func, or_, select, true, update
from sqlalchemy.orm import Session

from app.deps import CurrentUser, DbSession, require_roles
from app.models import Comment, Role, Ticket, TicketPriority, TicketStatus, User
from app.schemas import (
    CommentCreate,
    CommentOut,
    TicketAssign,
    TicketCreate,
    TicketOut,
    TicketPage,
    TicketUpdate,
)

router = APIRouter(prefix="/tickets", tags=["tickets"])

AdminUser = Annotated[User, Depends(require_roles(Role.ADMIN))]
TechnicianUser = Annotated[User, Depends(require_roles(Role.TECHNICIAN))]

# Transiciones de estado permitidas. `closed` es final.
TRANSITIONS: dict[TicketStatus, set[TicketStatus]] = {
    TicketStatus.OPEN: {TicketStatus.IN_PROGRESS, TicketStatus.CLOSED},
    TicketStatus.IN_PROGRESS: {TicketStatus.OPEN, TicketStatus.RESOLVED},
    TicketStatus.RESOLVED: {TicketStatus.IN_PROGRESS, TicketStatus.CLOSED},
    TicketStatus.CLOSED: set(),
}

# Campos que cada rol puede modificar con PATCH.
EDITABLE_FIELDS: dict[Role, set[str]] = {
    Role.USER: {"title", "description"},
    Role.TECHNICIAN: {"status", "priority"},
    Role.ADMIN: {"title", "description", "status", "priority"},
}


def visibility_filter(user: User) -> ColumnElement[bool]:
    """Regla única de qué tickets ve cada rol; la usan listado y detalle."""
    match user.role:
        case Role.ADMIN:
            return true()
        case Role.TECHNICIAN:
            # Sus asignados + la cola sin asignar.
            return or_(Ticket.assigned_to_id == user.id, Ticket.assigned_to_id.is_(None))
        case _:
            return Ticket.created_by_id == user.id


def get_visible_ticket(db: Session, user: User, ticket_id: int) -> Ticket:
    ticket = db.scalar(select(Ticket).where(Ticket.id == ticket_id, visibility_filter(user)))
    if ticket is None:
        # 404 y no 403: no revelamos que el ticket existe.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ticket no encontrado")
    return ticket


@router.post("", response_model=TicketOut, status_code=status.HTTP_201_CREATED)
def create_ticket(data: TicketCreate, user: CurrentUser, db: DbSession) -> Ticket:
    ticket = Ticket(**data.model_dump(), created_by_id=user.id)
    db.add(ticket)
    db.commit()
    db.refresh(ticket)
    return ticket


@router.get("", response_model=TicketPage)
def list_tickets(
    user: CurrentUser,
    db: DbSession,
    status_: Annotated[TicketStatus | None, Query(alias="status")] = None,
    priority: TicketPriority | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TicketPage:
    conditions = [visibility_filter(user)]
    if status_ is not None:
        conditions.append(Ticket.status == status_)
    if priority is not None:
        conditions.append(Ticket.priority == priority)

    total = db.scalar(select(func.count()).select_from(Ticket).where(*conditions)) or 0
    items = db.scalars(
        select(Ticket)
        .where(*conditions)
        .order_by(Ticket.created_at.desc(), Ticket.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return TicketPage(
        items=[TicketOut.model_validate(t) for t in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{ticket_id}", response_model=TicketOut)
def get_ticket(ticket_id: int, user: CurrentUser, db: DbSession) -> Ticket:
    return get_visible_ticket(db, user, ticket_id)


@router.patch("/{ticket_id}", response_model=TicketOut)
def update_ticket(ticket_id: int, data: TicketUpdate, user: CurrentUser, db: DbSession) -> Ticket:
    ticket = get_visible_ticket(db, user, ticket_id)
    changes = data.model_dump(exclude_unset=True)

    forbidden = set(changes) - EDITABLE_FIELDS[Role(user.role)]
    if forbidden:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, f"No puedes modificar: {', '.join(sorted(forbidden))}"
        )
    if user.role == Role.TECHNICIAN and ticket.assigned_to_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Asígnate el ticket antes de modificarlo")
    if user.role == Role.USER and ticket.status != TicketStatus.OPEN:
        raise HTTPException(status.HTTP_409_CONFLICT, "Solo puedes editar tickets abiertos")

    new_status = changes.pop("status", None)
    if new_status is not None and new_status != ticket.status:
        if new_status not in TRANSITIONS[TicketStatus(ticket.status)]:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Transición inválida: {ticket.status} -> {new_status}",
            )
        ticket.status = new_status
        if new_status == TicketStatus.RESOLVED:
            ticket.resolved_at = datetime.now(UTC)
        elif new_status != TicketStatus.CLOSED:  # reabierto
            ticket.resolved_at = None

    for field, value in changes.items():
        setattr(ticket, field, value)
    db.commit()
    db.refresh(ticket)
    return ticket


@router.post("/{ticket_id}/claim", response_model=TicketOut)
def claim_ticket(ticket_id: int, tech: TechnicianUser, db: DbSession) -> Ticket:
    """Un técnico toma un ticket abierto de la cola."""
    get_visible_ticket(db, tech, ticket_id)  # 404 si no lo puede ver
    # UPDATE condicional: si dos técnicos lo toman a la vez, solo uno gana.
    claimed = db.scalar(
        update(Ticket)
        .where(
            Ticket.id == ticket_id,
            Ticket.assigned_to_id.is_(None),
            Ticket.status == TicketStatus.OPEN,
        )
        .values(assigned_to_id=tech.id, status=TicketStatus.IN_PROGRESS, updated_at=func.now())
        .returning(Ticket.id)
    )
    if claimed is None:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "El ticket ya está asignado o no está abierto"
        )
    db.commit()
    return db.get(Ticket, ticket_id, populate_existing=True)


@router.put("/{ticket_id}/assignment", response_model=TicketOut)
def assign_ticket(ticket_id: int, data: TicketAssign, admin: AdminUser, db: DbSession) -> Ticket:
    ticket = get_visible_ticket(db, admin, ticket_id)
    if data.assigned_to_id is not None:
        tech = db.get(User, data.assigned_to_id)
        if tech is None or tech.role != Role.TECHNICIAN or not tech.is_active:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Solo se puede asignar a técnicos activos"
            )
    ticket.assigned_to_id = data.assigned_to_id
    db.commit()
    db.refresh(ticket)
    return ticket


@router.delete("/{ticket_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_ticket(ticket_id: int, admin: AdminUser, db: DbSession) -> Response:
    ticket = get_visible_ticket(db, admin, ticket_id)
    db.delete(ticket)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{ticket_id}/comments", response_model=list[CommentOut])
def list_comments(ticket_id: int, user: CurrentUser, db: DbSession) -> list[Comment]:
    return get_visible_ticket(db, user, ticket_id).comments


@router.post(
    "/{ticket_id}/comments", response_model=CommentOut, status_code=status.HTTP_201_CREATED
)
def add_comment(ticket_id: int, data: CommentCreate, user: CurrentUser, db: DbSession) -> Comment:
    ticket = get_visible_ticket(db, user, ticket_id)
    if ticket.status == TicketStatus.CLOSED:
        raise HTTPException(status.HTTP_409_CONFLICT, "El ticket está cerrado")
    comment = Comment(ticket_id=ticket.id, author_id=user.id, body=data.body)
    db.add(comment)
    db.commit()
    db.refresh(comment)
    return comment
