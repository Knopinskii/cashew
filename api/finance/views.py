
from decimal import Decimal

from django.db import transaction as db_transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from finance import plan
from finance.models import (
    ExpenseCategory,
    Income,
    IncomeCategory,
    MonthIncome,
    MonthLimit,
    MonthPlan,
    Transaction,
    Wallet,
)
from finance.serializers import (
    ExpenseCategorySerializer,
    IncomeCategorySerializer,
    IncomeSerializer,
    MonthIncomeSerializer,
    MonthLimitSerializer,
    MonthPlanSerializer,
    PeriodSerializer,
    TransactionSerializer,
    WalletSerializer,
)


class BaseViewSet(viewsets.ModelViewSet):
    def get_queryset(self):
        model = self.serializer_class.Meta.model
        return model.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class SmallSetViewSet(BaseViewSet):
    """Collections bounded by how people actually use the app.

    Nobody keeps fifty wallets or fifty expense categories, and paging them
    would only force every caller to unwrap an envelope around six rows. Only
    the pagination differs — the per-user filtering is the same rule, and
    copying it would leave two places to fix when it changes.
    """

    pagination_class = None


class IncomeCategoryViewSet(SmallSetViewSet):
    serializer_class = IncomeCategorySerializer
    queryset = IncomeCategory.objects.none()


class ExpenseCategoryViewSet(SmallSetViewSet):
    serializer_class = ExpenseCategorySerializer
    queryset = ExpenseCategory.objects.none()

    # Only one category can take the remainder: choosing a new one lets go of
    # the old one in the same transaction.
    def perform_create(self, serializer):
        with db_transaction.atomic():
            self._release_remainder(serializer)
            serializer.save(user=self.request.user)

    def perform_update(self, serializer):
        with db_transaction.atomic():
            self._release_remainder(serializer)
            serializer.save()

    def _release_remainder(self, serializer):
        if serializer.validated_data.get("is_remainder"):
            ExpenseCategory.objects.filter(user=self.request.user, is_remainder=True).update(
                is_remainder=False
            )


class IncomeViewSet(BaseViewSet):
    serializer_class = IncomeSerializer
    queryset = Income.objects.none()

    def get_queryset(self):
        qs = Income.objects.filter(user=self.request.user).select_related('category', 'wallet')
        wallet_id = self.request.query_params.get('wallet_id')
        if wallet_id:
            qs = qs.filter(wallet__id=wallet_id)
        month = self.request.query_params.get('month')
        if month:
            qs = qs.filter(date__month=month)
        year = self.request.query_params.get('year')
        if year: 
            qs = qs.filter(date__year=year)
        return qs



class TransactionViewSet(BaseViewSet):
    serializer_class = TransactionSerializer
    queryset = Transaction.objects.none()

    def get_queryset(self):
        qs = Transaction.objects.filter(user=self.request.user).select_related('category', 'wallet')
        wallet_id = self.request.query_params.get('wallet_id')
        if wallet_id:
            qs = qs.filter(wallet__id=wallet_id)
        month = self.request.query_params.get('month')
        if month:
            qs = qs.filter(date__month=month)
        year = self.request.query_params.get('year')
        if year: 
            qs = qs.filter(date__year=year)
        return qs


class WalletViewSet(SmallSetViewSet):
    serializer_class = WalletSerializer
    queryset = Wallet.objects.none()


def _period(source):
    """(year, month) from request data, defaulting to today."""
    today = timezone.localdate()
    data = PeriodSerializer(data={
        "year": source.get("year") or today.year,
        "month": source.get("month") or today.month,
    })
    data.is_valid(raise_exception=True)
    return data.validated_data["year"], data.validated_data["month"]


def _plain(value):
    """Decimals as numbers, which is what the Plan page does arithmetic on."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value


class StatsView(APIView):
    def get(self, request):
        year, month = _period(request.query_params)
        wallet = None
        wallet_id = request.query_params.get('wallet_id')
        if wallet_id:
            wallet = get_object_or_404(Wallet, pk=wallet_id, user=request.user)
        return Response(_plain(plan.build(request.user, wallet, year, month)))


class MonthPlanView(APIView):
    """Set the savings goal and/or a hand-typed unexpected limit for a month.
    A field left out is not touched; null clears it."""

    def put(self, request):
        year, month = _period(request.data)
        data = MonthPlanSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        wallet = get_object_or_404(Wallet, pk=data.validated_data.pop("wallet"), user=request.user)
        MonthPlan.objects.update_or_create(
            wallet=wallet, year=year, month=month, defaults=data.validated_data
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class MonthLimitView(APIView):
    """Change one category's limit for one month; amount null goes back to the usual."""

    def put(self, request):
        year, month = _period(request.data)
        data = MonthLimitSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        category = get_object_or_404(ExpenseCategory, pk=values["category"], user=request.user)
        key = {"category": category, "year": year, "month": month}
        if values["amount"] is None:
            MonthLimit.objects.filter(**key).delete()
        else:
            MonthLimit.objects.update_or_create(
                **key, defaults={"amount": values["amount"], "note": values.get("note", "")}
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class MonthIncomeView(APIView):
    """What a source is expected to bring. amount null drops this month's own
    figure (and, with every_month, the usual one)."""

    def put(self, request):
        year, month = _period(request.data)
        data = MonthIncomeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        category = get_object_or_404(IncomeCategory, pk=values["category"], user=request.user)
        key = {"category": category, "year": year, "month": month}
        with db_transaction.atomic():
            if values["every_month"]:
                category.monthly_amount = values["amount"]
                category.save(update_fields=["monthly_amount", "updated_at"])
                MonthIncome.objects.filter(**key).delete()
            elif values["amount"] is None:
                MonthIncome.objects.filter(**key).delete()
            else:
                MonthIncome.objects.update_or_create(**key, defaults={"amount": values["amount"]})
        return Response(status=status.HTTP_204_NO_CONTENT)
