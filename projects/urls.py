from django.urls import path

from assets.views import AssetDetailView, AssetListCreateView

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
]
