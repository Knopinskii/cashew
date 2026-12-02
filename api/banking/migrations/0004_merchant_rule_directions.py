import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """Rules learn a direction. Existing rules (all for expenses) keep their
    category: it is renamed in place, not dropped and re-added."""

    dependencies = [
        ("banking", "0003_merchantrule"),
        ("finance", "0005_expensecategory_position"),
    ]

    operations = [
        migrations.RenameField("merchantrule", "category", "expense_category"),
        migrations.AlterField(
            model_name="merchantrule",
            name="expense_category",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="+",
                to="finance.expensecategory",
            ),
        ),
        migrations.AddField(
            model_name="merchantrule",
            name="direction",
            field=models.CharField(
                choices=[("out", "Out"), ("in", "In")], default="out", max_length=3
            ),
        ),
        migrations.AddField(
            model_name="merchantrule",
            name="income_category",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="+",
                to="finance.incomecategory",
            ),
        ),
        migrations.RemoveConstraint("merchantrule", "unique_pattern_per_user"),
        migrations.AddConstraint(
            "merchantrule",
            models.UniqueConstraint(
                fields=("user", "direction", "pattern"),
                name="unique_pattern_per_user_and_direction",
            ),
        ),
        migrations.AddConstraint(
            "merchantrule",
            models.CheckConstraint(
                condition=models.Q(
                    models.Q(("direction", "out"), ("expense_category__isnull", False), ("income_category__isnull", True)),
                    models.Q(("direction", "in"), ("expense_category__isnull", True), ("income_category__isnull", False)),
                    _connector="OR",
                ),
                name="rule_category_matches_direction",
            ),
        ),
    ]
