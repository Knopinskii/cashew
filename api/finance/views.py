
from django.db.models import Sum, Q
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from finance.models import ExpenseCategory, Income, IncomeCategory, Transaction, Wallet
from finance.serializers import (
    ExpenseCategorySerializer,
    IncomeCategorySerializer,
    IncomeSerializer,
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


class StatsView(APIView):
    def get(self, request):
        now = timezone.now()
        month = request.query_params.get('month') or now.month
        year = request.query_params.get('year') or now.year
        wallet_id = request.query_params.get('wallet_id')

        spent_filter = Q(
            transaction__date__month=month,
            transaction__date__year=year,
        )
        if wallet_id:
            spent_filter &= Q(transaction__wallet_id=wallet_id)

        categories = ExpenseCategory.objects.filter(user=request.user).annotate(
            spent=Sum('transaction__amount', filter=spent_filter)
        )

        data = []
        for category in categories:
            data.append({
                'category_name': category.name,
                'category_type': category.category_type,
                'monthly_limit': category.monthly_limit,
                'position': category.position,
                'spent': category.spent or 0,
            })

        return Response(data)
