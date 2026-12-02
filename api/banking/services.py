import hashlib
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal

from django.utils import timezone

from banking import booking, client
from banking.models import BankTransaction

FIRST_SYNC_DAYS = 90
# Re-read a little of what was already fetched: banks book late. Reading a row
# twice is harmless, because rows are keyed by external_id.
OVERLAP_DAYS = 7


def parse_transaction(raw):
    """One raw bank entry to our fields, or None when it should not be imported.

    Only booked entries count: a pending one can still change amount or vanish,
    and importing it would mean fixing it up later."""
    if raw.get("status") != "BOOK":
        return None
    booked = raw.get("booking_date") or raw.get("value_date") or raw.get("transaction_date")
    if not booked:
        return None

    out = raw["credit_debit_indicator"] == "DBIT"
    party = raw.get("creditor" if out else "debtor") or {}
    amount = raw["transaction_amount"]
    return {
        "external_id": raw.get("entry_reference") or "",
        "booked_on": date.fromisoformat(booked),
        "amount": abs(Decimal(amount["amount"])),
        "currency": amount["currency"],
        "direction": BankTransaction.OUT if out else BankTransaction.IN,
        "counterparty": (party.get("name") or "")[:255],
        "description": " ".join(raw.get("remittance_information") or [])[:500],
        "mcc": (raw.get("merchant_category_code") or "")[:8],
    }


def _fingerprint(row):
    return "|".join(
        str(row[key])
        for key in ("booked_on", "direction", "amount", "currency", "counterparty", "description")
    )


def sync_account(account, today=None):
    """Fetch new booked transactions for one account; returns how many were new."""
    today = today or timezone.localdate()
    if account.last_synced_at:
        start = account.last_synced_at.date() - timedelta(days=OVERLAP_DAYS)
    else:
        start = today - timedelta(days=FIRST_SYNC_DAYS)

    created = 0
    # The bank's entry_reference is optional. Without one, two identical
    # purchases on the same day are told apart by their order in the response.
    twins = Counter()
    for raw in client.fetch_transactions(account.uid, start, today):
        row = parse_transaction(raw)
        if row is None:
            continue
        if not row["external_id"]:
            fingerprint = _fingerprint(row)
            digest = hashlib.sha1(f"{fingerprint}#{twins[fingerprint]}".encode()).hexdigest()
            twins[fingerprint] += 1
            row["external_id"] = f"fp:{digest}"
        external_id = row.pop("external_id")
        _, was_created = BankTransaction.objects.get_or_create(
            account=account, external_id=external_id, defaults=row
        )
        created += was_created

    account.last_synced_at = timezone.now()
    account.save(update_fields=["last_synced_at", "updated_at"])
    # New rows a remembered name covers go straight into the books, marked for
    # the user to check; the rest wait in the inbox.
    booking.auto_book_pending(account.connection.user, needs_review=True)
    return created
