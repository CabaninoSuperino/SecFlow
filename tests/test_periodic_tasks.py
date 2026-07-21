import pytest
from django.core.management import call_command
from django_celery_beat.models import IntervalSchedule, PeriodicTask

pytestmark = pytest.mark.django_db

TASK_NAME = 'secflow-check-sla-and-risk-expirations'


def test_ensure_periodic_tasks_is_idempotent_and_configures_hourly_task():
    call_command('ensure_periodic_tasks')
    call_command('ensure_periodic_tasks')

    assert PeriodicTask.objects.filter(name=TASK_NAME).count() == 1
    task = PeriodicTask.objects.get(name=TASK_NAME)
    assert task.task == 'notifications.tasks.check_sla_and_risk_expirations'
    assert task.interval.every == 1
    assert task.interval.period == IntervalSchedule.HOURS
    assert task.enabled is True
