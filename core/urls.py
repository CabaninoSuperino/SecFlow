from django.urls import path

from .views import HealthView, LiveHealthView, ReadyHealthView

urlpatterns = [
    path('health/', HealthView.as_view(), name='health'),
    path('health/live/', LiveHealthView.as_view(), name='health-live'),
    path('health/ready/', ReadyHealthView.as_view(), name='health-ready'),
]
