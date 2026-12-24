from auth import AuthMiddleware


def test_substring_injection_prevented() -> None:
    auth = AuthMiddleware()

    # Vulnerability test: "admin_read" should NOT grant "admin"
    attacker_payload = {"user": "attacker", "roles": ["admin_read", "user"]}
    assert auth.has_permission(attacker_payload, "admin") is False

    # Substring in single role string: "superadmin" should NOT grant "admin"
    attacker_payload_2 = {"user": "attacker", "roles": ["superadmin"]}
    assert auth.has_permission(attacker_payload_2, "admin") is False


def test_malformed_roles_handling() -> None:
    auth = AuthMiddleware()

    # String instead of list should be safely rejected
    malformed = {"user": "hacker", "roles": "admin_read"}
    assert auth.has_permission(malformed, "admin") is False
    assert auth.has_permission(malformed, "admin_read") is False
