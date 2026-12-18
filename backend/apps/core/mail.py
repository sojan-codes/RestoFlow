"""Sending email from background jobs.

Django's EMAIL_BACKEND setting decides how mail leaves: console in development, SMTP in
production. Nothing else in the code depends on the provider.
"""

import logging
from datetime import timedelta
from smtplib import SMTPException

from django.core.mail import send_mail
from django.utils import timezone

logger = logging.getLogger(__name__)

RETRY_DELAYS = [
    timedelta(minutes=1),
    timedelta(minutes=5),
    timedelta(minutes=30),
    timedelta(hours=2),
]


def send_or_retry(task, *, attempt, to, subject, body, **task_arguments):
    """Send one email from inside `task`, or queue the same task again if sending fails.

    Job arguments are stored in the database, so never pass a token or link in them. The
    task must build the body itself, each time it runs.
    """
    try:
        send_mail(subject, body, None, [to])
    except SMTPException, OSError:
        if attempt >= len(RETRY_DELAYS):
            raise  # The job is marked as failed and keeps the error.
        logger.warning("Email from %s failed; will retry", task.name, exc_info=True)
        task.using(run_after=timezone.now() + RETRY_DELAYS[attempt]).enqueue(
            **task_arguments, attempt=attempt + 1
        )
