from rest_framework.permissions import BasePermission, SAFE_METHODS
from accounts.models import is_admin


class IsAdminRole(BasePermission):
    """Allows write operations only for admin-role users; read for everyone authed."""
    message = 'Only administrators may perform this action.'

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return request.user and request.user.is_authenticated
        return request.user and request.user.is_authenticated and is_admin(request.user)


class ManagerSelfScope(BasePermission):
    """Managers may only read their OWN transactions via the API."""
    message = 'You may only access your own sales records.'

    def has_object_permission(self, request, view, obj):
        if is_admin(request.user):
            return True
        recorded_by = getattr(obj, 'recorded_by', None)
        return recorded_by is not None and recorded_by == request.user
