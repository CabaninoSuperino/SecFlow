from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiParameter,
    extend_schema,
    extend_schema_view,
)
from rest_framework import filters, generics, status
from rest_framework.response import Response

from projects.models import Project

from .filters import FindingFilter
from .models import Finding, FindingComment, RemediationTask
from .serializers import (
    FindingAssignmentSerializer,
    FindingCommentCreateSerializer,
    FindingCommentSerializer,
    FindingDeadlineSerializer,
    FindingSerializer,
    FindingDetailSerializer,
    FindingTransitionSerializer,
    RemediationTaskActionSerializer,
    RemediationTaskCreateSerializer,
    RemediationTaskSerializer,
)

ORGANIZATION_ID_PARAMETER = OpenApiParameter(
    name='organization_id',
    type=OpenApiTypes.UUID,
    location=OpenApiParameter.PATH,
    description='Organization UUID available through an active membership',
)
PROJECT_ID_PARAMETER = OpenApiParameter(
    name='project_id',
    type=OpenApiTypes.UUID,
    location=OpenApiParameter.PATH,
    description='Active project UUID within the selected organization',
)
FINDING_ID_PARAMETER = OpenApiParameter(
    name='finding_id',
    type=OpenApiTypes.UUID,
    location=OpenApiParameter.PATH,
    description='Finding UUID within the selected project',
)
TASK_ID_PARAMETER = OpenApiParameter(
    name='task_id',
    type=OpenApiTypes.UUID,
    location=OpenApiParameter.PATH,
    description='Remediation task UUID within the selected finding',
)


class ProjectScopedMixin:
    project = None

    def get_project(self):
        if self.project is None:
            user = self.request.user
            if not user.is_authenticated:
                return get_object_or_404(Project.objects.none())
            self.project = get_object_or_404(
                Project.objects.filter(
                    pk=self.kwargs['project_id'],
                    organization_id=self.kwargs['organization_id'],
                    organization__memberships__user=user,
                    organization__memberships__is_active=True,
                    is_active=True,
                )
                .select_related('organization')
                .distinct()
            )
        return self.project


class FindingScopedMixin(ProjectScopedMixin):
    finding = None

    def get_finding(self):
        if self.finding is None:
            self.finding = get_object_or_404(
                Finding.objects.filter(project=self.get_project()).select_related(
                    'project__organization',
                    'asset',
                    'assigned_to',
                ),
                pk=self.kwargs['finding_id'],
            )
        return self.finding


class RemediationTaskScopedMixin(FindingScopedMixin):
    remediation_task = None

    def get_remediation_task(self):
        if self.remediation_task is None:
            self.remediation_task = get_object_or_404(
                RemediationTask.objects.filter(
                    finding=self.get_finding()
                ).select_related('finding', 'assigned_to', 'created_by'),
                pk=self.kwargs['task_id'],
            )
        return self.remediation_task


@extend_schema_view(
    get=extend_schema(
        summary='List findings in a project',
        parameters=[ORGANIZATION_ID_PARAMETER, PROJECT_ID_PARAMETER],
        responses=FindingSerializer(many=True),
    )
)
class FindingListView(ProjectScopedMixin, generics.ListAPIView):
    serializer_class = FindingSerializer
    filter_backends = (DjangoFilterBackend, filters.OrderingFilter)
    filterset_class = FindingFilter
    ordering_fields = ('created_at', 'last_seen_at', 'severity', 'times_detected')
    ordering = ('-created_at',)

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Finding.objects.none()
        return Finding.objects.filter(project=self.get_project()).select_related(
            'project',
            'asset',
            'assigned_to',
        )


@extend_schema_view(
    get=extend_schema(
        summary='Retrieve a finding in a project',
        parameters=[
            ORGANIZATION_ID_PARAMETER,
            PROJECT_ID_PARAMETER,
            FINDING_ID_PARAMETER,
        ],
        responses=FindingDetailSerializer,
    )
)
class FindingDetailView(ProjectScopedMixin, generics.RetrieveAPIView):
    serializer_class = FindingDetailSerializer
    lookup_url_kwarg = 'finding_id'

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Finding.objects.none()
        return Finding.objects.filter(project=self.get_project()).select_related(
            'project',
            'asset',
            'assigned_to',
        )


WORKFLOW_PARAMETERS = [
    ORGANIZATION_ID_PARAMETER,
    PROJECT_ID_PARAMETER,
    FINDING_ID_PARAMETER,
]
TASK_PARAMETERS = [*WORKFLOW_PARAMETERS, TASK_ID_PARAMETER]


class FindingTransitionView(FindingScopedMixin, generics.GenericAPIView):
    serializer_class = FindingTransitionSerializer

    @extend_schema(
        summary='Apply an allowed finding state transition',
        parameters=WORKFLOW_PARAMETERS,
        request=FindingTransitionSerializer,
        responses={200: FindingSerializer, 409: None},
    )
    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        finding = serializer.save(finding=self.get_finding(), actor=request.user)
        return Response(FindingSerializer(finding).data)


class FindingAssignmentView(FindingScopedMixin, generics.GenericAPIView):
    serializer_class = FindingAssignmentSerializer

    @extend_schema(
        summary='Assign an active organization member to a finding',
        parameters=WORKFLOW_PARAMETERS,
        request=FindingAssignmentSerializer,
        responses={200: FindingSerializer, 409: None},
    )
    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        finding = serializer.save(finding=self.get_finding(), actor=request.user)
        return Response(FindingSerializer(finding).data)


class FindingDeadlineView(FindingScopedMixin, generics.GenericAPIView):
    serializer_class = FindingDeadlineSerializer

    @extend_schema(
        summary='Update a finding remediation deadline',
        parameters=WORKFLOW_PARAMETERS,
        request=FindingDeadlineSerializer,
        responses={200: FindingSerializer, 409: None},
    )
    def patch(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        finding = serializer.save(finding=self.get_finding(), actor=request.user)
        return Response(FindingSerializer(finding).data)


class FindingCommentListCreateView(FindingScopedMixin, generics.ListCreateAPIView):
    @extend_schema(
        summary='List finding comments',
        parameters=WORKFLOW_PARAMETERS,
        responses=FindingCommentSerializer(many=True),
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        summary='Create an immutable finding comment',
        parameters=WORKFLOW_PARAMETERS,
        request=FindingCommentCreateSerializer,
        responses={201: FindingCommentSerializer},
    )
    def post(self, request, *args, **kwargs):
        serializer = FindingCommentCreateSerializer(
            data=request.data,
            context=self.get_serializer_context(),
        )
        serializer.is_valid(raise_exception=True)
        comment = serializer.save(finding=self.get_finding(), actor=request.user)
        return Response(
            FindingCommentSerializer(comment).data,
            status=status.HTTP_201_CREATED,
        )

    def get_serializer_class(self):
        if self.request.method == 'POST':
            return FindingCommentCreateSerializer
        return FindingCommentSerializer

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return FindingComment.objects.none()
        return FindingComment.objects.filter(
            finding=self.get_finding()
        ).select_related('author', 'finding')


class RemediationTaskListCreateView(FindingScopedMixin, generics.ListCreateAPIView):
    @extend_schema(
        summary='List remediation tasks for a finding',
        parameters=WORKFLOW_PARAMETERS,
        responses=RemediationTaskSerializer(many=True),
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        summary='Create and assign a remediation task',
        parameters=WORKFLOW_PARAMETERS,
        request=RemediationTaskCreateSerializer,
        responses={201: RemediationTaskSerializer, 409: None},
    )
    def post(self, request, *args, **kwargs):
        serializer = RemediationTaskCreateSerializer(
            data=request.data,
            context=self.get_serializer_context(),
        )
        serializer.is_valid(raise_exception=True)
        task = serializer.save(finding=self.get_finding(), actor=request.user)
        return Response(
            RemediationTaskSerializer(task).data,
            status=status.HTTP_201_CREATED,
        )

    def get_serializer_class(self):
        if self.request.method == 'POST':
            return RemediationTaskCreateSerializer
        return RemediationTaskSerializer

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return RemediationTask.objects.none()
        return RemediationTask.objects.filter(
            finding=self.get_finding()
        ).select_related('finding', 'assigned_to', 'created_by')


class RemediationTaskDetailView(
    RemediationTaskScopedMixin,
    generics.RetrieveAPIView,
):
    serializer_class = RemediationTaskSerializer

    @extend_schema(
        summary='Retrieve a remediation task within a finding',
        parameters=TASK_PARAMETERS,
        responses=RemediationTaskSerializer,
    )
    def get(self, request, *args, **kwargs):
        return Response(RemediationTaskSerializer(self.get_remediation_task()).data)

    def get_queryset(self):
        return RemediationTask.objects.none()


class RemediationTaskActionView(
    RemediationTaskScopedMixin,
    generics.GenericAPIView,
):
    serializer_class = RemediationTaskActionSerializer
    action = None

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        task = serializer.save(
            task=self.get_remediation_task(),
            actor=request.user,
            action=self.action,
        )
        task.refresh_from_db()
        return Response(RemediationTaskSerializer(task).data)


class RemediationTaskStartView(RemediationTaskActionView):
    action = 'start'

    @extend_schema(
        summary='Start a remediation task and move the finding to IN_PROGRESS',
        parameters=TASK_PARAMETERS,
        request=RemediationTaskActionSerializer,
        responses={200: RemediationTaskSerializer, 409: None},
    )
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)


class RemediationTaskCompleteView(RemediationTaskActionView):
    action = 'complete'

    @extend_schema(
        summary='Complete a remediation task and move the finding to FIXED',
        parameters=TASK_PARAMETERS,
        request=RemediationTaskActionSerializer,
        responses={200: RemediationTaskSerializer, 409: None},
    )
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)


class RemediationTaskCancelView(RemediationTaskActionView):
    action = 'cancel'

    @extend_schema(
        summary='Cancel an active remediation task without closing the finding',
        parameters=TASK_PARAMETERS,
        request=RemediationTaskActionSerializer,
        responses={200: RemediationTaskSerializer, 409: None},
    )
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)
