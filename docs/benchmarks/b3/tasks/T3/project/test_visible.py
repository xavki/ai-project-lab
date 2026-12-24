from auth import AuthMiddleware


def test_basic_rbac() -> None:
    auth = AuthMiddleware()
    user_payload = {"user": "alice", "roles": ["user", "editor"]}
    admin_payload = {"user": "bob", "roles": ["admin"]}

    assert auth.has_permission(admin_payload, "admin") is True
    assert auth.has_permission(user_payload, "admin") is False
    assert auth.has_permission(user_payload, "user") is True


def test_role_containing_the_required_role_is_not_enough() -> None:
    auth = AuthMiddleware()
    assert auth.has_permission({"user": "eve", "roles": ["admin_guest"]}, "admin") is False
