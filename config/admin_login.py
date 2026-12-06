"""Django admin sign-in through Shellui only, when ``ADMIN_SSO_ONLY`` is on.

With ``ADMIN_SSO_CLIENT_ID`` set and ``ADMIN_SSO_ONLY=true``, ``/admin/`` is "Connect with Shellui"
and nothing else: the password form is not shown and a posted password is refused, and a session
that ``shellui_django.admin_sso`` did not create for the configured issuer is signed out. Without
a client ID the local form is back, so removing the client ID is the break-glass path.
"""

from __future__ import annotations

from django.conf import settings
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth import logout
from django.core.exceptions import ValidationError
from django.shortcuts import redirect
from django.urls import reverse
from shellui_django.admin_sso.conf import admin_sso_config


def sso_only() -> dict | None:
    """The admin sign-in config when only Shellui sign-in is allowed, else None."""
    return admin_sso_config() if getattr(settings, 'ADMIN_SSO_ONLY', False) else None


class AdminLoginForm(AdminAuthenticationForm):
    @property
    def sso_only(self) -> bool:
        return bool(sso_only())

    def clean(self):
        if sso_only():
            # Check nothing, so no password is tried.
            raise ValidationError('Password sign-in is turned off here. Use Connect with Shellui.', code='sso_only')
        return super().clean()


class AdminSsoOnlyMiddleware:
    """Sign out a staff session under /admin/ that did not come from the Shellui sign-in."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        sso = sso_only()
        user = getattr(request, 'user', None)
        if (
            sso
            and request.path.startswith(reverse('admin:index'))
            and user is not None
            and user.is_authenticated
            and request.path != reverse('admin:logout')
        ):
            marker = request.session.get('shellui_admin_sso')
            if not (isinstance(marker, dict) and marker.get('iss') == sso['issuer']):
                logout(request)
                return redirect(reverse('admin:login'))
        return self.get_response(request)
