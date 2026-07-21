import uuid

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from rest_framework.test import APIClient

from auditlog.models import AuditEvent
from auditlog.services import record_audit_event
from tests.factories import AuditEventFactory, FindingFactory, OrganizationFactory

pytestmark = pytest.mark.django_db


def authenticated_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def audit_url(organization):
    return reverse(
        'audit-event-list',
        kwargs={'organization_id': organization.pk},
    )


def test_audit_event_is_immutable_and_cannot_be_deleted():
    event = AuditEventFactory()
    event.action = 'tampered'

    with pytest.raises(ValidationError, match='immutable'):
        event.save()
    with pytest.raises(ValidationError, match='cannot be deleted'):
        event.delete()
    with pytest.raises(ValidationError, match='immutable'):
        AuditEvent.objects.filter(pk=event.pk).update(action='tampered')
    with pytest.raises(ValidationError, match='cannot be deleted'):
        AuditEvent.objects.filter(pk=event.pk).delete()


def test_user_sees_audit_only_for_available_organization():
    organization = OrganizationFactory()
    visible = AuditEventFactory(
        organization=organization,
        actor=organization.created_by,
    )
    foreign = AuditEventFactory()
    client = authenticated_client(organization.created_by)

    response = client.get(audit_url(organization))
    foreign_response = client.get(audit_url(foreign.organization))

    assert response.status_code == 200
    assert [item['id'] for item in response.data] == [str(visible.pk)]
    assert foreign_response.status_code == 404


def test_audit_api_does_not_allow_patch_or_delete():
    organization = OrganizationFactory()
    AuditEventFactory(organization=organization, actor=organization.created_by)
    client = authenticated_client(organization.created_by)

    patch_response = client.patch(audit_url(organization), {}, format='json')
    delete_response = client.delete(audit_url(organization))

    assert patch_response.status_code == 405
    assert delete_response.status_code == 405


def test_response_contains_supplied_valid_request_id():
    organization = OrganizationFactory()
    request_id = uuid.uuid4()

    response = authenticated_client(organization.created_by).get(
        audit_url(organization),
        HTTP_X_REQUEST_ID=str(request_id),
    )

    assert response.status_code == 200
    assert response['X-Request-ID'] == str(request_id)


def test_invalid_request_id_is_replaced_with_uuid():
    organization = OrganizationFactory()

    response = authenticated_client(organization.created_by).get(
        audit_url(organization),
        HTTP_X_REQUEST_ID='not-a-uuid',
    )

    generated = uuid.UUID(response['X-Request-ID'])
    assert str(generated) == response['X-Request-ID']


def test_request_context_is_written_to_business_audit_event():
    finding = FindingFactory()
    request_id = uuid.uuid4()
    url = reverse(
        'finding-comment-list',
        kwargs={
            'organization_id': finding.project.organization_id,
            'project_id': finding.project_id,
            'finding_id': finding.pk,
        },
    )

    response = authenticated_client(finding.project.created_by).post(
        url,
        {'body': 'Request context audit check.'},
        format='json',
        HTTP_X_REQUEST_ID=str(request_id),
        REMOTE_ADDR='203.0.113.10',
    )

    event = AuditEvent.objects.get(action='finding.comment_created')
    assert response.status_code == 201
    assert event.request_id == request_id
    assert event.ip_address == '203.0.113.10'


def test_sensitive_values_are_redacted_from_audit_json():
    organization = OrganizationFactory()

    event = record_audit_event(
        organization=organization,
        actor=organization.created_by,
        action='finding.status_changed',
        object_type='finding',
        object_id=uuid.uuid4(),
        old_values={'status': 'NEW', 'password': 'never-store-this'},
        new_values={'status': 'CONFIRMED', 'evidence': 'private evidence'},
        metadata={'jwt_token': 'secret-token', 'safe': 'value'},
    )

    serialized = f'{event.old_values}{event.new_values}{event.metadata}'
    assert 'never-store-this' not in serialized
    assert 'private evidence' not in serialized
    assert 'secret-token' not in serialized
    assert event.metadata['safe'] == 'value'
