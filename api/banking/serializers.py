from rest_framework import serializers

from banking.merchants import best_rule, suggest_pattern
from banking.models import BankAccount, BankConnection, BankTransaction, MerchantRule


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

    class Meta:
        model = BankTransaction
        fields = [
            "id", "account", "booked_on", "amount", "currency", "direction",
            "counterparty", "description", "mcc", "status",
            "suggested_category", "suggested_pattern",
        ]

    def _applies(self, row):
        return (
            row.status == BankTransaction.PENDING
            and row.direction == BankTransaction.OUT
            and "rules" in self.context
        )

    def get_suggested_category(self, row):
        if not self._applies(row):
            return None
        rule = best_rule(self.context["rules"], row.counterparty)
        return str(rule.category_id) if rule else None

    def get_suggested_pattern(self, row):
        if not self._applies(row) or not row.counterparty:
            return None
        if best_rule(self.context["rules"], row.counterparty):
            return None  # already remembered
        return suggest_pattern(row.counterparty, self.context["names"])


class MerchantRuleSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)

    class Meta:
        model = MerchantRule
        fields = ["id", "pattern", "category", "category_name"]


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
