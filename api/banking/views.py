from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.db import transaction as db_transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from banking import client, services
from banking.models import BankAccount, BankConnection, BankTransaction
from banking.serializers import (
    AcceptSerializer,
    BankAccountSerializer,
    BankConnectionSerializer,
    BankTransactionSerializer,
    CallbackSerializer,
    ConnectSerializer,
)
from finance.models import ExpenseCategory, Income, IncomeCategory, Transaction

STATE_SALT = "banking.connect"
STATE_MAX_AGE = 15 * 60  # the user has this long to finish at the bank
CONSENT_DAYS = 90  # within every bank's maximum


def bank_unavailable():
    # The upstream body can contain details we do not want to hand to the browser.
    return Response(
        {"detail": "The bank service could not complete the request."},
        status=status.HTTP_502_BAD_GATEWAY,
    )


class BanksView(APIView):
    def get(self, request):
        country = request.query_params.get("country", "")
        if len(country) != 2:
            return Response({"country": ["Give a two-letter country code."]}, status=400)
        try:
            banks = client.list_banks(country.upper())
        except client.BankingError:
            return bank_unavailable()
        return Response([{"name": b["name"], "country": b["country"]} for b in banks])


class ConnectView(APIView):
    """Step one: the user picks a bank; we answer with where to send them."""

    def post(self, request):
        data = ConnectSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        bank, country = data.validated_data["bank_name"], data.validated_data["country"].upper()

        # The state travels through the bank and comes back unchanged. Signing it
        # ties the return trip to this user and this moment, so a callback cannot
        # be replayed by someone else or days later.
        state = signing.dumps(
            {"user": str(request.user.pk), "bank": bank, "country": country},
            salt=STATE_SALT,
        )
        valid_until = (timezone.now() + timedelta(days=CONSENT_DAYS)).isoformat()
        try:
            auth = client.start_auth(bank, country, settings.BANK_REDIRECT_URL, state, valid_until)
        except client.BankingError:
            return bank_unavailable()
        return Response({"url": auth["url"]})


class CallbackView(APIView):
    """Step two: the bank sent the user back with a one-time code."""

    def post(self, request):
        data = CallbackSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            payload = signing.loads(
                data.validated_data["state"], salt=STATE_SALT, max_age=STATE_MAX_AGE
            )
        except signing.BadSignature:
            return Response({"detail": "This sign-in link is invalid or has expired."}, status=400)
        if payload["user"] != str(request.user.pk):
            return Response({"detail": "This sign-in link is invalid or has expired."}, status=400)

        try:
            session = client.create_session(data.validated_data["code"])
        except client.BankingError:
            return bank_unavailable()

        valid_until = parse_datetime(session.get("access", {}).get("valid_until", "")) or (
            timezone.now() + timedelta(days=CONSENT_DAYS)
        )
        connection, _ = BankConnection.objects.update_or_create(
            session_id=session["session_id"],
            defaults={
                "user": request.user,
                "aspsp_name": payload["bank"],
                "aspsp_country": payload["country"],
                "valid_until": valid_until,
                "status": BankConnection.ACTIVE,
            },
        )
        for account in session.get("accounts", []):
            BankAccount.objects.update_or_create(
                connection=connection,
                uid=account["uid"],
                defaults={
                    "name": (account.get("name") or "")[:100],
                    "currency": (account.get("currency") or "")[:3],
                },
            )
        return Response(BankConnectionSerializer(connection).data, status=status.HTTP_201_CREATED)


class ConnectionListView(generics.ListAPIView):
    serializer_class = BankConnectionSerializer
    pagination_class = None  # a person has a handful of banks at most

    def get_queryset(self):
        return BankConnection.objects.filter(user=self.request.user).prefetch_related("accounts")


class AccountView(generics.UpdateAPIView):
    """Pick which wallet an account's accepted transactions land in."""

    serializer_class = BankAccountSerializer
    http_method_names = ["patch"]

    def get_queryset(self):
        return BankAccount.objects.filter(connection__user=self.request.user)


class SyncView(APIView):
    def post(self, request, pk):
        account = get_object_or_404(
            BankAccount.objects.select_related("connection"),
            pk=pk,
            connection__user=request.user,
        )
        connection = account.connection
        if connection.valid_until <= timezone.now():
            connection.status = BankConnection.EXPIRED
            connection.save(update_fields=["status", "updated_at"])
        if connection.status != BankConnection.ACTIVE:
            return Response(
                {"detail": "The bank connection has expired. Connect the bank again."},
                status=status.HTTP_409_CONFLICT,
            )
        try:
            new = services.sync_account(account)
        except client.BankingError:
            return bank_unavailable()
        return Response({"new": new})


class InboxView(generics.ListAPIView):
    serializer_class = BankTransactionSerializer

    def get_queryset(self):
        wanted = self.request.query_params.get("status", BankTransaction.PENDING)
        return BankTransaction.objects.filter(
            account__connection__user=self.request.user, status=wanted
        )


def _pending_row(request, pk):
    return get_object_or_404(
        BankTransaction.objects.select_related("account__wallet"),
        pk=pk,
        account__connection__user=request.user,
    )


class AcceptView(APIView):
    """Turn a bank row into a real Transaction (or Income) with the chosen category."""

    def post(self, request, pk):
        data = AcceptSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        row = _pending_row(request, pk)

        if row.status != BankTransaction.PENDING:
            return Response({"detail": "Already handled."}, status=status.HTTP_409_CONFLICT)
        wallet = row.account.wallet
        if wallet is None or wallet.user_id != request.user.id:
            return Response(
                {"detail": "Choose a wallet for this bank account first."}, status=400
            )

        if row.currency != wallet.currency:
            return Response(
                {
                    "detail": f"This transaction is in {row.currency} but the wallet is in "
                    f"{wallet.currency}. Choose a {row.currency} wallet for the account."
                },
                status=400,
            )

        outgoing = row.direction == BankTransaction.OUT
        categories = ExpenseCategory if outgoing else IncomeCategory
        category = categories.objects.filter(
            pk=data.validated_data["category"], user=request.user
        ).first()
        if category is None:
            return Response({"category": ["Invalid category."]}, status=400)

        with db_transaction.atomic():
            fields = {
                "user": request.user,
                "category": category,
                "amount": row.amount,
                "note": row.counterparty[:30],
                "date": row.booked_on,
                "wallet": wallet,
            }
            if outgoing:
                row.transaction = Transaction.objects.create(**fields)
            else:
                row.income = Income.objects.create(**fields)
            row.status = BankTransaction.ACCEPTED
            row.save()
        return Response(BankTransactionSerializer(row).data)


class IgnoreView(APIView):
    def post(self, request, pk):
        row = _pending_row(request, pk)
        if row.status != BankTransaction.PENDING:
            return Response({"detail": "Already handled."}, status=status.HTTP_409_CONFLICT)
        row.status = BankTransaction.IGNORED
        row.save(update_fields=["status", "updated_at"])
        return Response(BankTransactionSerializer(row).data)
