"""Django admin offers Connect with Shellui when admin sign-in is configured (shellui_django.admin_sso)."""

import re
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings

from apps.hosting.models import AccessStatus, CompanyHostingAccess

SSO = {
    'enabled': True,
    'issuer': 'https://id.example.com',
    'client_id': 'service-admin',
    'client_secret': 'test-client-secret',
    'jwks': None,
    'redirect_uri': '',
}


class AdminSsoWiringTests(TestCase):
    @override_settings(SHELLUI_ADMIN_SSO=SSO)
    def test_login_page_offers_shellui_first_and_keeps_the_password_form(self):
        body = self.client.get('/admin/login/').content.decode()
        self.assertIn('Connect with Shellui', body)
        self.assertIn('id="login-form"', body)
        self.assertLess(body.index('Connect with Shellui'), body.index('id="login-form"'))

    @override_settings(SHELLUI_ADMIN_SSO=SSO)
    def test_start_redirects_to_identity(self):
        response = self.client.get('/admin/sso/start/')
        self.assertEqual(response.status_code, 302)
        target = urlsplit(response['Location'])
        self.assertEqual(f'{target.scheme}://{target.netloc}{target.path}', 'https://id.example.com/oauth/authorize')
        self.assertEqual(parse_qs(target.query)['redirect_uri'], ['http://testserver/admin/sso/callback/'])

    @override_settings(SHELLUI_ADMIN_SSO={'enabled': False})
    def test_off_shows_only_the_password_form(self):
        self.assertNotIn('Connect with Shellui', self.client.get('/admin/login/').content.decode())
        self.assertEqual(self.client.get('/admin/sso/start/').status_code, 404)


ONLY = {**SSO, 'token_base_url': 'http://identity:8000'}


def _marker_session(client, user, issuer='https://id.example.com'):
    client.force_login(user)
    session = client.session
    session['shellui_admin_sso'] = {'iss': issuer}
    session.save()


@override_settings(SHELLUI_ADMIN_SSO=ONLY, ADMIN_SSO_ONLY=True)
class AdminSsoOnlyTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser('local', 'local@example.com', 'local-pass-123')

    def test_login_page_has_no_password_form(self):
        body = self.client.get('/admin/login/').content.decode()
        self.assertIn('Connect with Shellui', body)
        self.assertNotIn('id="login-form"', body)
        self.assertNotIn('name="password"', body)

    def test_a_correct_local_password_is_refused(self):
        response = self.client.post(
            '/admin/login/', {'username': 'local', 'password': 'local-pass-123', 'next': '/admin/'}
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertEqual(self.client.get('/admin/').status_code, 302)

    def test_a_local_staff_session_is_signed_out(self):
        self.client.force_login(self.user)
        response = self.client.get('/admin/')
        self.assertEqual(response.status_code, 302)
        self.assertIn('/admin/login/', response['Location'])
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_a_session_from_another_issuer_is_signed_out(self):
        _marker_session(self.client, self.user, issuer='https://other.example.com')
        self.assertEqual(self.client.get('/admin/').status_code, 302)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_a_shellui_session_gets_in_and_can_approve_access(self):
        access = CompanyHostingAccess.objects.create(company_id=6)
        self.assertEqual(access.status, AccessStatus.PENDING)
        _marker_session(self.client, self.user)
        self.assertEqual(self.client.get('/admin/').status_code, 200)
        form = self.client.get(f'/admin/hosting/companyhostingaccess/{access.pk}/change/')
        self.assertEqual(form.status_code, 200)
        self.assertIn('name="status"', form.content.decode())
        fields = {
            'company_id': 6,
            'status': AccessStatus.APPROVED,
            'requested_at_0': '2026-12-05',
            'requested_at_1': '10:00:00',
            'notes': 'Approved in Django admin',
        }
        response = self.client.post(f'/admin/hosting/companyhostingaccess/{access.pk}/change/', fields)
        self.assertEqual(response.status_code, 302)
        access.refresh_from_db()
        self.assertEqual(access.status, AccessStatus.APPROVED)

    @override_settings(ALLOWED_HOSTS=['eu.shellui.app'], HOSTING_APP_DOMAIN='eu.shellui.app')
    def test_admin_post_passes_csrf_on_its_own_origin_without_a_trusted_origin(self):
        # CSRF_TRUSTED_ORIGINS must not name the apps domain (hosting.E001), and same-origin needs no entry.
        client = Client(enforce_csrf_checks=True, HTTP_HOST='eu.shellui.app', HTTP_X_FORWARDED_PROTO='https')
        _marker_session(client, self.user)
        access = CompanyHostingAccess.objects.create(company_id=7)
        url = f'/admin/hosting/companyhostingaccess/{access.pk}/change/'
        page = client.get(url, secure=True).content.decode()
        token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page).group(1)
        response = client.post(
            url,
            {
                'csrfmiddlewaretoken': token,
                'company_id': 7,
                'status': AccessStatus.APPROVED,
                'requested_at_0': '2026-12-05',
                'requested_at_1': '10:00:00',
            },
            secure=True,
            HTTP_ORIGIN='https://eu.shellui.app',
        )
        self.assertEqual(response.status_code, 302)

    def test_start_still_redirects_to_identity(self):
        self.assertEqual(self.client.get('/admin/sso/start/').status_code, 302)


class AdminSsoOnlyOffTests(TestCase):
    @override_settings(SHELLUI_ADMIN_SSO=SSO, ADMIN_SSO_ONLY=False)
    def test_without_the_flag_the_password_form_stays(self):
        user = get_user_model().objects.create_superuser('local', 'local@example.com', 'local-pass-123')
        self.assertIn('id="login-form"', self.client.get('/admin/login/').content.decode())
        self.client.force_login(user)
        self.assertEqual(self.client.get('/admin/').status_code, 200)

    @override_settings(SHELLUI_ADMIN_SSO={'enabled': False}, ADMIN_SSO_ONLY=True)
    def test_without_a_client_id_the_local_form_is_back(self):
        body = self.client.get('/admin/login/').content.decode()
        self.assertIn('id="login-form"', body)
        self.assertNotIn('Connect with Shellui', body)
