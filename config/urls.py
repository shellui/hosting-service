"""URL configuration for hosting-service.

Platform routes (admin, API, docs, apex landing) apply on the root / reserved
hosts only. App subdomains are handled by ``HostedAppServeMiddleware`` so every
path — including ``/admin`` — serves the hosted SPA (React Router refreshes).
"""

from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.decorators.clickjacking import xframe_options_exempt
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)
from shellui_django.admin_sso.urls import admin_urlpatterns

from apps.actions.company_deletion_views import CompanyDeletionView
from apps.actions.scheduled_job_views import (
    ScheduledJobRunDetailView,
    ScheduledJobRunsView,
    ScheduledJobsView,
)
from apps.hosting.mcp_views import mcp_endpoint, oauth_protected_resource_metadata
from apps.hosting.serve import AppServeView

from . import views
from .service_signing import jwks_view

urlpatterns = [
    path('', views.root, name='root'),
    path('llms.txt', views.llms_txt, name='llms_txt'),
    path('.well-known/jwks.json', jwks_view, name='jwks'),
    path(
        '.well-known/oauth-protected-resource',
        oauth_protected_resource_metadata,
        name='mcp-oauth-protected-resource',
    ),
    path('mcp', mcp_endpoint, name='mcp'),
]
if getattr(settings, 'DJANGO_ADMIN_ENABLED', True):
    urlpatterns.extend(admin_urlpatterns(admin.site))
urlpatterns.extend([
    path('api/v1/actions/', include('apps.actions.urls')),
    path('api/v1/internal/company-deletions', CompanyDeletionView.as_view(), name='internal-company-deletions'),
    # Detail before ``<job>/runs`` so ``runs/<id>`` is not parsed as a job name.
    path('api/v1/scheduled-jobs', ScheduledJobsView.as_view(), name='scheduled-jobs'),
    path(
        'api/v1/scheduled-jobs/runs/<int:pk>',
        ScheduledJobRunDetailView.as_view(),
        name='scheduled-job-run',
    ),
    path(
        'api/v1/scheduled-jobs/<str:job>/runs',
        ScheduledJobRunsView.as_view(),
        name='scheduled-job-runs',
    ),
    path('hosting/v1/', include('apps.hosting.urls')),
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path(
        'api/docs/',
        xframe_options_exempt(SpectacularSwaggerView.as_view(url_name='schema')),
        name='swagger-ui',
    ),
    path(
        'api/docs/redoc/',
        xframe_options_exempt(SpectacularRedocView.as_view(url_name='schema')),
        name='redoc',
    ),
    # Fallback for app hosts if middleware is disabled. Excludes platform prefixes
    # so apex hosts keep admin / API / static on the URLConf above.
    re_path(
        r'^(?!hosting(?:/|$)|api(?:/|$)|admin(?:/|$)|static(?:/|$)|media(?:/|$)|llms\\.txt$)(?P<path>.*)$',
        AppServeView.as_view(),
        name='hosting-app-serve',
    ),
])

handler400 = 'config.errors.bad_request'
handler403 = 'config.errors.permission_denied'
handler404 = 'config.errors.page_not_found'
handler500 = 'config.errors.server_error'
