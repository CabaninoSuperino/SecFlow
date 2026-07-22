import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from assets.models import Asset
from findings.models import Finding, RemediationTask
from notifications.models import Notification, SlaPolicy
from organizations.models import Membership, Organization
from projects.models import Project
from tests.factories import UserFactory
from users.models import User

pytestmark = pytest.mark.django_db

DEMO_SLUG = 'secflow-demo'


@pytest.fixture(autouse=True)
def enable_demo_mode(settings, monkeypatch):
    settings.DEBUG = True
    monkeypatch.setenv('DEMO_PASSWORD', 'pytest-demo-password-only')


def demo_counts():
    organization = Organization.objects.get(slug=DEMO_SLUG)
    return {
        'users': User.objects.filter(username__startswith='demo-').count(),
        'memberships': Membership.objects.filter(organization=organization).count(),
        'projects': Project.objects.filter(organization=organization).count(),
        'assets': Asset.objects.filter(
            project__organization=organization
        ).count(),
        'findings': Finding.objects.filter(
            project__organization=organization
        ).count(),
        'tasks': RemediationTask.objects.filter(
            finding__project__organization=organization
        ).count(),
        'policies': SlaPolicy.objects.filter(organization=organization).count(),
        'notifications': Notification.objects.filter(
            organization=organization
        ).count(),
    }


def test_seed_creates_complete_demo_structure():
    call_command('seed_demo_data')

    organization = Organization.objects.get(slug=DEMO_SLUG)
    roles = set(
        organization.memberships.filter(is_active=True).values_list(
            'role',
            flat=True,
        )
    )
    counts = demo_counts()
    assert roles == set(Membership.Role.values)
    assert counts == {
        'users': 5,
        'memberships': 5,
        'projects': 1,
        'assets': 3,
        'findings': 5,
        'tasks': 1,
        'policies': 5,
        'notifications': 3,
    }


def test_repeated_seed_is_idempotent():
    call_command('seed_demo_data')
    first = demo_counts()

    call_command('seed_demo_data')

    assert demo_counts() == first


def test_seed_requires_force_when_debug_is_false(settings):
    settings.DEBUG = False

    with pytest.raises(CommandError, match='--force'):
        call_command('seed_demo_data')

    call_command('seed_demo_data', force=True)
    assert Organization.objects.filter(slug=DEMO_SLUG).exists()


def test_reset_logically_deactivates_only_demo_objects():
    unrelated = UserFactory()
    call_command('seed_demo_data')

    call_command('seed_demo_data', reset_demo=True)

    organization = Organization.objects.get(slug=DEMO_SLUG)
    assert not organization.memberships.filter(is_active=True).exists()
    assert not Project.objects.filter(
        organization=organization,
        is_active=True,
    ).exists()
    assert not Asset.objects.filter(
        project__organization=organization,
        is_active=True,
    ).exists()
    assert not Finding.objects.filter(
        project__organization=organization,
        is_active=True,
    ).exists()
    assert User.objects.get(pk=unrelated.pk).is_active is True
