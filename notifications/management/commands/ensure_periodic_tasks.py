from django.core.management.base import BaseCommand
from django_celery_beat.models import IntervalSchedule, PeriodicTask


class Command(BaseCommand):
    help = 'Create or update SecFlow periodic Celery tasks.'

    def handle(self, *args, **options):
        del args, options
        interval, _ = IntervalSchedule.objects.get_or_create(
            every=1,
            period=IntervalSchedule.HOURS,
        )
        task, created = PeriodicTask.objects.update_or_create(
            name='secflow-check-sla-and-risk-expirations',
            defaults={
                'task': 'notifications.tasks.check_sla_and_risk_expirations',
                'interval': interval,
                'crontab': None,
                'solar': None,
                'clocked': None,
                'one_off': False,
                'enabled': True,
            },
        )
        action = 'Created' if created else 'Updated'
        self.stdout.write(self.style.SUCCESS(f'{action} periodic task: {task.name}'))
