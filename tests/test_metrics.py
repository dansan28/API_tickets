from datetime import timedelta

from sqlalchemy import update

from app.models import Role, Ticket


def test_metrics_requires_admin(client, make_user):
    _, user_h = make_user()
    _, tech_h = make_user(Role.TECHNICIAN)
    assert client.get("/metrics/tickets", headers=user_h).status_code == 403
    assert client.get("/metrics/tickets", headers=tech_h).status_code == 403


def test_metrics_aggregates(client, make_user, db):
    owner, owner_h = make_user()
    tech, tech_h = make_user(Role.TECHNICIAN, name="Beto Técnico")
    make_user(Role.TECHNICIAN, name="Carla Técnica")  # sin tickets: debe salir en 0 (LEFT JOIN)
    _, admin_h = make_user(Role.ADMIN)

    ids = []
    for prio in ["high", "high", "low"]:
        r = client.post(
            "/tickets",
            json={"title": "Falla de red", "description": "x", "priority": prio},
            headers=owner_h,
        )
        ids.append(r.json()["id"])

    # Beto toma y resuelve el primero.
    client.post(f"/tickets/{ids[0]}/claim", headers=tech_h)
    client.patch(f"/tickets/{ids[0]}", json={"status": "resolved"}, headers=tech_h)
    # Fijamos created_at 3 h antes de resolved_at para que el promedio sea exacto.
    db.execute(
        update(Ticket)
        .where(Ticket.id == ids[0])
        .values(created_at=Ticket.resolved_at - timedelta(hours=3))
    )
    db.commit()
    client.post(f"/tickets/{ids[1]}/claim", headers=tech_h)

    r = client.get("/metrics/tickets", headers=admin_h)
    assert r.status_code == 200
    body = r.json()

    counts = {(m["status"], m["priority"]): m["total"] for m in body["by_status_priority"]}
    assert counts == {("open", "low"): 1, ("in_progress", "high"): 1, ("resolved", "high"): 1}
    # Orden: estado y luego prioridad (urgente primero).
    assert body["by_status_priority"][0]["status"] == "open"

    techs = {t["full_name"]: t for t in body["technicians"]}
    assert techs["Beto Técnico"]["open_tickets"] == 1
    assert techs["Beto Técnico"]["resolved_tickets"] == 1
    assert techs["Beto Técnico"]["avg_resolution_hours"] == 3.0
    assert techs["Carla Técnica"] == {
        "technician_id": techs["Carla Técnica"]["technician_id"],
        "full_name": "Carla Técnica",
        "open_tickets": 0,
        "resolved_tickets": 0,
        "avg_resolution_hours": None,
    }
