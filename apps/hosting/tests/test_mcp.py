"""Shellui MCP endpoint and OpenAPI exposure."""

from __future__ import annotations

import json
import uuid
from unittest.mock import patch

import jwt
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from shellui_django.mcp.internal import InternalAssertionError

from apps.hosting.tests.signing_helpers import MCP_SIGNING_TEST_SETTINGS
from apps.hosting.mcp_revocation import _agents_cache_key, _cache_key, _unavailable_key


def _clear_revocation_cache(company_id: int = 42) -> None:
    from django.core.cache import cache

    for cid in (None, company_id):
        cache.delete(_cache_key(cid))
        cache.delete(_unavailable_key(cid))
        cache.delete(_agents_cache_key(cid))


def _agent_token(
    *,
    secret: str = 'test-secret',
    agent_id: str | None = None,
    company_id: int = 42,
    mcp_access: str = 'read_only',
    mcp_read: str = 'safe',
    mcp_destructive: bool = False,
    scope: str = 'hosting',
    aud: str | list[str] = 'http://127.0.0.1/mcp',
    mcp_authority: str | None = None,
    global_company_id: str | None = None,
    global_agent_id: str | None = None,
    grant_version: int | None = 0,
    company_binding_version: int | None = None,
) -> str:
    agent_id = agent_id or str(uuid.uuid4())
    claims: dict = {
        'sub': f'agent:{agent_id}',
        'agent_id': agent_id,
        'company_id': company_id,
        'scope': scope,
        'mcp_access': mcp_access,
        'mcp_read': mcp_read,
        'mcp_destructive': mcp_destructive,
        'aud': aud,
        'exp': 2**31 - 1,
    }
    if mcp_authority is not None:
        claims['mcp_authority'] = mcp_authority
    if global_company_id is not None:
        claims['global_company_id'] = global_company_id
    if global_agent_id is not None:
        claims['global_agent_id'] = global_agent_id
    if grant_version is not None:
        claims['grant_version'] = grant_version
    if company_binding_version is not None:
        claims['company_binding_version'] = company_binding_version
    return jwt.encode(claims, secret, algorithm='HS256')


@override_settings(
    **MCP_SIGNING_TEST_SETTINGS,
    DEBUG=True,
    JWT_HS256_FALLBACK_SECRET='test-secret',
    ALLOW_JWT_HS256_FALLBACK=True,
    IDENTITY_AUDIENCE='',
    IDENTITY_ISSUER='',
    IDENTITY_JWKS_URL='http://jwks.test/.well-known/jwks.json',
    HOSTING_MCP_RESOURCE='http://127.0.0.1/mcp',
)
class McpEndpointTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.agent_id = str(uuid.uuid4())
        self.token = _agent_token(agent_id=self.agent_id)
        _clear_revocation_cache(42)
        self._revocation_ok = patch(
            'apps.hosting.mcp_revocation.fetch_revocation_payload',
            return_value={'revoked_agent_ids': []},
        )
        self._revocation_ok.start()
        self._delegated_live = patch(
            'apps.hosting.mcp_server.delegated_live_authority_state',
            return_value=('ok', True),
        )
        self._delegated_live.start()
        from apps.hosting import mcp_views

        mcp_views._server = None

    def tearDown(self):
        self._delegated_live.stop()
        self._revocation_ok.stop()

    def _rpc(self, method: str, params: dict | None = None, *, token: str | None = None):
        body = {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params or {}}
        return self.client.post(
            reverse('mcp'),
            data=json.dumps(body),
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {token or self.token}',
        )

    @patch('apps.authapi.authentication.get_jwks_client')
    def test_tools_list_excludes_internal_and_untagged(self, mock_jwks):
        mock_jwks.return_value.get_signing_key.return_value = None
        response = self._rpc('tools/list')
        self.assertEqual(response.status_code, 200)
        tools = response.json()['result']['tools']
        names = {t['name'] for t in tools}
        self.assertIn('hosting_list_apps', names)
        self.assertNotIn('hosting_v1_deploy_tokens_create', names)
        self.assertNotIn('hosting_v1_health_retrieve', names)
        self.assertNotIn('api_v1_internal_company_deletions_create', names)
        self.assertNotIn('hosting_v1_apps_deployments_upload_update', names)
        self.assertIn('hosting_create_apps_deployments_artifact_upload_url', names)
        self.assertIn('hosting_create_apps_deployments_artifact_upload_complete', names)
        self.assertIn('hosting_list_apps_domains', names)

    @patch('apps.authapi.authentication.get_jwks_client')
    def test_wrong_service_scope_forbidden(self, mock_jwks):
        mock_jwks.return_value.get_signing_key.return_value = None
        token = _agent_token(scope='email')
        response = self._rpc('tools/list', token=token)
        self.assertEqual(response.status_code, 403)

    @patch('apps.authapi.authentication.get_jwks_client')
    def test_resource_audience_accepted(self, mock_jwks):
        mock_jwks.return_value.get_signing_key.return_value = None
        token = _agent_token(aud='http://127.0.0.1/mcp')
        response = self._rpc('tools/list', token=token)
        self.assertEqual(response.status_code, 200)

    @patch('apps.authapi.authentication.get_jwks_client')
    def test_staff_user_jwt_refused_on_mcp(self, mock_jwks):
        mock_jwks.return_value.get_signing_key.return_value = None
        token = jwt.encode(
            {
                'sub': '99',
                'user_id': 99,
                'company_id': 42,
                'exp': 2**31 - 1,
                'user_metadata': {'is_staff': True, 'is_company_owner': False},
            },
            'test-secret',
            algorithm='HS256',
        )
        response = self._rpc('tools/list', token=token)
        self.assertEqual(response.status_code, 401)

    @patch('apps.authapi.authentication.get_jwks_client')
    @override_settings(
        HOSTING_MCP_RESOURCE='',
        HOSTING_PUBLIC_URL='https://hosting.example.com',
    )
    def test_public_url_resource_aud_before_request_host(self, mock_jwks):
        mock_jwks.return_value.get_signing_key.return_value = None
        token = _agent_token(aud='https://hosting.example.com/mcp')
        response = self._rpc('tools/list', token=token)
        self.assertEqual(response.status_code, 200)

    @patch('apps.authapi.authentication.get_jwks_client')
    def test_agent_cannot_create_deploy_token_via_api(self, mock_jwks):
        mock_jwks.return_value.get_signing_key.return_value = None
        token = _agent_token(mcp_access='full')
        response = self.client.post(
            '/hosting/v1/deploy-tokens',
            data={'name': 'ci'},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {token}',
        )
        self.assertEqual(response.status_code, 401)

    @patch('apps.authapi.authentication.get_jwks_client')
    @override_settings(IDENTITY_SERVICE_URL='http://identity.test')
    @patch('apps.hosting.mcp_identity.parse_trusted_revocation_poll_response', side_effect=InternalAssertionError('Invalid'))
    @patch('apps.hosting.mcp_identity.requests.get')
    @patch('apps.hosting.mcp_identity.build_mcp_revocation_assertion', return_value='rev-assertion')
    def test_revocation_list_bad_signature_fail_closed(self, _mock_assert, mock_get, _mock_trusted, mock_jwks):
        mock_jwks.return_value.get_signing_key.return_value = None
        self._revocation_ok.stop()
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = {
            'revoked_agent_ids': [],
            'revocation_assertion': 'bad-signature',
        }
        mock_get.return_value.raise_for_status = lambda: None
        _clear_revocation_cache(42)
        response = self._rpc('tools/list')
        self._revocation_ok.start()
        self.assertEqual(response.status_code, 403)

    @patch('apps.authapi.authentication.get_jwks_client')
    def test_legacy_shared_audience_rejected(self, mock_jwks):
        mock_jwks.return_value.get_signing_key.return_value = None
        token = _agent_token(aud='shellui-mcp')
        response = self._rpc('tools/list', token=token)
        self.assertEqual(response.status_code, 401)

    @patch('apps.authapi.authentication.get_jwks_client')
    def test_revocation_poll_failure_denies_mcp(self, mock_jwks):
        mock_jwks.return_value.get_signing_key.return_value = None
        self._revocation_ok.stop()
        with patch('apps.hosting.mcp_revocation.fetch_revocation_payload', return_value=None):
            response = self._rpc('tools/list')
        self._revocation_ok.start()
        self.assertEqual(response.status_code, 403)

    @patch('apps.authapi.authentication.get_jwks_client')
    @override_settings(IDENTITY_SERVICE_URL='http://identity.test')
    @patch('apps.hosting.mcp_identity.parse_trusted_revocation_poll_response', return_value=(frozenset(), 30, []))
    @patch('apps.hosting.mcp_identity.build_mcp_revocation_assertion', return_value='signed-revocation-assertion')
    @patch('apps.hosting.mcp_identity.requests.get')
    def test_revocation_poll_sends_signed_assertion(self, mock_get, _mock_assertion, _mock_trusted, mock_jwks):
        mock_jwks.return_value.get_signing_key.return_value = None
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = {'revoked_agent_ids': []}
        mock_get.return_value.raise_for_status = lambda: None
        from apps.hosting.mcp_identity import fetch_revocation_payload

        fetch_revocation_payload()
        mock_get.assert_called_once()
        headers = mock_get.call_args.kwargs.get('headers') or {}
        self.assertEqual(headers.get('Authorization'), 'Bearer signed-revocation-assertion')

    @patch('apps.authapi.authentication.get_jwks_client')
    def test_revoked_agent_refused(self, mock_jwks):
        mock_jwks.return_value.get_signing_key.return_value = None
        from django.core.cache import cache

        cache.set(_cache_key(42), [self.agent_id], timeout=60)
        with patch('apps.hosting.mcp_revocation.blocked_agent_ids', return_value={self.agent_id}):
            response = self._rpc('tools/list')
        self.assertEqual(response.status_code, 403)

    @patch('apps.authapi.authentication.get_jwks_client')
    def test_read_only_blocks_writes(self, mock_jwks):
        mock_jwks.return_value.get_signing_key.return_value = None
        response = self._rpc(
            'tools/call',
            {
                'name': 'hosting_create_preview',
                'arguments': {
                    'path': '/hosting/v1/preview',
                    'method': 'POST',
                    'body': {'app_version': '1.0.0', 'shellui_version': '0.2.0'},
                },
            },
        )
        payload = response.json()['result']
        self.assertTrue(payload.get('isError'))

    @patch('apps.authapi.authentication.get_jwks_client')
    @override_settings(IDENTITY_SERVICE_URL='http://identity.test')
    @patch('apps.hosting.mcp_identity.requests.post')
    def test_approval_identity_failure_fail_closed(self, mock_post, mock_jwks):
        mock_jwks.return_value.get_signing_key.return_value = None
        mock_post.return_value.status_code = 404
        token = _agent_token(mcp_access='ask')
        response = self._rpc(
            'tools/call',
            {
                'name': 'hosting_create_preview',
                'arguments': {
                    'path': '/hosting/v1/preview',
                    'method': 'POST',
                    'body': {'app_version': '1.0.0', 'shellui_version': '0.2.0'},
                },
            },
            token=token,
        )
        payload = response.json()['result']
        self.assertTrue(payload.get('isError'))
        self.assertNotIn('meta', payload)

    @patch('apps.authapi.authentication.get_jwks_client')
    def test_approved_ask_write_succeeds_on_mcp_and_direct_rest_refuses_it(self, mock_jwks):
        mock_jwks.return_value.get_signing_key.return_value = None
        from apps.hosting.models import AccessStatus, App, CompanyHostingAccess

        CompanyHostingAccess.objects.create(company_id=42, status=AccessStatus.APPROVED)
        token = _agent_token(agent_id=self.agent_id, mcp_access='ask')
        direct = self.client.post(
            '/hosting/v1/apps',
            data=json.dumps({'name': 'ask-direct', 'display_name': 'Direct'}),
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {token}',
        )
        self.assertIn(direct.status_code, (401, 403), direct.content)
        self.assertFalse(App.objects.filter(company_id=42, name='ask-direct').exists())

        def _approved(payload, use_mcp_approval_protocol=True):
            payload['approval_id'] = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'
            return 'approved'

        from apps.hosting import mcp_views

        with (
            patch('apps.hosting.mcp_views.approval_state', _approved),
            patch('apps.hosting.mcp_views.consume_approval', return_value=True),
        ):
            mcp_views._server = None
            response = self._rpc(
                'tools/call',
                {
                    'name': 'hosting_create_apps',
                    'arguments': {'name': 'ask-created', 'display_name': 'Created'},
                },
                token=token,
            )
        self.assertEqual(response.status_code, 200, response.content)
        result = response.json()['result']
        self.assertFalse(result.get('isError'), result)
        body = json.loads(result['content'][0]['text'])
        self.assertEqual(body['name'], 'ask-created')
        self.assertTrue(App.objects.filter(company_id=42, name='ask-created').exists())

    def _rpc_with_approval(self, name, arguments, *, consumed):
        from apps.hosting import mcp_views

        def _approved(payload, use_mcp_approval_protocol=True):
            payload['approval_id'] = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'
            return 'approved'

        token = _agent_token(agent_id=self.agent_id, mcp_access='ask')
        with (
            patch('apps.hosting.mcp_views.approval_state', _approved),
            patch('apps.hosting.mcp_views.consume_approval', return_value=consumed),
        ):
            mcp_views._server = None
            try:
                return self._rpc(
                    'tools/call',
                    {'name': name, 'arguments': arguments},
                    token=token,
                )
            finally:
                mcp_views._server = None

    @patch('apps.authapi.authentication.get_jwks_client')
    def test_approved_delete_app(self, mock_jwks):
        mock_jwks.return_value.get_signing_key.return_value = None
        from apps.hosting.models import App

        app = App.objects.create(
            name='ask-delete',
            slug='ask-delete',
            company_id=42,
            display_name='Delete me',
            created_by_id=0,
        )
        response = self._rpc_with_approval(
            'hosting_delete_apps',
            {'app_ref': app.slug},
            consumed=True,
        )
        self.assertEqual(response.status_code, 200, response.content)
        result = response.json()['result']
        self.assertFalse(result.get('isError'), result)
        self.assertFalse(App.objects.filter(pk=app.pk).exists())

    @patch('apps.authapi.authentication.get_jwks_client')
    def test_approved_create_preview(self, mock_jwks):
        mock_jwks.return_value.get_signing_key.return_value = None
        from apps.hosting.models import AccessStatus, App, CompanyHostingAccess

        CompanyHostingAccess.objects.create(company_id=42, status=AccessStatus.APPROVED)
        response = self._rpc_with_approval(
            'hosting_create_preview',
            {
                'display_name': 'Approved preview',
                'app_version': '1.2.3',
                'shellui_version': '0.5.0',
            },
            consumed=True,
        )
        self.assertEqual(response.status_code, 200, response.content)
        result = response.json()['result']
        self.assertFalse(result.get('isError'), result)
        body = json.loads(result['content'][0]['text'])
        self.assertTrue(body['slug'])
        self.assertTrue(App.objects.filter(company_id=42, slug=body['slug']).exists())

    @patch('apps.authapi.authentication.get_jwks_client')
    def test_consume_approval_false_does_not_run_the_write(self, mock_jwks):
        mock_jwks.return_value.get_signing_key.return_value = None
        from apps.hosting.models import App

        app = App.objects.create(
            name='ask-kept',
            slug='ask-kept',
            company_id=42,
            display_name='Keep me',
            created_by_id=0,
        )
        response = self._rpc_with_approval(
            'hosting_delete_apps',
            {'app_ref': app.slug},
            consumed=False,
        )
        self.assertEqual(response.status_code, 200, response.content)
        result = response.json()['result']
        self.assertTrue(result.get('isError'), result)
        self.assertTrue(App.objects.filter(pk=app.pk).exists())

    @patch('apps.authapi.authentication.get_jwks_client')
    def test_ask_action_rule_requires_a_consumed_approval(self, mock_jwks):
        mock_jwks.return_value.get_signing_key.return_value = None
        from apps.actions.models import ActionRule

        token = _agent_token(agent_id=self.agent_id, mcp_access='ask')
        arguments = {
            'name': 'Ask hook',
            'event_type': 'hosting.app.created',
            'url': 'https://example.com/hooks/ask',
        }
        direct = self.client.post(
            '/api/v1/actions/rules',
            data=json.dumps(arguments),
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {token}',
        )
        self.assertIn(direct.status_code, (401, 403), direct.content)
        self.assertFalse(ActionRule.objects.filter(name='Ask hook').exists())

        from apps.hosting import mcp_views

        with (
            patch('apps.hosting.mcp_identity.lookup_approval_state', return_value=None),
            patch('apps.hosting.mcp_views.create_approval_request', return_value={'id': 'abc'}),
        ):
            mcp_views._server = None
            pending = self._rpc(
                'tools/call',
                {'name': 'hosting_create_action_rules', 'arguments': arguments},
                token=token,
            )
        self.assertEqual(pending.status_code, 200, pending.content)
        self.assertTrue(pending.json()['result'].get('isError'))
        self.assertFalse(ActionRule.objects.filter(name='Ask hook').exists())

        def _approved(payload, use_mcp_approval_protocol=True):
            payload['approval_id'] = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'
            return 'approved'

        with (
            patch('apps.hosting.mcp_views.approval_state', _approved),
            patch('apps.hosting.mcp_views.consume_approval', return_value=True),
        ):
            mcp_views._server = None
            approved = self._rpc(
                'tools/call',
                {'name': 'hosting_create_action_rules', 'arguments': arguments},
                token=token,
            )
        self.assertEqual(approved.status_code, 200, approved.content)
        result = approved.json()['result']
        self.assertFalse(result.get('isError'), result)
        self.assertTrue(ActionRule.objects.filter(company_id=42, name='Ask hook').exists())

    @patch('apps.authapi.authentication.get_jwks_client')
    def test_ask_mode_requires_approval(self, mock_jwks):
        mock_jwks.return_value.get_signing_key.return_value = None
        token = _agent_token(mcp_access='ask')
        with (
            patch('apps.hosting.mcp_identity.lookup_approval_state', return_value=None),
            patch('apps.hosting.mcp_views.create_approval_request', return_value={'id': 'abc'}),
        ):
            response = self._rpc(
                'tools/call',
                {
                    'name': 'hosting_create_preview',
                    'arguments': {
                        'path': '/hosting/v1/preview',
                        'method': 'POST',
                        'body': {'app_version': '1.0.0', 'shellui_version': '0.2.0'},
                    },
                },
                token=token,
            )
        meta = response.json()['result'].get('meta') or {}
        self.assertEqual(meta.get('status'), 'pending')

    @patch('apps.authapi.authentication.get_jwks_client')
    def test_approval_executed_returns_error(self, mock_jwks):
        mock_jwks.return_value.get_signing_key.return_value = None
        token = _agent_token(mcp_access='ask')
        with patch('apps.hosting.mcp_views.approval_state', return_value='executed'):
            response = self._rpc(
                'tools/call',
                {
                    'name': 'hosting_create_preview',
                    'arguments': {
                        'path': '/hosting/v1/preview',
                        'method': 'POST',
                        'body': {'app_version': '1.0.0', 'shellui_version': '0.2.0'},
                    },
                },
                token=token,
            )
        self.assertEqual(response.status_code, 200)
        payload = response.json()['result']
        self.assertTrue(payload.get('isError'))
        self.assertEqual(payload['content'][0]['text'], 'Approval expired.')

    @patch('apps.authapi.authentication.get_jwks_client')
    @override_settings(IDENTITY_SERVICE_URL='http://identity.test')
    @patch('apps.hosting.mcp_identity.requests.post')
    def test_tools_call_does_not_post_identity_call_logs(self, mock_post, mock_jwks):
        mock_jwks.return_value.get_signing_key.return_value = None
        mock_post.return_value.status_code = 201
        mock_post.return_value.json.return_value = {'id': 'appr-1', 'status': 'pending'}
        token = _agent_token(mcp_access='ask')
        with patch('apps.hosting.mcp_identity.lookup_approval_state', return_value=None):
            response = self._rpc(
                'tools/call',
                {
                    'name': 'hosting_create_preview',
                    'arguments': {
                        'path': '/hosting/v1/preview',
                        'method': 'POST',
                        'body': {'app_version': '1.0.0', 'shellui_version': '0.2.0'},
                    },
                },
                token=token,
            )
        self.assertEqual(response.status_code, 200)
        urls = [
            str(call.args[0]) if call.args else str(call.kwargs.get('url', ''))
            for call in mock_post.call_args_list
        ]
        self.assertTrue(any('mcp-approval-requests' in url for url in urls))
        self.assertFalse(any('mcp-call-logs' in url for url in urls))

    @patch('apps.authapi.authentication.get_jwks_client')
    @patch('apps.hosting.mcp_identity.requests.post')
    def test_read_tools_call_does_not_post_identity_call_logs(self, mock_post, mock_jwks):
        mock_jwks.return_value.get_signing_key.return_value = None
        response = self._rpc('tools/call', {'name': 'hosting_list_apps', 'arguments': {}})
        self.assertEqual(response.status_code, 200)
        payload = response.json()['result']
        self.assertFalse(payload.get('isError'), payload)
        urls = [
            str(call.args[0]) if call.args else str(call.kwargs.get('url', ''))
            for call in mock_post.call_args_list
        ]
        self.assertFalse(any('mcp-call-logs' in url for url in urls))
        mock_post.assert_not_called()

    @patch('apps.authapi.authentication.get_jwks_client')
    def test_global_delegated_profile_refused_before_mcp_dispatch(self, mock_jwks):
        mock_jwks.return_value.get_signing_key.return_value = None
        token = _agent_token(
            mcp_authority='global_delegated',
            global_company_id='01234567-89ab-cdef-0123-456789abcdef',
        )
        response = self._rpc('tools/list', token=token)
        self.assertEqual(response.status_code, 401)

    @patch('apps.authapi.authentication.get_jwks_client')
    def test_delegated_live_authority_failure_refused(self, mock_jwks):
        mock_jwks.return_value.get_signing_key.return_value = None
        token = _agent_token(
            mcp_authority='delegated',
            global_company_id='01234567-89ab-cdef-0123-456789abcdef',
            global_agent_id='fedcba98-7654-3210-fedc-ba9876543210',
            grant_version=1,
            company_binding_version=0,
        )
        with patch('apps.hosting.mcp_server.delegated_live_authority_state', return_value=('deny', False)):
            response = self._rpc('tools/list', token=token)
        self.assertEqual(response.status_code, 403)

    @patch('apps.authapi.authentication.get_jwks_client')
    def test_delegated_live_authority_unavailable_503(self, mock_jwks):
        from apps.hosting.mcp_live_authority import DELEGATED_AUTH_REASON_UNAVAILABLE

        mock_jwks.return_value.get_signing_key.return_value = None
        token = _agent_token(
            mcp_authority='delegated',
            global_company_id='01234567-89ab-cdef-0123-456789abcdef',
            global_agent_id='fedcba98-7654-3210-fedc-ba9876543210',
            grant_version=1,
            company_binding_version=0,
        )
        with patch(
            'apps.hosting.mcp_server.delegated_live_authority_state',
            return_value=(DELEGATED_AUTH_REASON_UNAVAILABLE, False),
        ):
            response = self._rpc('tools/list', token=token)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json().get('error'), 'service_unavailable')

    @patch('apps.authapi.authentication.get_jwks_client')
    def test_exchange_delegated_ask_mode_blocks_hosting_approval(self, mock_jwks):
        """Exchange-delegated regional tokens must not use hosting to create write approvals."""
        mock_jwks.return_value.get_signing_key.return_value = None
        token = _agent_token(
            mcp_access='ask',
            scope='hosting',
            mcp_authority='delegated',
            global_company_id='01234567-89ab-cdef-0123-456789abcdef',
            global_agent_id='fedcba98-7654-3210-fedc-ba9876543210',
            grant_version=1,
            company_binding_version=0,
        )
        with (
            patch('apps.hosting.mcp_identity.lookup_approval_state', return_value=None),
            patch('apps.hosting.mcp_identity.create_approval_request', return_value={'id': 'abc'}) as mock_create,
            patch('apps.hosting.mcp_revocation.delegated_live_authority_ok', return_value=True),
        ):
            response = self._rpc(
                'tools/call',
                {
                    'name': 'hosting_create_preview',
                    'arguments': {
                        'path': '/hosting/v1/preview',
                        'method': 'POST',
                        'body': {'app_version': '1.0.0', 'shellui_version': '0.2.0'},
                    },
                },
                token=token,
            )
        mock_create.assert_not_called()
        self.assertEqual(response.status_code, 200)
        payload = response.json()['result']
        self.assertTrue(payload.get('isError'))
        self.assertNotIn('meta', payload)

    @patch('apps.authapi.authentication.get_jwks_client')
    def test_deploy_token_list_never_returns_secrets(self, mock_jwks):
        mock_jwks.return_value.get_signing_key.return_value = None
        from apps.hosting.models import DeployToken
        from apps.hosting.deploy_tokens import hash_token, create_deploy_token

        create_deploy_token(company_id=42, name='ci', created_by_id=None)
        response = self._rpc(
            'tools/call',
            {
                'name': 'hosting_get_deploy_tokens',
                'arguments': {'path': '/hosting/v1/deploy-tokens', 'method': 'GET'},
            },
        )
        text = response.json()['result']['content'][0]['text']
        self.assertNotIn('"token"', text)
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            rows = parsed.get('result') or parsed
        else:
            rows = parsed
        if isinstance(rows, list):
            for row in rows:
                self.assertNotIn('token', row)
        self.assertNotIn(hash_token('shellui_dt_never'), text)
