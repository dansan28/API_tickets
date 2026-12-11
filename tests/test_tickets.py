import pytest

from app.models import Role


def create_ticket(client, headers, title="No funciona la impresora", priority="medium"):
    r = client.post(
        "/tickets",
        json={"title": title, "description": "Detalle del problema", "priority": priority},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def actors(make_user):
    """Un usuario dueño, otro usuario, dos técnicos y un admin."""
    return {
        "owner": make_user(),
        "other": make_user(),
        "tech": make_user(Role.TECHNICIAN),
        "tech2": make_user(Role.TECHNICIAN),
        "admin": make_user(Role.ADMIN),
    }


def h(actors, name):
    return actors[name][1]


def test_user_only_sees_own_tickets(client, actors):
    mine = create_ticket(client, h(actors, "owner"))
    create_ticket(client, h(actors, "other"), title="Ticket ajeno")

    r = client.get("/tickets", headers=h(actors, "owner"))
    assert r.status_code == 200
    assert [t["id"] for t in r.json()["items"]] == [mine["id"]]
    assert r.json()["total"] == 1

    # El ticket ajeno responde 404, no 403, para no revelar que existe.
    assert client.get(f"/tickets/{mine['id']}", headers=h(actors, "other")).status_code == 404
    r = client.patch(
        f"/tickets/{mine['id']}", json={"title": "hackeado"}, headers=h(actors, "other")
    )
    assert r.status_code == 404


def test_new_ticket_defaults(client, actors):
    t = create_ticket(client, h(actors, "owner"))
    assert t["status"] == "open"
    assert t["assigned_to_id"] is None
    assert t["created_by_id"] == actors["owner"][0].id


def test_user_can_edit_text_but_not_status(client, actors):
    t = create_ticket(client, h(actors, "owner"))
    url = f"/tickets/{t['id']}"
    r = client.patch(url, json={"title": "Nuevo título"}, headers=h(actors, "owner"))
    assert r.status_code == 200
    assert r.json()["title"] == "Nuevo título"

    r = client.patch(url, json={"status": "resolved"}, headers=h(actors, "owner"))
    assert r.status_code == 403
    r = client.patch(url, json={"priority": "urgent"}, headers=h(actors, "owner"))
    assert r.status_code == 403


def test_unknown_fields_rejected(client, actors):
    t = create_ticket(client, h(actors, "owner"))
    r = client.patch(
        f"/tickets/{t['id']}",
        json={"created_by_id": actors["other"][0].id},
        headers=h(actors, "admin"),
    )
    assert r.status_code == 422


def test_technician_queue_and_claim(client, actors):
    t1 = create_ticket(client, h(actors, "owner"), title="Uno")
    t2 = create_ticket(client, h(actors, "other"), title="Dos")

    # La cola sin asignar es visible para ambos técnicos.
    r = client.get("/tickets", headers=h(actors, "tech"))
    assert {t["id"] for t in r.json()["items"]} == {t1["id"], t2["id"]}

    r = client.post(f"/tickets/{t1['id']}/claim", headers=h(actors, "tech"))
    assert r.status_code == 200
    assert r.json()["assigned_to_id"] == actors["tech"][0].id
    assert r.json()["status"] == "in_progress"

    # El otro técnico ya no lo ve ni lo puede tomar.
    assert client.post(f"/tickets/{t1['id']}/claim", headers=h(actors, "tech2")).status_code == 404
    r = client.get("/tickets", headers=h(actors, "tech2"))
    assert [t["id"] for t in r.json()["items"]] == [t2["id"]]

    # Un usuario normal no puede tomar tickets.
    assert client.post(f"/tickets/{t2['id']}/claim", headers=h(actors, "other")).status_code == 403


def test_claim_twice_conflicts(client, actors):
    t = create_ticket(client, h(actors, "owner"))
    assert client.post(f"/tickets/{t['id']}/claim", headers=h(actors, "tech")).status_code == 200
    assert client.post(f"/tickets/{t['id']}/claim", headers=h(actors, "tech")).status_code == 409


def test_technician_must_be_assigned_to_modify(client, actors):
    t = create_ticket(client, h(actors, "owner"))
    url = f"/tickets/{t['id']}"
    r = client.patch(url, json={"status": "in_progress"}, headers=h(actors, "tech"))
    assert r.status_code == 403

    client.post(f"{url}/claim", headers=h(actors, "tech"))
    r = client.patch(url, json={"priority": "high"}, headers=h(actors, "tech"))
    assert r.status_code == 200
    # El técnico no reescribe el texto del usuario.
    r = client.patch(url, json={"title": "Otro título"}, headers=h(actors, "tech"))
    assert r.status_code == 403


def test_status_workflow_and_resolved_at(client, actors):
    t = create_ticket(client, h(actors, "owner"))
    url = f"/tickets/{t['id']}"
    client.post(f"{url}/claim", headers=h(actors, "tech"))

    r = client.patch(url, json={"status": "resolved"}, headers=h(actors, "tech"))
    assert r.status_code == 200
    assert r.json()["resolved_at"] is not None

    # Reabrir limpia resolved_at.
    r = client.patch(url, json={"status": "in_progress"}, headers=h(actors, "tech"))
    assert r.json()["resolved_at"] is None

    client.patch(url, json={"status": "resolved"}, headers=h(actors, "tech"))
    r = client.patch(url, json={"status": "closed"}, headers=h(actors, "tech"))
    assert r.status_code == 200
    assert r.json()["resolved_at"] is not None

    # closed es final.
    r = client.patch(url, json={"status": "open"}, headers=h(actors, "admin"))
    assert r.status_code == 409


def test_invalid_transition(client, actors):
    t = create_ticket(client, h(actors, "owner"))
    r = client.patch(f"/tickets/{t['id']}", json={"status": "resolved"}, headers=h(actors, "admin"))
    assert r.status_code == 409


def test_user_cannot_edit_after_work_starts(client, actors):
    t = create_ticket(client, h(actors, "owner"))
    client.post(f"/tickets/{t['id']}/claim", headers=h(actors, "tech"))
    r = client.patch(f"/tickets/{t['id']}", json={"title": "Cambio"}, headers=h(actors, "owner"))
    assert r.status_code == 409


def test_admin_assignment(client, actors):
    t = create_ticket(client, h(actors, "owner"))
    url = f"/tickets/{t['id']}/assignment"
    tech_id = actors["tech"][0].id

    # Solo a técnicos.
    r = client.put(url, json={"assigned_to_id": actors["other"][0].id}, headers=h(actors, "admin"))
    assert r.status_code == 422
    # Solo el admin asigna.
    r = client.put(url, json={"assigned_to_id": tech_id}, headers=h(actors, "tech"))
    assert r.status_code == 403

    r = client.put(url, json={"assigned_to_id": tech_id}, headers=h(actors, "admin"))
    assert r.status_code == 200
    assert r.json()["assigned_to_id"] == tech_id
    assert client.get(f"/tickets/{t['id']}", headers=h(actors, "tech2")).status_code == 404


def test_comments_follow_ticket_visibility(client, actors):
    t = create_ticket(client, h(actors, "owner"))
    url = f"/tickets/{t['id']}/comments"
    r = client.post(url, json={"body": "¿Alguna novedad?"}, headers=h(actors, "owner"))
    assert r.status_code == 201
    r = client.post(url, json={"body": "Lo reviso"}, headers=h(actors, "tech"))
    assert r.status_code == 201

    assert client.get(url, headers=h(actors, "other")).status_code == 404
    r = client.get(url, headers=h(actors, "owner"))
    assert [c["body"] for c in r.json()] == ["¿Alguna novedad?", "Lo reviso"]


def test_delete_is_admin_only(client, actors):
    t = create_ticket(client, h(actors, "owner"))
    url = f"/tickets/{t['id']}"
    assert client.delete(url, headers=h(actors, "owner")).status_code == 403
    assert client.delete(url, headers=h(actors, "admin")).status_code == 204
    assert client.get(url, headers=h(actors, "admin")).status_code == 404


def test_filters_and_pagination(client, actors):
    for i in range(5):
        create_ticket(client, h(actors, "owner"), title=f"Ticket {i}", priority="low")
    create_ticket(client, h(actors, "owner"), title="Urgente", priority="urgent")

    r = client.get("/tickets", params={"priority": "urgent"}, headers=h(actors, "owner"))
    assert [t["title"] for t in r.json()["items"]] == ["Urgente"]

    r = client.get("/tickets", params={"limit": 2, "offset": 2}, headers=h(actors, "owner"))
    body = r.json()
    assert body["total"] == 6
    assert len(body["items"]) == 2

    r = client.get("/tickets", params={"limit": 500}, headers=h(actors, "owner"))
    assert r.status_code == 422
