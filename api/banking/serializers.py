from rest_framework import serializers

from banking.models import BankAccount, BankConnection, BankTransaction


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
    class Meta:
        model = BankTransaction
        fields = [
            "id", "account", "booked_on", "amount", "currency", "direction",
            "counterparty", "description", "mcc", "status",
        ]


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
