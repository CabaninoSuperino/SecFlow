from django.urls import path

from assets.views import AssetDetailView, AssetListCreateView
from findings.views import FindingDetailView, FindingListView
from scans.views import ScanDetailView, ScanListCreateView

from .views import ProjectDetailView, ProjectListCreateView

urlpatterns = [
    path(
        '<uuid:organization_id>/projects/',
        ProjectListCreateView.as_view(),
        name='project-list',
    ),
    path(
        '<uuid:organization_id>/projects/<uuid:project_id>/',
        ProjectDetailView.as_view(),
        name='project-detail',
    ),
    path(
        '<uuid:organization_id>/projects/<uuid:project_id>/assets/',
        AssetListCreateView.as_view(),
        name='asset-list',
    ),
    path(
        '<uuid:organization_id>/projects/<uuid:project_id>/assets/'
        '<uuid:asset_id>/',
        AssetDetailView.as_view(),
        name='asset-detail',
    ),
    path(
        '<uuid:organization_id>/projects/<uuid:project_id>/scans/',
        ScanListCreateView.as_view(),
        name='scan-list',
    ),
    path(
        '<uuid:organization_id>/projects/<uuid:project_id>/scans/'
        '<uuid:scan_id>/',
        ScanDetailView.as_view(),
        name='scan-detail',
    ),
    path(
        '<uuid:organization_id>/projects/<uuid:project_id>/findings/',
        FindingListView.as_view(),
        name='finding-list',
    ),
    path(
        '<uuid:organization_id>/projects/<uuid:project_id>/findings/'
        '<uuid:finding_id>/',
        FindingDetailView.as_view(),
        name='finding-detail',
    ),
]
