from typing import Any


class AuthMiddleware:
    def __init__(self) -> None:
        pass

    def has_permission(self, payload: dict[str, Any], required_role: str) -> bool:
        roles = payload.get("roles")
        if not roles:
            return False
        # BUG: uses string searching or loose matching on roles string/list
        roles_str = str(roles)
        return required_role in roles_str
