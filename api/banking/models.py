from django.db import models

from core.models import BaseModel


class BankConnection(BaseModel):
    """One consent given to one bank. It expires (banks cap it at roughly 90-180
    days), after which the user has to authorise again."""

    ACTIVE = "active"
    EXPIRED = "expired"
    STATUSES = [(ACTIVE, "Active"), (EXPIRED, "Expired")]

    user = models.ForeignKey(
        "users.User", on_delete=models.CASCADE, related_name="bank_connections"
    )
    aspsp_name = models.CharField(max_length=100)
    aspsp_country = models.CharField(max_length=2)
    session_id = models.CharField(max_length=100, unique=True)
    valid_until = models.DateTimeField()
    status = models.CharField(max_length=10, choices=STATUSES, default=ACTIVE)


class BankAccount(BaseModel):
    connection = models.ForeignKey(
        BankConnection, on_delete=models.CASCADE, related_name="accounts"
    )
    # Enable Banking's account identifier, valid only while the session is.
    uid = models.CharField(max_length=100)
    name = models.CharField(max_length=100, blank=True, default="")
    currency = models.CharField(max_length=3, blank=True, default="")
    # Where accepted transactions land. Null until the user picks one. The API
    # layer must check the wallet belongs to the same user as the connection.
    wallet = models.ForeignKey(
        "finance.Wallet", null=True, blank=True, on_delete=models.SET_NULL
    )
    last_synced_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["connection", "uid"], name="unique_account_per_connection"
            )
        ]


class MerchantRule(BaseModel):
    """'Names that start with this go in that category.' Created when the user
    accepts a transaction and chooses to remember it. Rules for money going out
    point at an expense category, rules for money coming in (a salary, a
    benefit) at an income category; the two never mix."""

    OUT = "out"
    IN = "in"
    DIRECTIONS = [(OUT, "Out"), (IN, "In")]

    user = models.ForeignKey(
        "users.User", on_delete=models.CASCADE, related_name="merchant_rules"
    )
    direction = models.CharField(max_length=3, choices=DIRECTIONS, default=OUT)
    # Normalised beginning of a counterparty name; see banking.merchants.
    pattern = models.CharField(max_length=100)
    expense_category = models.ForeignKey(
        "finance.ExpenseCategory",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="+",
    )
    income_category = models.ForeignKey(
        "finance.IncomeCategory",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="+",
    )

    @property
    def category(self):
        return self.expense_category if self.direction == self.OUT else self.income_category

    @property
    def category_id(self):
        return self.expense_category_id if self.direction == self.OUT else self.income_category_id

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "direction", "pattern"],
                name="unique_pattern_per_user_and_direction",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(direction="out", expense_category__isnull=False, income_category__isnull=True)
                    | models.Q(direction="in", income_category__isnull=False, expense_category__isnull=True)
                ),
                name="rule_category_matches_direction",
            ),
        ]


class BankTransaction(BaseModel):
    """What the bank reported, kept apart from finance.Transaction on purpose:
    a Transaction needs a category and a freshly imported row has none yet.
    Only an accepted row becomes a real Transaction."""

    PENDING = "pending"
    ACCEPTED = "accepted"
    IGNORED = "ignored"
    STATUSES = [(PENDING, "Pending"), (ACCEPTED, "Accepted"), (IGNORED, "Ignored")]

    OUT = "out"
    IN = "in"
    DIRECTIONS = [(OUT, "Out"), (IN, "In")]

    account = models.ForeignKey(
        BankAccount, on_delete=models.CASCADE, related_name="transactions"
    )
    # The bank's own entry_reference, or a fingerprint when it sends none.
    external_id = models.CharField(max_length=255)
    booked_on = models.DateField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)  # always positive
    currency = models.CharField(max_length=3)
    direction = models.CharField(max_length=3, choices=DIRECTIONS)
    counterparty = models.CharField(max_length=255, blank=True, default="")
    description = models.CharField(max_length=500, blank=True, default="")
    # ISO 18245 merchant category code, when the bank provides one.
    mcc = models.CharField(max_length=8, blank=True, default="")
    status = models.CharField(max_length=10, choices=STATUSES, default=PENDING)
    # Set when accepted: an outgoing row becomes a Transaction, an incoming
    # one becomes an Income. Never both.
    transaction = models.OneToOneField(
        "finance.Transaction", null=True, blank=True, on_delete=models.SET_NULL
    )
    income = models.OneToOneField(
        "finance.Income", null=True, blank=True, on_delete=models.SET_NULL
    )
    # Booked by a remembered name rather than by a click, and not yet looked at.
    needs_review = models.BooleanField(default=False)
    # The user took a booking back (or deleted it): from now on this row waits
    # for a hand-picked category and no rule books it again behind their back.
    manual_only = models.BooleanField(default=False)

    class Meta:
        ordering = ["-booked_on", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["account", "external_id"], name="unique_bank_entry_per_account"
            )
        ]
