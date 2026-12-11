from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import text

from app.deps import DbSession, require_roles
from app.models import Role, User
from app.schemas import StatusPriorityCount, TechnicianWorkload, TicketMetrics

router = APIRouter(prefix="/metrics", tags=["metrics"])

# SQL escrito a mano a propósito: agregación con GROUP BY y un LEFT JOIN con FILTER.
BY_STATUS_PRIORITY_SQL = text(
    """
    SELECT status, priority, COUNT(*) AS total
    FROM tickets
    GROUP BY status, priority
    ORDER BY
        array_position(ARRAY['open', 'in_progress', 'resolved', 'closed'], status::text),
        array_position(ARRAY['urgent', 'high', 'medium', 'low'], priority::text)
    """
)

TECHNICIAN_WORKLOAD_SQL = text(
    """
    SELECT
        u.id AS technician_id,
        u.full_name,
        COUNT(t.id) FILTER (WHERE t.status IN ('open', 'in_progress')) AS open_tickets,
        COUNT(t.id) FILTER (WHERE t.status IN ('resolved', 'closed')) AS resolved_tickets,
        ROUND(
            (AVG(EXTRACT(EPOCH FROM (t.resolved_at - t.created_at)) / 3600)
                FILTER (WHERE t.resolved_at IS NOT NULL))::numeric,
            2
        )::float AS avg_resolution_hours
    FROM users u
    LEFT JOIN tickets t ON t.assigned_to_id = u.id
    WHERE u.role = 'technician' AND u.is_active
    GROUP BY u.id, u.full_name
    ORDER BY open_tickets DESC, u.full_name
    """
)


@router.get("/tickets", response_model=TicketMetrics)
def ticket_metrics(
    _: Annotated[User, Depends(require_roles(Role.ADMIN))], db: DbSession
) -> TicketMetrics:
    by_status = db.execute(BY_STATUS_PRIORITY_SQL).mappings().all()
    workload = db.execute(TECHNICIAN_WORKLOAD_SQL).mappings().all()
    return TicketMetrics(
        by_status_priority=[StatusPriorityCount(**row) for row in by_status],
        technicians=[TechnicianWorkload(**row) for row in workload],
    )
