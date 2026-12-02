from rest_framework import serializers

from banking.merchants import MIN_PATTERN, best_rule, normalize, suggest_pattern
from banking.models import BankAccount, BankConnection, BankTransaction, MerchantRule
from finance.models import ExpenseCategory, IncomeCategory


class BankAccountSerializer(serializers.ModelSerializer):
    class Meta:
        model = BankAccount
        fields = ["id", "name", "currency", "wallet", "last_synced_at"]
        read_only_fields = ["id", "name", "currency", "last_synced_at"]

    def validate_wallet(self, wallet):
        if wallet is None:
            return wallet
        if wallet.user_id != self.context["request"].user.id:
            raise serializers.ValidationError("Invalid wallet.")
        # Amounts are stored without a currency, so a USD account feeding a EUR
        # wallet would silently add dollars to euros.
        currency = self.instance.currency
        if currency and wallet.currency != currency:
            raise serializers.ValidationError(
                f"This account is in {currency}; choose a {currency} wallet."
            )
        return wallet


class BankConnectionSerializer(serializers.ModelSerializer):
    accounts = BankAccountSerializer(many=True, read_only=True)

    class Meta:
        model = BankConnection
        fields = ["id", "aspsp_name", "aspsp_country", "valid_until", "status", "accounts"]


class BankTransactionSerializer(serializers.ModelSerializer):
    # Only filled for pending money-out rows in the inbox list, which supplies
    # the user's rules and known names through the serializer context.
    suggested_category = serializers.SerializerMethodField()
    suggested_pattern = serializers.SerializerMethodField()
    # Which bank it came from; matters as soon as there is more than one.
    bank = serializers.CharField(source="account.connection.aspsp_name", read_only=True)

    class Meta:
        model = BankTransaction
        fields = [
            "id", "account", "booked_on", "amount", "currency", "direction",
            "counterparty", "description", "mcc", "status", "bank",
            "suggested_category", "suggested_pattern",
        ]

    def _applies(self, row):
        return row.status == BankTransaction.PENDING and "rules" in self.context

    def _rule(self, row):
        # A rule for money going out never applies to money coming in.
        same_direction = [r for r in self.context["rules"] if r.direction == row.direction]
        return best_rule(same_direction, row.counterparty)

    def get_suggested_category(self, row):
        if not self._applies(row):
            return None
        rule = self._rule(row)
        return str(rule.category_id) if rule else None

    def get_suggested_pattern(self, row):
        if not self._applies(row) or not row.counterparty:
            return None
        if self._rule(row):
            return None  # already remembered
        return suggest_pattern(row.counterparty, self.context["names"].get(row.direction, ()))


class MerchantRuleSerializer(serializers.ModelSerializer):
    """Reads and writes a rule. `category` is one field whichever kind it is
    (see MerchantRule.category); which table it points into follows the
    direction, and the database CHECK is the last line of defence."""

    category = serializers.UUIDField(source="category_id")
    category_name = serializers.CharField(source="category.name", read_only=True)

    class Meta:
        model = MerchantRule
        fields = ["id", "pattern", "direction", "category", "category_name"]

    def validate_pattern(self, value):
        pattern = normalize(value)
        if len(pattern) < MIN_PATTERN:
            raise serializers.ValidationError(
                f"Use at least {MIN_PATTERN} letters of the name."
            )
        return pattern

    def validate(self, attrs):
        user = self.context["request"].user
        direction = attrs.get("direction", self.instance.direction if self.instance else None)
        if self.instance and direction != self.instance.direction:
            raise serializers.ValidationError(
                {"direction": "A rule cannot change direction; make a new one."}
            )
        outgoing = direction == MerchantRule.OUT
        kind = "expense_category" if outgoing else "income_category"
        model = ExpenseCategory if outgoing else IncomeCategory

        category_id = attrs.pop("category_id", None)
        if category_id is not None:
            category = model.objects.filter(pk=category_id, user=user).first()
            if category is None:
                raise serializers.ValidationError({"category": "Invalid category."})
            attrs[kind] = category

        pattern = attrs.get("pattern", self.instance.pattern if self.instance else None)
        clash = MerchantRule.objects.filter(user=user, direction=direction, pattern=pattern)
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError({"pattern": "You already have a rule for this."})
        return attrs


class ReviewRowSerializer(serializers.ModelSerializer):
    # The booking the row turned into: which category it landed in.
    category = serializers.SerializerMethodField()
    category_name = serializers.SerializerMethodField()
    bank = serializers.CharField(source="account.connection.aspsp_name", read_only=True)

    class Meta:
        model = BankTransaction
        fields = [
            "id", "booked_on", "amount", "currency", "direction", "bank",
            "counterparty", "description", "category", "category_name",
        ]

    def _booked(self, row):
        return row.transaction if row.direction == BankTransaction.OUT else row.income

    def get_category(self, row):
        booked = self._booked(row)
        return str(booked.category_id) if booked else None

    def get_category_name(self, row):
        booked = self._booked(row)
        return booked.category.name if booked else None


class ConnectSerializer(serializers.Serializer):
    bank_name = serializers.CharField(max_length=100)
    country = serializers.CharField(min_length=2, max_length=2)


class CallbackSerializer(serializers.Serializer):
    code = serializers.CharField()
    state = serializers.CharField()


class AcceptSerializer(serializers.Serializer):
    # An ExpenseCategory for money going out, an IncomeCategory for money
    # coming in; the view checks which, and that it belongs to the caller.
    category = serializers.UUIDField()
    # Optional: remember shops whose name starts with this for next time.
    remember_pattern = serializers.CharField(required=False, allow_blank=True)
