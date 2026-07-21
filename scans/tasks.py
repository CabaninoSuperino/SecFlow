import logging

from celery import shared_task
from django.db import InterfaceError, OperationalError

from .services import mark_scan_failed, process_scan_report

logger = logging.getLogger(__name__)


@shared_task(
    autoretry_for=(OperationalError, InterfaceError),
    retry_backoff=True,
    retry_jitter=True,
    retry_kwargs={'max_retries': 3},
)
def process_scan(scan_id):
    logger.info('Processing scan scan_id=%s', scan_id)
    try:
        scan = process_scan_report(scan_id)
    except (OperationalError, InterfaceError):
        raise
    except Exception:
        logger.exception('Unexpected scan processing error scan_id=%s', scan_id)
        mark_scan_failed(scan_id)
        return None
    if scan is not None:
        logger.info('Finished scan scan_id=%s status=%s', scan_id, scan.status)
        return scan.status
    return None
