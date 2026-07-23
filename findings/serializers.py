from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from .exceptions import (
    FindingConflictResponse,
    FindingDomainError,
    FindingPermissionDeniedError,
    FindingVersionConflictError,
)
from .models import Finding, FindingComment, RemediationTask
from .services import (
    assign_finding,
    available_finding_transitions,
    cancel_remediation_task,
    complete_remediation_task,
    create_finding_comment,
    create_remediation_task,
    start_remediation_task,
    transition_finding,
    update_finding_deadline,
)


def _raise_api_error(error):
    if isinstance(error, FindingPermissionDeniedError):
        raise PermissionDenied(str(error)) from error
    if isinstance(error, FindingVersionConflictError):
        raise FindingConflictResponse(detail=str(error)) from error
    raise serializers.ValidationError({'detail': str(error)}) from error


class NestedWorkflowSerializer(serializers.Serializer):
    protected_fields = frozenset({'actor', 'organization', 'project', 'finding'})

    def validate(self, attrs):
        supplied = self.protected_fields.intersection(self.initial_data)
        if supplied:
            raise serializers.ValidationError(
                {field: 'This field cannot be supplied.' for field in supplied}
            )
        return attrs


class FindingSerializer(serializers.ModelSerializer):
    project_id = serializers.UUIDField(read_only=True)
    asset_id = serializers.UUIDField(read_only=True)
    assigned_to_id = serializers.IntegerField(read_only=True, allow_null=True)

    class Meta:
        model = Finding
        fields = (
            'id',
            'project_id',
            'asset_id',
            'scanner',
            'external_id',
            'title',
            'severity',
            'protocol',
            'port',
            'endpoint',
            'description',
            'recommendation',
            'evidence',
            'fingerprint',
            'status',
            'assigned_to_id',
            'due_at',
            'resolution_reason',
            'accepted_risk_expires_at',
            'version',
            'first_seen_at',
            'last_seen_at',
            'times_detected',
            'is_active',
            'created_at',
            'updated_at',
        )
        read_only_fields = fields


class FindingDetailSerializer(FindingSerializer):
    available_transitions = serializers.SerializerMethodField()

    class Meta(FindingSerializer.Meta):
        fields = (*FindingSerializer.Meta.fields, 'available_transitions')
        read_only_fields = fields

    def get_available_transitions(self, finding: Finding) -> list[str]:
        request = self.context.get('request')
        if request is None or not request.user.is_authenticated:
            return []
        return available_finding_transitions(
            finding=finding,
            actor=request.user,
        )


class FindingTransitionSerializer(NestedWorkflowSerializer):
    status = serializers.ChoiceField(choices=Finding.Status.choices)
    version = serializers.IntegerField(min_value=1)
    resolution_reason = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=10_000,
    )
    accepted_risk_expires_at = serializers.DateTimeField(
        required=False,
        allow_null=True,
    )
    comment = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=5000,
    )

    def create(self, validated_data):
        try:
            return transition_finding(
                finding=validated_data.pop('finding'),
                actor=validated_data.pop('actor'),
                target_status=validated_data.pop('status'),
                expected_version=validated_data.pop('version'),
                **validated_data,
            )
        except FindingDomainError as error:
            _raise_api_error(error)


class FindingAssignmentSerializer(NestedWorkflowSerializer):
    assigned_to_id = serializers.IntegerField(min_value=1)
    version = serializers.IntegerField(min_value=1)

    def create(self, validated_data):
        try:
            return assign_finding(
                finding=validated_data['finding'],
                actor=validated_data['actor'],
                assigned_to_id=validated_data['assigned_to_id'],
                expected_version=validated_data['version'],
            )
        except FindingDomainError as error:
            _raise_api_error(error)


class FindingDeadlineSerializer(NestedWorkflowSerializer):
    due_at = serializers.DateTimeField(allow_null=True)
    version = serializers.IntegerField(min_value=1)

    def create(self, validated_data):
        try:
            return update_finding_deadline(
                finding=validated_data['finding'],
                actor=validated_data['actor'],
                due_at=validated_data['due_at'],
                expected_version=validated_data['version'],
            )
        except FindingDomainError as error:
            _raise_api_error(error)


class FindingCommentCreateSerializer(NestedWorkflowSerializer):
    protected_fields = NestedWorkflowSerializer.protected_fields | {
        'author',
        'is_system',
    }
    body = serializers.CharField(max_length=5000, trim_whitespace=True)

    def create(self, validated_data):
        try:
            return create_finding_comment(
                finding=validated_data['finding'],
                actor=validated_data['actor'],
                body=validated_data['body'],
            )
        except FindingDomainError as error:
            _raise_api_error(error)


class FindingCommentSerializer(serializers.ModelSerializer):
    finding_id = serializers.UUIDField(read_only=True)
    author_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = FindingComment
        fields = (
            'id',
            'finding_id',
            'author_id',
            'body',
            'is_system',
            'created_at',
            'updated_at',
        )
        read_only_fields = fields


class RemediationTaskCreateSerializer(NestedWorkflowSerializer):
    protected_fields = NestedWorkflowSerializer.protected_fields | {
        'created_by',
        'status',
    }
    assigned_to_id = serializers.IntegerField(min_value=1)
    title = serializers.CharField(max_length=500, trim_whitespace=True)
    description = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=10_000,
    )
    due_at = serializers.DateTimeField(required=False, allow_null=True)
    version = serializers.IntegerField(min_value=1)

    def create(self, validated_data):
        try:
            return create_remediation_task(
                finding=validated_data.pop('finding'),
                actor=validated_data.pop('actor'),
                expected_version=validated_data.pop('version'),
                **validated_data,
            )
        except FindingDomainError as error:
            _raise_api_error(error)


class RemediationTaskSerializer(serializers.ModelSerializer):
    finding_id = serializers.UUIDField(read_only=True)
    assigned_to_id = serializers.IntegerField(read_only=True)
    created_by_id = serializers.IntegerField(read_only=True)
    finding_version = serializers.IntegerField(source='finding.version', read_only=True)

    class Meta:
        model = RemediationTask
        fields = (
            'id',
            'finding_id',
            'assigned_to_id',
            'status',
            'title',
            'description',
            'due_at',
            'created_by_id',
            'completed_at',
            'finding_version',
            'created_at',
            'updated_at',
        )
        read_only_fields = fields


class RemediationTaskActionSerializer(NestedWorkflowSerializer):
    protected_fields = NestedWorkflowSerializer.protected_fields | {'task'}
    version = serializers.IntegerField(min_value=1)
    resolution_reason = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=10_000,
    )
    comment = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=5000,
    )

    def create(self, validated_data):
        action = validated_data.pop('action')
        task = validated_data.pop('task')
        actor = validated_data.pop('actor')
        expected_version = validated_data.pop('version')
        try:
            if action == 'start':
                return start_remediation_task(
                    task=task,
                    actor=actor,
                    expected_version=expected_version,
                )
            if action == 'complete':
                return complete_remediation_task(
                    task=task,
                    actor=actor,
                    expected_version=expected_version,
                    **validated_data,
                )
            return cancel_remediation_task(
                task=task,
                actor=actor,
                expected_version=expected_version,
            )
        except FindingDomainError as error:
            _raise_api_error(error)
