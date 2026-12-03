from django.db import models
from core.models import BaseModel

class IncomeCategory(BaseModel):
    name = models.CharField(max_length=30)
    user = models.ForeignKey("users.User", on_delete=models.CASCADE,related_name="income_categories")
    # What usually arrives from this source in a month; null means "do not plan it".
    monthly_amount = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)

    class Meta:
        verbose_name = "Income Category"
        verbose_name_plural = "Income Categories"
    
    def __str__(self):
        return self.name
    
class ExpenseCategory(BaseModel):
    STABLE = "stable"
    FLOATING = "floating"
    CATEGORY_TYPES = [
        (STABLE, "Stable"),
        (FLOATING, "Floating"),
    ]

    name = models.CharField(max_length=30)
    user = models.ForeignKey("users.User", on_delete=models.CASCADE, related_name='expense_categories')
    monthly_limit = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    # Rent and a phone bill repeat unchanged: the only question is whether they
    # are paid yet. Groceries swing month to month, where the pace is what
    # matters. Reporting on both the same way makes both less useful.
    category_type = models.CharField(
        max_length=8, choices=CATEGORY_TYPES, default=FLOATING
    )
    # Where the category sits on the Plan page. Positive numbers come first,
    # in order; 0 means "no preference" and sorts after them by limit.
    position = models.PositiveSmallIntegerField(default=0)
    # "Gets what is left": this category's limit is computed from the month's
    # income instead of being typed in (see finance.plan). At most one per user.
    is_remainder = models.BooleanField(default=False)

    class Meta:
        verbose_name = "Expense Category"
        verbose_name_plural = "Expense Categories"
        constraints = [
            models.UniqueConstraint(
                fields=["user"],
                condition=models.Q(is_remainder=True),
                name="one_remainder_category_per_user",
            )
        ]


    def __str__(self):
        return self.name

class Income(BaseModel):
    user = models.ForeignKey('users.User', on_delete=models.CASCADE)
    category = models.ForeignKey('IncomeCategory', on_delete=models.CASCADE)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    note = models.CharField(max_length=30,blank=True, default="") 
    date = models.DateField()
    wallet = models.ForeignKey('Wallet', on_delete=models.CASCADE )
    

    class Meta:
        verbose_name = "Income"
        verbose_name_plural = "Incomes"
        ordering = ['-date', '-created_at']

    def __str__(self):
        return f"{self.amount} - {self.category}"
    
class Transaction(BaseModel):
    user = models.ForeignKey('users.User', on_delete=models.CASCADE, related_name='transactions')
    category = models.ForeignKey('ExpenseCategory', on_delete=models.CASCADE)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    note = models.CharField(max_length=30,blank=True, default="")
    date = models.DateField()
    wallet = models.ForeignKey('Wallet', on_delete=models.CASCADE )

    class Meta:
        verbose_name = "Transaction"
        verbose_name_plural = "Transactions"
        ordering = ['-date', '-created_at']

    def __str__(self):
        return f"{self.amount} - {self.category}"
    

class Wallet(BaseModel): 
    
    CURRENCY_CHOICES = [
    ('USD', 'Dollar'),
    ('EUR', 'Euro'),
    ('RUB', 'Ruble'),
]


    user = models.ForeignKey("users.User", on_delete=models.CASCADE, related_name='wallets')
    name = models.CharField(max_length=30)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES, default='EUR')


    def __str__(self):
        return self.name
    



class MonthLimit(BaseModel):
    """A category's limit for one month only, overriding its usual one. This is
    also how a one-off bill is planned ahead: January's limit for "Bills" is
    120, noted "insurance", and no transaction exists until the bank reports it."""

    category = models.ForeignKey(
        ExpenseCategory, on_delete=models.CASCADE, related_name="month_limits"
    )
    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    note = models.CharField(max_length=60, blank=True, default="")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["category", "year", "month"], name="one_limit_per_category_and_month"
            )
        ]


class MonthPlan(BaseModel):
    """What the user decided for one wallet in one month."""

    wallet = models.ForeignKey("finance.Wallet", on_delete=models.CASCADE, related_name="month_plans")
    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()
    # Null: carry the latest earlier month's goal.
    savings = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    # Null: compute the remainder category's limit; otherwise the typed value.
    unexpected = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["wallet", "year", "month"], name="one_plan_per_wallet_and_month"
            )
        ]


class MonthIncome(BaseModel):
    """What one income source is expected to bring in one month only."""

    category = models.ForeignKey(
        IncomeCategory, on_delete=models.CASCADE, related_name="month_amounts"
    )
    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()
    amount = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["category", "year", "month"], name="one_income_plan_per_category_and_month"
            )
        ]
