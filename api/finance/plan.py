"""The month's plan: what is spoken for, and what is left for the unexpected.

remainder = income - savings goal - every other category's max(limit, spent)

Nothing here is stored: it is recomputed on every read, so income arriving or a
category going over its limit changes the answer by itself."""

from decimal import Decimal

from django.db.models import Q, Sum

from finance.models import ExpenseCategory, Income, MonthLimit, MonthPlan

ZERO = Decimal("0")


def savings_goal(wallet, year, month):
    """This month's goal, or else the latest one set before it."""
    earlier = Q(year__lt=year) | Q(year=year, month__lte=month)
    plan = (
        MonthPlan.objects.filter(earlier, wallet=wallet, savings__isnull=False)
        .order_by("-year", "-month")
        .first()
    )
    return plan.savings if plan else ZERO


def build(user, wallet, year, month):
    """`wallet` may be None: categories are still listed, without a summary."""
    spent_filter = Q(transaction__date__year=year, transaction__date__month=month)
    if wallet:
        spent_filter &= Q(transaction__wallet=wallet)
    categories = ExpenseCategory.objects.filter(user=user).annotate(
        spent=Sum("transaction__amount", filter=spent_filter)
    )
    overrides = {
        o.category_id: o
        for o in MonthLimit.objects.filter(category__user=user, year=year, month=month)
    }

    rows, remainder = [], None
    totals = {"stable": ZERO, "floating": ZERO}
    overspent = []
    spent_total = ZERO
    for category in categories:
        override = overrides.get(category.id)
        limit = override.amount if override else category.monthly_limit
        spent = category.spent or ZERO
        spent_total += spent
        row = {
            "id": str(category.id),
            "category_name": category.name,
            "category_type": category.category_type,
            "monthly_limit": limit,
            "default_limit": category.monthly_limit,
            "overridden": override is not None,
            "note": override.note if override else "",
            "position": category.position,
            "is_remainder": category.is_remainder,
            "spent": spent,
        }
        rows.append(row)
        if category.is_remainder:
            remainder = row
        elif limit:
            totals[category.category_type] += limit
            if spent > limit:
                overspent.append({"name": category.name, "over": spent - limit})
        else:
            # No limit: whatever was spent is already gone.
            totals[category.category_type] += spent

    summary = None
    if wallet:
        income = (
            Income.objects.filter(
                user=user, wallet=wallet, date__year=year, date__month=month
            ).aggregate(total=Sum("amount"))["total"]
            or ZERO
        )
        savings = savings_goal(wallet, year, month)
        over_total = sum((o["over"] for o in overspent), ZERO)
        auto = income - savings - totals["stable"] - totals["floating"] - over_total
        plan = MonthPlan.objects.filter(wallet=wallet, year=year, month=month).first()
        manual = plan.unexpected if plan else None
        summary = {
            "income": income,
            "savings": savings,
            "fixed": totals["stable"],
            "varying": totals["floating"],
            "overspent": overspent,
            "auto_unexpected": auto,
            "manual_unexpected": manual,
            "spent": spent_total,
            # What is actually left over; below the goal means savings are used.
            "saved": income - spent_total,
        }
        if remainder:
            remainder["monthly_limit"] = manual if manual is not None else auto

    return {"categories": rows, "summary": summary}
