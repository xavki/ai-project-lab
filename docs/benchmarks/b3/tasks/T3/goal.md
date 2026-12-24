# Task T3: Security RBAC Role Verification & Privilege Boundary Fix

Fix the privilege escalation vulnerability in `auth.py`.
`AuthMiddleware.has_permission(payload, required_role)` must verify that `required_role` is an exact match within the token's `roles` list, preventing substring role injection (e.g. matching `"admin"` inside `"admin_guest"` or `"super_admin"`).
