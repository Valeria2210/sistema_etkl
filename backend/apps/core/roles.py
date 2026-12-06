from rest_framework.permissions import BasePermission


def role(user):
    if user.is_superuser:
        return "Admin"
    assigned = set(user.groups.values_list("name", flat=True))
    return next((r for r in ("Admin", "Gerente", "Cajero", "Marketing") if r in assigned), "Cliente")


def roles(*allowed):
    class RolePermission(BasePermission):
        def has_permission(self, request, view):
            return request.user.is_authenticated and role(request.user) in ("Admin", *allowed)
    return RolePermission


Team = roles("Gerente", "Cajero", "Marketing")
