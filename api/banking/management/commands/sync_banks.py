from datetime import timedelta

import sentry_sdk
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from banking import services
from banking.models import BankConnection

WARN_DAYS = 14


class Command(BaseCommand):
    help = "Sync every active bank connection. Meant to be run from cron."

    def handle(self, *args, **options):
        now = timezone.now()
        failures = 0

        connections = BankConnection.objects.filter(status=BankConnection.ACTIVE)
        for connection in connections.prefetch_related("accounts"):
            if connection.valid_until <= now:
                connection.status = BankConnection.EXPIRED
                connection.save(update_fields=["status", "updated_at"])
                # Without this, syncing would stop and nobody would know why.
                sentry_sdk.capture_message(
                    f"Bank connection to {connection.aspsp_name} has expired; reconnect it.",
                    level="warning",
                )
                self.stdout.write(f"{connection.aspsp_name}: expired")
                continue

            left = connection.valid_until - now
            if left < timedelta(days=WARN_DAYS):
                sentry_sdk.capture_message(
                    f"Bank connection to {connection.aspsp_name} expires in {left.days} days.",
                    level="warning",
                )

            # An account without a wallet has nowhere to land, so it is skipped.
            for account in connection.accounts.filter(wallet__isnull=False):
                try:
                    new = services.sync_account(account)
                except Exception as error:
                    # One bad account must not stop the others. It is reported,
                    # counted, and turned into a failing exit code at the end.
                    failures += 1
                    sentry_sdk.capture_exception(error)
                    self.stderr.write(f"{connection.aspsp_name} account {account.pk}: failed ({type(error).__name__})")
                else:
                    self.stdout.write(f"{connection.aspsp_name} account {account.pk}: {new} new")

        if failures:
            raise CommandError(f"{failures} account(s) failed to sync")
