import re
from pathlib import Path

import pytest
from django.contrib.staticfiles import finders
from django.core.management import call_command
from django.template.loader import get_template
from django.urls import Resolver404, resolve, reverse
from rest_framework.test import APIClient

from tests.factories import OrganizationFactory

ROOT = Path(__file__).resolve().parents[1]


def frontend_source(relative_path):
    return (ROOT / relative_path).read_text(encoding='utf-8')


def test_frontend_pages_are_public_html_views(client):
    login = client.get(reverse('frontend:login'))
    dashboard = client.get(reverse('frontend:dashboard'))

    assert login.status_code == 200
    assert dashboard.status_code == 200
    assert 'frontend/login.html' in [item.name for item in login.templates]
    assert 'frontend/dashboard.html' in [item.name for item in dashboard.templates]


def test_frontend_templates_exist():
    assert get_template('frontend/base.html')
    assert get_template('frontend/login.html')
    assert get_template('frontend/dashboard.html')


def test_login_and_dashboard_contain_required_controls(client):
    login = client.get('/app/login/').content.decode()
    dashboard = client.get('/app/').content.decode()

    assert 'name="username"' in login
    assert 'name="password"' in login
    assert 'id="organization-select"' in dashboard
    assert 'id="project-select"' in dashboard
    for section in ('Assets', 'Scans', 'Findings', 'Notifications', 'Audit Log'):
        assert section in dashboard


def test_finding_detail_contains_synchronized_transition_controls(client):
    dashboard = client.get('/app/').content.decode()

    for element_id in (
        'finding-panel',
        'transition-form',
        'transition-helper',
        'transition-resolution-field',
        'transition-risk-expiry-field',
        'transition-submit',
        'comments-list',
        'tasks-list',
    ):
        assert f'id="{element_id}"' in dashboard
    assert 'Select the next status' in dashboard
    assert 'Change status' in dashboard
    assert 'Assignment and deadline' in dashboard
    assert 'Comments' in dashboard
    assert 'Remediation tasks' in dashboard
    assert 'transition-resolution-field" class="conditional-field" hidden' in dashboard
    assert 'transition-risk-expiry-field" class="conditional-field" hidden' in dashboard


def test_finding_statuses_have_human_labels_and_enum_values(client):
    dashboard = client.get('/app/').content.decode()
    dashboard_js = frontend_source('static/frontend/js/dashboard.js')

    for status, label in (
        ('NEW', 'New'),
        ('CONFIRMED', 'Confirmed'),
        ('ASSIGNED', 'Assigned'),
        ('IN_PROGRESS', 'In progress'),
        ('FIXED', 'Fixed'),
        ('VERIFICATION', 'Verification'),
        ('CLOSED', 'Closed'),
        ('FALSE_POSITIVE', 'False positive'),
        ('ACCEPTED_RISK', 'Accepted risk'),
        ('REOPENED', 'Reopened'),
    ):
        assert f'value="{status}">{label}' in dashboard
        assert f'{status}: "{label}"' in dashboard_js


def test_remediation_task_statuses_have_english_labels():
    dashboard_js = frontend_source('static/frontend/js/dashboard.js')

    for status, label in (
        ('OPEN', 'Open'),
        ('IN_PROGRESS', 'In progress'),
        ('DONE', 'Done'),
        ('CANCELLED', 'Cancelled'),
    ):
        assert f'{status}: "{label}"' in dashboard_js


def test_finding_javascript_refreshes_full_detail_and_handles_conflicts():
    dashboard_js = frontend_source('static/frontend/js/dashboard.js')

    assert 'async function refreshFindingDetail(findingId)' in dashboard_js
    assert 'finding.available_transitions' in dashboard_js
    assert 'select.replaceChildren()' in dashboard_js
    assert 'refreshFindingDetail(findingId)' in dashboard_js
    assert 'This finding was changed by another user. The latest data has been loaded.' in dashboard_js
    assert 'reasonInput.required = showReason' in dashboard_js
    assert 'riskInput.required = showRiskExpiry' in dashboard_js


def test_frontend_static_ui_is_english_only():
    source_paths = (
        *sorted((ROOT / 'templates' / 'frontend').glob('*.html')),
        *sorted((ROOT / 'static' / 'frontend' / 'js').glob('*.js')),
        *sorted((ROOT / 'static' / 'frontend' / 'css').glob('*.css')),
        *sorted((ROOT / 'frontend').glob('*.py')),
    )
    sources = [path.read_text(encoding='utf-8') for path in source_paths]

    assert not re.search(r'[А-Яа-яЁё]', '\n'.join(sources))


def test_frontend_static_assets_are_collected(settings, tmp_path):
    settings.STATIC_ROOT = tmp_path / 'collected-static'

    call_command('collectstatic', interactive=False, verbosity=0, clear=True)

    for relative_path in (
        'frontend/css/app.css',
        'frontend/js/api.js',
        'frontend/js/auth.js',
        'frontend/js/dashboard.js',
    ):
        assert finders.find(relative_path)
        assert (settings.STATIC_ROOT / relative_path).is_file()


def test_frontend_contains_no_hardcoded_credentials_or_private_media(client):
    sources = [
        client.get('/app/login/').content.decode(),
        client.get('/app/').content.decode(),
        frontend_source('static/frontend/js/api.js'),
        frontend_source('static/frontend/js/auth.js'),
        frontend_source('static/frontend/js/dashboard.js'),
    ]
    combined = '\n'.join(sources)

    assert not re.search(r'eyJ[A-Za-z0-9_-]{20,}', combined)
    assert 'SecFlow-Demo-2026!' not in combined
    assert 'source_file' not in combined
    assert '/media/' not in combined


def test_frontend_javascript_uses_safe_demo_storage_and_apis():
    api_js = frontend_source('static/frontend/js/api.js')
    all_js = '\n'.join(
        frontend_source(path)
        for path in (
            'static/frontend/js/api.js',
            'static/frontend/js/auth.js',
            'static/frontend/js/dashboard.js',
        )
    )

    assert 'sessionStorage' in api_js
    assert 'localStorage' not in all_js
    assert 'innerHTML' not in all_js
    assert not re.search(r'\beval\s*\(', all_js)
    assert 'console.log' not in all_js
    assert '/api/auth/token/refresh/' in api_js
    assert '/api/auth/logout/' in api_js


def test_existing_api_paths_are_unchanged():
    assert reverse('auth-token') == '/api/auth/token/'
    assert reverse('auth-token-refresh') == '/api/auth/token/refresh/'
    assert reverse('auth-logout') == '/api/auth/logout/'
    assert reverse(
        'scan-list',
        kwargs={'organization_id': '00000000-0000-0000-0000-000000000001',
                'project_id': '00000000-0000-0000-0000-000000000002'},
    ) == ('/api/organizations/00000000-0000-0000-0000-000000000001/'
          'projects/00000000-0000-0000-0000-000000000002/scans/')


def test_frontend_does_not_add_public_media_route():
    with pytest.raises(Resolver404):
        resolve('/media/private-scan.json')


def test_frontend_app_has_no_models_or_migrations():
    assert not (ROOT / 'frontend' / 'models.py').exists()
    assert not (ROOT / 'frontend' / 'migrations').exists()


@pytest.mark.django_db
def test_members_api_exposes_human_readable_user_labels():
    organization = OrganizationFactory()
    client = APIClient()
    client.force_authenticate(user=organization.created_by)

    response = client.get(
        reverse('organization-members', kwargs={'pk': organization.pk})
    )

    assert response.status_code == 200
    assert response.data[0]['user_id'] == organization.created_by.pk
    assert response.data[0]['username'] == organization.created_by.username
    assert response.data[0]['email'] == organization.created_by.email
