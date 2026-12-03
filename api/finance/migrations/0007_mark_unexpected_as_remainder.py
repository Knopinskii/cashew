from django.db import migrations


def mark(apps, schema_editor):
    """Categories already called "Unexpected" become the remainder category, one per user."""
    Category = apps.get_model("finance", "ExpenseCategory")
    seen = set()
    for category in Category.objects.filter(name__iexact="unexpected", category_type="floating"):
        if category.user_id not in seen:
            seen.add(category.user_id)
            category.is_remainder = True
            category.save(update_fields=["is_remainder"])


class Migration(migrations.Migration):
    dependencies = [("finance", "0006_month_plan")]
    operations = [migrations.RunPython(mark, migrations.RunPython.noop)]
