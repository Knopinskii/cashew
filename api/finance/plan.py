"""The month's plan: what is spoken for, and what is left for the unexpected.

remainder = income - savings goal - every other category's max(limit, spent)

income is counted per source: while the month is running, the larger of what is
expected and what has arrived; once the month is over, only what arrived.

Nothing here is stored: it is recomputed on every read, so income arriving or a
category going over its limit changes the answer by itself."""

from decimal import Decimal

from django.db.models import Q, Sum
from django.utils import timezone

from finance.models import (
    ExpenseCategory,
    IncomeCategory,
    MonthIncome,
    MonthLimit,
    MonthPlan,
)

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


def income_sources(user, wallet, year, month, over):
    """One row per source that is expected or has paid this month."""
    arrived = Q(income__wallet=wallet, income__date__year=year, income__date__month=month)
    categories = IncomeCategory.objects.filter(user=user).annotate(
        actual=Sum("income__amount", filter=arrived)
    ).order_by("name")
    overrides = {
        o.category_id: o.amount
        for o in MonthIncome.objects.filter(category__user=user, year=year, month=month)
    }
    sources = []
    for category in categories:
        planned = overrides.get(category.id, category.monthly_amount)
        actual = category.actual or ZERO
        counted = actual if over else max(actual, planned or ZERO)
        sources.append(
            {
                "id": str(category.id),
                "name": category.name,
                "planned": planned,
                "usual": category.monthly_amount,
                "overridden": category.id in overrides,
                "actual": actual,
                "counted": counted,
            }
        )
    return sources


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
        # A fixed cost that has no usual amount is a one-off: outside the months
        # it is planned or paid there is nothing to show.
        if (
            category.category_type == ExpenseCategory.STABLE
            and category.monthly_limit is None
            and override is None
            and not spent
        ):
            continue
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
        today = timezone.localdate()
        month_over = (year, month) < (today.year, today.month)
        sources = income_sources(user, wallet, year, month, month_over)
        received = sum((x["actual"] for x in sources), ZERO)
        income = sum((x["counted"] for x in sources), ZERO)
        expected = sum(
            (x["actual"] if x["planned"] is None else x["planned"] for x in sources), ZERO
        )
        savings = savings_goal(wallet, year, month)
        over_total = sum((o["over"] for o in overspent), ZERO)
        auto = income - savings - totals["stable"] - totals["floating"] - over_total
        plan = MonthPlan.objects.filter(wallet=wallet, year=year, month=month).first()
        manual = plan.unexpected if plan else None
        limit = manual if manual is not None else auto
        remainder_spent = remainder["spent"] if remainder else ZERO
        committed = totals["stable"] + totals["floating"] + over_total
        summary = {
            "month_over": month_over,
            "sources": sources,
            # What the sums below use, what was planned and what has arrived.
            "income": income,
            "income_planned": expected,
            "income_received": received,
            # What would be left at the end if the rest goes as planned.
            "forecast": income - committed - max(remainder_spent, limit, ZERO),
            "savings": savings,
            "fixed": totals["stable"],
            "varying": totals["floating"],
            "overspent": overspent,
            "auto_unexpected": auto,
            "manual_unexpected": manual,
            "spent": spent_total,
            # What is actually left over; below the goal means savings are used.
            "saved": received - spent_total,
        }
        if remainder:
            remainder["monthly_limit"] = limit

    return {"categories": rows, "summary": summary}
