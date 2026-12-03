from rest_framework import serializers
from finance.models import IncomeCategory, ExpenseCategory, Income, Transaction, Wallet


class IncomeCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = IncomeCategory
        fields = ['id','name','monthly_amount']

   

class ExpenseCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ExpenseCategory
        fields = ['id','name','monthly_limit','category_type','is_remainder']

   

class IncomeSerializer(serializers.ModelSerializer):
    user = serializers.ReadOnlyField(source='user.username')
    category_detail = IncomeCategorySerializer(source='category', read_only=True)

    class Meta:
        model = Income
        fields = ['id', 'category', 'amount', 'note', 'date', 'user', 'wallet', 'category_detail']

    def validate_category(self, value):
        if value.user != self.context['request'].user:
            raise serializers.ValidationError("Invalid category.")
        return value
    
    def validate_wallet(self, value):
        if value.user != self.context['request'].user:
            raise serializers.ValidationError("Invalid wallet.")
        return value

class TransactionSerializer(serializers.ModelSerializer):
    user = serializers.ReadOnlyField(source='user.username')
    category_detail = ExpenseCategorySerializer(source='category', read_only=True)

    class Meta:
        model = Transaction
        fields = ['id', 'category', 'amount', 'note', 'date', 'user', 'wallet', 'category_detail']

    def validate_category(self, value):
        if value.user != self.context['request'].user:
            raise serializers.ValidationError("Invalid category.")
        return value
    
    def validate_wallet(self, value):
        if value.user != self.context['request'].user:
            raise serializers.ValidationError("Invalid wallet.")
        return value


class WalletSerializer(serializers.ModelSerializer):
    user = serializers.ReadOnlyField(source="user.username")

    class Meta:
        model = Wallet
        fields = ['user', 'name', 'currency', 'id']

class PeriodSerializer(serializers.Serializer):
    year = serializers.IntegerField(min_value=2000, max_value=2100)
    month = serializers.IntegerField(min_value=1, max_value=12)


class MonthPlanSerializer(serializers.Serializer):
    wallet = serializers.UUIDField()
    savings = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=0, allow_null=True, required=False
    )
    unexpected = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=0, allow_null=True, required=False
    )


class MonthLimitSerializer(serializers.Serializer):
    category = serializers.UUIDField()
    amount = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=0, allow_null=True
    )
    note = serializers.CharField(max_length=60, required=False, allow_blank=True)


class MonthIncomeSerializer(serializers.Serializer):
    category = serializers.UUIDField()
    amount = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=0, allow_null=True
    )
    # Also make it the usual amount for every month without its own.
    every_month = serializers.BooleanField(required=False, default=False)
