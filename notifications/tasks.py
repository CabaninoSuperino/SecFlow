from celery import shared_task

from .services import (
    process_accepted_risk_notifications,
    process_sla_notifications,
)


@shared_task
def check_sla_and_risk_expirations():
    return {
        'sla_notifications': process_sla_notifications(),
        'accepted_risk_notifications': process_accepted_risk_notifications(),
    }
