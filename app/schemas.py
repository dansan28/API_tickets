from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models import Role, TicketPriority, TicketStatus


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Auth / usuarios ---
class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105 (no es un secreto)


class UserCreate(BaseModel):
    # Sin campo `role`: el registro público siempre crea usuarios normales.
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=128)


class UserOut(ORMModel):
    id: int
    email: EmailStr
    full_name: str
    role: Role
    is_active: bool
    created_at: datetime


class RoleUpdate(BaseModel):
    role: Role


# --- Tickets ---
class TicketCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=1, max_length=10_000)
    priority: TicketPriority = TicketPriority.MEDIUM


class TicketUpdate(BaseModel):
    """Campos editables. Qué campos puede tocar cada rol se valida en el router."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = Field(default=None, min_length=1, max_length=10_000)
    priority: TicketPriority | None = None
    status: TicketStatus | None = None


class TicketAssign(BaseModel):
    assigned_to_id: int | None


class TicketOut(ORMModel):
    id: int
    title: str
    description: str
    status: TicketStatus
    priority: TicketPriority
    created_by_id: int
    assigned_to_id: int | None
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None


class TicketPage(BaseModel):
    items: list[TicketOut]
    total: int
    limit: int
    offset: int


class CommentCreate(BaseModel):
    body: str = Field(min_length=1, max_length=5_000)


class CommentOut(ORMModel):
    id: int
    ticket_id: int
    author_id: int
    body: str
    created_at: datetime


# --- Métricas ---
class StatusPriorityCount(BaseModel):
    status: TicketStatus
    priority: TicketPriority
    total: int


class TechnicianWorkload(BaseModel):
    technician_id: int
    full_name: str
    open_tickets: int
    resolved_tickets: int
    avg_resolution_hours: float | None


class TicketMetrics(BaseModel):
    by_status_priority: list[StatusPriorityCount]
    technicians: list[TechnicianWorkload]
