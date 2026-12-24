from typing import Any


class AuthMiddleware:
    def __init__(self) -> None:
        pass

    def has_permission(self, payload: dict[str, Any], required_role: str) -> bool:
        roles = payload.get("roles")
        if not roles:
            return False
        if isinstance(roles, str):
            roles = [roles]
        if not isinstance(roles, list):
            return False
        return required_role in roles
