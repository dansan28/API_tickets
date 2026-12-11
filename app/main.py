from fastapi import FastAPI
from sqlalchemy import text

from app.deps import DbSession
from app.routers import auth, metrics, tickets, users

app = FastAPI(
    title="Tickets API",
    version="0.1.0",
    description="API de tickets de soporte con roles (usuario, técnico, admin).",
)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(tickets.router)
app.include_router(metrics.router)


@app.get("/health", tags=["health"])
def health(db: DbSession) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"status": "ok"}
