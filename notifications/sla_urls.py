from django.urls import path

from .views import SlaPolicyDetailView, SlaPolicyListCreateView

urlpatterns = [
    path(
        '<uuid:organization_id>/sla-policies/',
        SlaPolicyListCreateView.as_view(),
        name='sla-policy-list',
    ),
    path(
        '<uuid:organization_id>/sla-policies/<uuid:policy_id>/',
        SlaPolicyDetailView.as_view(),
        name='sla-policy-detail',
    ),
]
