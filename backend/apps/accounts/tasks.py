from celery import shared_task
from django.core.management import call_command


@shared_task(name="apps.accounts.tasks.flush_expired_tokens")
def flush_expired_tokens() -> None:
    call_command("flushexpiredtokens")
