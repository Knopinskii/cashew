from django.db.models.signals import pre_delete
from django.dispatch import receiver

from banking.models import BankTransaction
from finance.models import Income, Transaction


# pre_delete, not post_delete: by the time a row is gone Django has already set
# the bank row's link to NULL, so there would be nothing left to find it by.
# Deleting what came from the bank puts it back in the inbox instead of letting
# it vanish as "accepted" with nothing behind it; that includes deleting a
# whole category, which removes its transactions with it.
@receiver(pre_delete, sender=Transaction)
def reopen_bank_row_for_transaction(sender, instance, **kwargs):
    BankTransaction.objects.filter(transaction=instance).update(
        status=BankTransaction.PENDING, transaction=None, needs_review=False, manual_only=True
    )


@receiver(pre_delete, sender=Income)
def reopen_bank_row_for_income(sender, instance, **kwargs):
    BankTransaction.objects.filter(income=instance).update(
        status=BankTransaction.PENDING, income=None, needs_review=False, manual_only=True
    )
