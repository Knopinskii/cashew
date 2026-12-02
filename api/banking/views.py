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

from banking import booking, client, services
from banking.merchants import MIN_PATTERN, normalize
from banking.models import BankAccount, BankConnection, BankTransaction, MerchantRule
from banking.serializers import (
    AcceptSerializer,
    BankAccountSerializer,
    BankConnectionSerializer,
    BankTransactionSerializer,
    CallbackSerializer,
    ConnectSerializer,
    MerchantRuleSerializer,
    ReviewRowSerializer,
)
from finance.models import ExpenseCategory, IncomeCategory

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


class ConnectionDetailView(generics.DestroyAPIView):
    """Remove a connection that has no accounts: the bank said yes but shared
    nothing, so there is nothing to keep. Disconnecting a bank that has accounts
    would also drop its imported history, so that is refused for now."""

    def get_queryset(self):
        return BankConnection.objects.filter(user=self.request.user)

    def destroy(self, request, *args, **kwargs):
        connection = self.get_object()
        if connection.accounts.exists():
            return Response(
                {"detail": "This connection has accounts and cannot be removed here."},
                status=status.HTTP_409_CONFLICT,
            )
        connection.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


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
        waiting_before = BankTransaction.objects.filter(
            account__connection__user=request.user, needs_review=True
        ).count()
        try:
            new = services.sync_account(account)
        except client.BankingError:
            return bank_unavailable()
        waiting_after = BankTransaction.objects.filter(
            account__connection__user=request.user, needs_review=True
        ).count()
        return Response({"new": new, "auto_booked": max(waiting_after - waiting_before, 0)})


class InboxView(generics.ListAPIView):
    serializer_class = BankTransactionSerializer

    def get_queryset(self):
        wanted = self.request.query_params.get("status", BankTransaction.PENDING)
        return BankTransaction.objects.filter(
            account__connection__user=self.request.user, status=wanted
        ).select_related("account__connection")

    def get_serializer_context(self):
        context = super().get_serializer_context()
        user = self.request.user
        context["rules"] = list(MerchantRule.objects.filter(user=user))
        # Every name the user has seen, per direction, so a suggested pattern can
        # be one that other shops of the same chain share.
        names = {BankTransaction.OUT: set(), BankTransaction.IN: set()}
        for direction, counterparty in BankTransaction.objects.filter(
            account__connection__user=user
        ).values_list("direction", "counterparty"):
            names[direction].add(counterparty)
        context["names"] = names
        return context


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
        problem = booking.wallet_problem(request.user, row)
        if problem:
            return Response({"detail": problem}, status=400)

        outgoing = row.direction == BankTransaction.OUT
        categories = ExpenseCategory if outgoing else IncomeCategory
        category = categories.objects.filter(
            pk=data.validated_data["category"], user=request.user
        ).first()
        if category is None:
            return Response({"category": ["Invalid category."]}, status=400)

        pattern = normalize(data.validated_data.get("remember_pattern", ""))
        if pattern:
            if len(pattern) < MIN_PATTERN or not normalize(row.counterparty).startswith(pattern):
                return Response(
                    {"remember_pattern": ["It must be the beginning of this name."]},
                    status=400,
                )

        with db_transaction.atomic():
            booking.book(request.user, row, category)
            if pattern:
                # The category goes in the field that matches the direction; the
                # database refuses a rule that fills the wrong one.
                kind = "expense_category" if outgoing else "income_category"
                MerchantRule.objects.update_or_create(
                    user=request.user,
                    direction=row.direction,
                    pattern=pattern,
                    defaults={kind: category},
                )
                # The name is remembered, so the other waiting rows it covers
                # are booked now and shown for review, not left to be clicked.
                booking.auto_book_pending(request.user, needs_review=True)
        return Response(BankTransactionSerializer(row).data)


class AcceptSuggestedView(APIView):
    """Book the waiting rows a remembered name already covers. Normally a sync or
    a new rule has done this already; rows left over (a wallet was missing at
    the time) are picked up here, and pressing the button is the confirmation."""

    def post(self, request):
        accepted, skipped = booking.auto_book_pending(request.user, needs_review=False, include_manual=True)
        return Response({"accepted": accepted, "skipped": skipped})


class RuleListView(generics.ListCreateAPIView):
    serializer_class = MerchantRuleSerializer
    pagination_class = None

    def get_queryset(self):
        return MerchantRule.objects.filter(user=self.request.user).select_related(
            "expense_category", "income_category"
        )

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)
        # Same as remembering a name from the inbox: waiting rows it covers are
        # booked now and shown for review.
        booking.auto_book_pending(self.request.user, needs_review=True)


class RuleDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = MerchantRuleSerializer
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return MerchantRule.objects.filter(user=self.request.user).select_related(
            "expense_category", "income_category"
        )

    def perform_update(self, serializer):
        serializer.save()
        booking.auto_book_pending(self.request.user, needs_review=True)


class RulePreviewView(APIView):
    """How many waiting rows a pattern would catch, shown before saving."""

    def get(self, request):
        pattern = normalize(request.query_params.get("pattern", ""))
        direction = request.query_params.get("direction", BankTransaction.OUT)
        if len(pattern) < MIN_PATTERN or direction not in (BankTransaction.OUT, BankTransaction.IN):
            return Response({"matches": 0})
        names = BankTransaction.objects.filter(
            account__connection__user=request.user,
            status=BankTransaction.PENDING,
            direction=direction,
        ).values_list("counterparty", flat=True)
        return Response({"matches": sum(normalize(n).startswith(pattern) for n in names)})


class IgnoreView(APIView):
    def post(self, request, pk):
        row = _pending_row(request, pk)
        if row.status != BankTransaction.PENDING:
            return Response({"detail": "Already handled."}, status=status.HTTP_409_CONFLICT)
        row.status = BankTransaction.IGNORED
        row.save(update_fields=["status", "updated_at"])
        return Response(BankTransactionSerializer(row).data)


class IgnoreAllView(APIView):
    """Skip everything still waiting for a category."""

    def post(self, request):
        skipped = BankTransaction.objects.filter(
            account__connection__user=request.user, status=BankTransaction.PENDING
        ).update(status=BankTransaction.IGNORED)
        return Response({"skipped": skipped})


def _review_rows(user):
    return BankTransaction.objects.filter(
        account__connection__user=user,
        status=BankTransaction.ACCEPTED,
        needs_review=True,
    ).select_related("transaction__category", "income__category", "account__connection")


def _review_row(request, pk):
    return get_object_or_404(_review_rows(request.user), pk=pk)


class ReviewListView(generics.ListAPIView):
    """What a remembered name booked by itself and the user has not yet looked at."""

    serializer_class = ReviewRowSerializer
    pagination_class = None

    def get_queryset(self):
        return _review_rows(self.request.user)


class ReviewConfirmView(APIView):
    def post(self, request, pk):
        row = _review_row(request, pk)
        row.needs_review = False
        row.save(update_fields=["needs_review", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class ReviewConfirmAllView(APIView):
    def post(self, request):
        confirmed = _review_rows(request.user).update(needs_review=False)
        return Response({"confirmed": confirmed})


class ReviewRemoveAllView(APIView):
    """Take back every automatic booking still waiting for a look, and skip the
    bank rows behind them for good. Deleting a booking reopens its bank row (see
    banking.signals); the rows are then marked skipped, so a later sync does not
    bring them back."""

    def post(self, request):
        with db_transaction.atomic():
            rows = list(_review_rows(request.user))
            for row in rows:
                (row.transaction if row.direction == BankTransaction.OUT else row.income).delete()
            BankTransaction.objects.filter(pk__in=[r.pk for r in rows]).update(
                status=BankTransaction.IGNORED, needs_review=False
            )
        return Response({"removed": len(rows)})


class ReviewCategoryView(APIView):
    """Correct the category of one booking. Only this booking changes: a rule
    covers a whole name, and one odd purchase is no reason to rewrite it (remove
    a wrong rule from the bank page instead)."""

    def post(self, request, pk):
        data = AcceptSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        row = _review_row(request, pk)

        outgoing = row.direction == BankTransaction.OUT
        categories = ExpenseCategory if outgoing else IncomeCategory
        category = categories.objects.filter(
            pk=data.validated_data["category"], user=request.user
        ).first()
        if category is None:
            return Response({"category": ["Invalid category."]}, status=400)

        booked = row.transaction if outgoing else row.income
        with db_transaction.atomic():
            booked.category = category
            booked.save(update_fields=["category", "updated_at"])
            row.needs_review = False
            row.save(update_fields=["needs_review", "updated_at"])
        return Response(ReviewRowSerializer(_review_row_or_self(row)).data)


def _review_row_or_self(row):
    # The row has just left the review list, so it is read back directly.
    return BankTransaction.objects.select_related(
        "transaction__category", "income__category", "account__connection"
    ).get(pk=row.pk)


class ReviewUndoView(APIView):
    """Take the booking back. Deleting it sends the bank row to the inbox (see
    banking.signals), where it waits for a category chosen by hand."""

    def post(self, request, pk):
        row = _review_row(request, pk)
        (row.transaction if row.direction == BankTransaction.OUT else row.income).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class SummaryView(APIView):
    """Two numbers for the badge on the Inbox link."""

    def get(self, request):
        rows = BankTransaction.objects.filter(account__connection__user=request.user)
        return Response(
            {
                "pending": rows.filter(status=BankTransaction.PENDING).count(),
                "to_check": rows.filter(
                    status=BankTransaction.ACCEPTED, needs_review=True
                ).count(),
            }
        )
