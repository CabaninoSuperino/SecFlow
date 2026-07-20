from celery import shared_task


@shared_task
def add(first_number, second_number):
    return first_number + second_number
