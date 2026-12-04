from rest_framework.permissions import SAFE_METHODS, BasePermission

from apps.authapi.permissions import agent_may_write


class ActionsAdminPermission(BasePermission):
    """
    Authenticated principals only; personal access tokens with ``pat_ro`` are read-only.

    Agent callers are not company owners. ``full`` may write. ``ask`` may write
    only through ``POST /mcp`` after that call has consumed an approval.
    """

    def has_permission(self, request, view):
        user = request.user
        if not user or not getattr(user, 'is_authenticated', False):
            return False
        claims = getattr(user, 'claims', None) or {}
        if claims.get('pat_ro') is True and request.method not in SAFE_METHODS:
            return False
        if getattr(user, 'agent_id', None):
            access = str(claims.get('mcp_access') or 'read_only').strip().lower() or 'read_only'
            if request.method not in SAFE_METHODS and not agent_may_write(access):
                return False
        return True
