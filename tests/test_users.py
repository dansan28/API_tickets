from app.models import Role


def test_admin_changes_role(client, make_user):
    _, admin_h = make_user(Role.ADMIN)
    user, _ = make_user()
    r = client.patch(f"/users/{user.id}/role", json={"role": "technician"}, headers=admin_h)
    assert r.status_code == 200
    assert r.json()["role"] == "technician"


def test_admin_cannot_change_own_role(client, make_user):
    admin, admin_h = make_user(Role.ADMIN)
    r = client.patch(f"/users/{admin.id}/role", json={"role": "user"}, headers=admin_h)
    assert r.status_code == 400


def test_non_admin_cannot_manage_users(client, make_user):
    user, user_h = make_user()
    _, tech_h = make_user(Role.TECHNICIAN)
    assert client.get("/users", headers=user_h).status_code == 403
    r = client.patch(f"/users/{user.id}/role", json={"role": "admin"}, headers=tech_h)
    assert r.status_code == 403


def test_list_users_filtered_by_role(client, make_user):
    _, admin_h = make_user(Role.ADMIN)
    make_user(Role.TECHNICIAN)
    make_user(Role.TECHNICIAN)
    make_user()
    r = client.get("/users", params={"role": "technician"}, headers=admin_h)
    assert r.status_code == 200
    assert [u["role"] for u in r.json()] == ["technician", "technician"]
