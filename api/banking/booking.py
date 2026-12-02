"""Turning bank rows into Transactions and Incomes."""

from django.db import transaction as db_transaction

from banking.merchants import best_rule
from banking.models import BankTransaction, MerchantRule
from finance.models import Income, Transaction


def wallet_problem(user, row):
    """Why this row cannot be booked yet, or None."""
    wallet = row.account.wallet
    if wallet is None or wallet.user_id != user.id:
        return "Choose a wallet for this bank account first."
    if row.currency != wallet.currency:
        return (
            f"This transaction is in {row.currency} but the wallet is in "
            f"{wallet.currency}. Choose a {row.currency} wallet for the account."
        )
    return None


def book(user, row, category, needs_review=False):
    """Turn a pending bank row into a real Transaction or Income. The caller has
    already checked the wallet, the currency and the category.

    needs_review marks a booking nobody chose by hand (a rule did), so the user
    is shown it to check afterwards instead of finding it silently in the books."""
    fields = {
        "user": user,
        "category": category,
        "amount": row.amount,
        "note": row.counterparty[:30],
        "date": row.booked_on,
        "wallet": row.account.wallet,
    }
    if row.direction == BankTransaction.OUT:
        row.transaction = Transaction.objects.create(**fields)
    else:
        row.income = Income.objects.create(**fields)
    row.status = BankTransaction.ACCEPTED
    row.needs_review = needs_review
    row.save()


def auto_book_pending(user, needs_review, include_manual=False):
    """Book every waiting row that a remembered name already covers; returns
    (booked, skipped). Rows it cannot book (no wallet, wrong currency) stay
    waiting. Called after a sync and right after a new rule is saved; the
    inbox's "Add N" button uses it with needs_review=False because pressing it
    is the user's own confirmation. Rows the user took back are left alone unless
    include_manual is set, which only that button does."""
    rules = list(
        MerchantRule.objects.filter(user=user).select_related("expense_category", "income_category")
    )
    if not rules:
        return 0, 0
    by_direction = {d: [r for r in rules if r.direction == d] for d in (MerchantRule.OUT, MerchantRule.IN)}
    rows = BankTransaction.objects.filter(
        account__connection__user=user, status=BankTransaction.PENDING
    ).select_related("account__wallet")
    if not include_manual:
        rows = rows.filter(manual_only=False)

    booked = skipped = 0
    with db_transaction.atomic():
        for row in rows:
            rule = best_rule(by_direction[row.direction], row.counterparty)
            if rule is None:
                continue
            if wallet_problem(user, row):
                skipped += 1
                continue
            book(user, row, rule.category, needs_review=needs_review)
            booked += 1
    return booked, skipped
