from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from finance.models import ExpenseCategory, Income, IncomeCategory, Transaction, Wallet

User = get_user_model()


class RefreshTokenTests(TestCase):
    """The frontend renews access tokens in the background; if this flow breaks
    the symptom is everyone being signed out, which is worth a test."""

    def setUp(self):
        self.password = "not-a-real-password"
        self.user = User.objects.create_user(
            username="renewer", email="renewer@example.com", password=self.password
        )
        self.client = APIClient()

    def test_refresh_returns_a_working_access_token(self):
        login = self.client.post(
            "/api/auth/jwt/create/",
            {"email": self.user.email, "password": self.password},
        )
        self.assertIn("refresh", login.cookies, "login must set the refresh cookie")

        refreshed = self.client.post("/api/auth/jwt/refresh/")
        self.assertEqual(refreshed.status_code, 200)
        access = refreshed.json()["access"]
        self.assertNotEqual(access, login.json()["access"])

        self.client.credentials(HTTP_AUTHORIZATION=f"JWT {access}")
        self.assertEqual(self.client.get("/api/finance/stats/").status_code, 200)

    def test_a_junk_refresh_cookie_is_rejected(self):
        self.client.cookies["refresh"] = "not.a.token"
        self.assertEqual(self.client.post("/api/auth/jwt/refresh/").status_code, 401)

    def test_refresh_outlives_access(self):
        # The whole point of the pair: access is short lived, refresh carries
        # the session. Equal lifetimes would sign the user out on schedule.
        self.assertGreater(
            settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"],
            settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"],
        )


class PaginationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="lister", email="lister@example.com", password="pw"
        )
        self.wallet = Wallet.objects.create(user=self.user, name="Main", currency="EUR")
        self.category = ExpenseCategory.objects.create(user=self.user, name="Food")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def make_transactions(self, count):
        Transaction.objects.bulk_create(
            Transaction(
                user=self.user,
                wallet=self.wallet,
                category=self.category,
                amount=Decimal("1.00"),
                date=date(2025, 1, 1) + timedelta(days=index),
            )
            for index in range(count)
        )

    def test_transactions_come_back_in_an_envelope(self):
        self.make_transactions(3)
        payload = self.client.get("/api/finance/transactions/").json()

        self.assertEqual(payload["count"], 3)
        self.assertIsNone(payload["next"])
        self.assertEqual(len(payload["results"]), 3)

    def test_a_long_list_is_split_and_nothing_is_lost(self):
        self.make_transactions(60)

        first = self.client.get("/api/finance/transactions/").json()
        self.assertEqual(first["count"], 60)
        self.assertEqual(len(first["results"]), 50)
        self.assertIsNotNone(first["next"], "a second page must be advertised")

        second = self.client.get("/api/finance/transactions/", {"page": 2}).json()
        self.assertEqual(len(second["results"]), 10)
        self.assertIsNone(second["next"])

        # The client walks the pages; the two together must be the whole set
        # with nothing repeated. A page that repeats or drops rows is the exact
        # failure the ordering on the model exists to prevent.
        ids = [row["id"] for row in first["results"] + second["results"]]
        self.assertEqual(len(set(ids)), 60)

    def test_small_collections_are_not_paginated(self):
        # Wallets and categories are bounded by how people use the app, so they
        # stay plain lists rather than making every caller unwrap six rows.
        for url in (
            "/api/finance/wallets/",
            "/api/finance/expense-categories/",
            "/api/finance/income-categories/",
        ):
            with self.subTest(url=url):
                self.assertIsInstance(self.client.get(url).json(), list)


class IsolationTests(TestCase):
    """Two users, one database. These are the failures you learn about from the
    person they happened to, so they are worth asserting rather than assuming."""

    def setUp(self):
        self.owner = User.objects.create_user(
            username="owner", email="owner@example.com", password="pw"
        )
        self.stranger = User.objects.create_user(
            username="stranger", email="stranger@example.com", password="pw"
        )
        self.owner_wallet = Wallet.objects.create(
            user=self.owner, name="Mine", currency="EUR"
        )
        self.owner_category = ExpenseCategory.objects.create(
            user=self.owner, name="Food"
        )
        self.stranger_category = ExpenseCategory.objects.create(
            user=self.stranger, name="Theirs"
        )
        self.client = APIClient()
        self.client.force_authenticate(self.stranger)

    def test_a_stranger_cannot_spend_from_someone_elses_wallet(self):
        response = self.client.post(
            "/api/finance/transactions/",
            {
                "wallet": str(self.owner_wallet.id),
                "category": str(self.stranger_category.id),
                "amount": "10.00",
                "date": "2025-02-01",
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(Transaction.objects.filter(wallet=self.owner_wallet).count(), 0)

    def test_a_stranger_cannot_use_someone_elses_category(self):
        stranger_wallet = Wallet.objects.create(
            user=self.stranger, name="Theirs", currency="EUR"
        )
        response = self.client.post(
            "/api/finance/transactions/",
            {
                "wallet": str(stranger_wallet.id),
                "category": str(self.owner_category.id),
                "amount": "10.00",
                "date": "2025-02-01",
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(Transaction.objects.count(), 0)

    def test_a_stranger_cannot_read_someone_elses_transactions(self):
        Transaction.objects.create(
            user=self.owner,
            wallet=self.owner_wallet,
            category=self.owner_category,
            amount=Decimal("99.00"),
            date=date(2025, 2, 1),
        )

        payload = self.client.get("/api/finance/transactions/").json()
        self.assertEqual(payload["count"], 0)

    def test_a_stranger_cannot_edit_someone_elses_transaction(self):
        theirs = Transaction.objects.create(
            user=self.owner,
            wallet=self.owner_wallet,
            category=self.owner_category,
            amount=Decimal("99.00"),
            date=date(2025, 2, 1),
        )

        # Not in the stranger's queryset at all, so it may as well not exist.
        response = self.client.patch(
            f"/api/finance/transactions/{theirs.id}/", {"amount": "1.00"}
        )
        self.assertEqual(response.status_code, 404)
        theirs.refresh_from_db()
        self.assertEqual(theirs.amount, Decimal("99.00"))


class DefaultWalletTests(TestCase):
    def test_a_new_account_gets_a_wallet(self):
        # Without one there is nowhere to record a transaction, and the way to
        # fix that is buried in Settings.
        user = User.objects.create_user(
            username="newcomer", email="newcomer@example.com", password="pw"
        )

        wallets = Wallet.objects.filter(user=user)
        self.assertEqual(wallets.count(), 1)
        self.assertEqual(wallets.first().name, "Main")

    def test_saving_a_user_again_does_not_add_another(self):
        user = User.objects.create_user(
            username="newcomer", email="newcomer@example.com", password="pw"
        )
        user.username = "renamed"
        user.save()

        self.assertEqual(Wallet.objects.filter(user=user).count(), 1)

    def test_categories_are_left_to_the_user(self):
        # A wallet is unavoidable; a list of categories is an opinion about how
        # someone spends their money.
        user = User.objects.create_user(
            username="newcomer", email="newcomer@example.com", password="pw"
        )

        self.assertEqual(ExpenseCategory.objects.filter(user=user).count(), 0)


class AdminExposureTests(TestCase):
    """The stock admin shows every user's rows in one list. Registering a finance
    model without an owner filter would quietly undo the isolation tests above."""

    def test_no_finance_model_is_in_the_admin(self):
        from django.apps import apps
        from django.contrib import admin

        leaked = [
            model.__name__
            for model in apps.get_app_config("finance").get_models()
            if admin.site.is_registered(model)
        ]
        self.assertEqual(leaked, [], "finance models must not be in the admin")


class StatsPositionTests(TestCase):
    def test_stats_reports_the_category_position_for_the_plan_page(self):
        user = User.objects.create_user(username="orderer", email="orderer@example.com", password="x")
        ExpenseCategory.objects.create(user=user, name="Everyday", position=1)
        ExpenseCategory.objects.create(user=user, name="Misc")
        client = APIClient()
        client.force_authenticate(user)
        payload = {row["category_name"]: row for row in client.get("/api/finance/stats/").json()["categories"]}
        self.assertEqual(payload["Everyday"]["position"], 1)
        self.assertEqual(payload["Misc"]["position"], 0, "no preference by default")


class IncomeCategoryRenameTests(TestCase):
    def setUp(self):
        self.me = User.objects.create_user(username="renamer", email="renamer@example.com", password="x")
        self.other = User.objects.create_user(username="intruder", email="intruder@example.com", password="x")
        self.category = IncomeCategory.objects.create(user=self.me, name="Salary")

    def patch(self, user, name):
        client = APIClient()
        client.force_authenticate(user)
        return client.patch(f"/api/finance/income-categories/{self.category.pk}/", {"name": name}, format="json")

    def test_the_owner_can_rename_a_category_and_it_keeps_its_incomes(self):
        wallet = Wallet.objects.create(user=self.me, name="Main")
        income = Income.objects.create(
            user=self.me, category=self.category, amount="100", date=date(2026, 12, 1), wallet=wallet
        )
        self.assertEqual(self.patch(self.me, "Pay").status_code, 200)
        self.category.refresh_from_db()
        income.refresh_from_db()
        self.assertEqual((self.category.name, income.category_id), ("Pay", self.category.pk))

    def test_someone_else_cannot_rename_it(self):
        self.assertEqual(self.patch(self.other, "Hacked").status_code, 404)
        self.category.refresh_from_db()
        self.assertEqual(self.category.name, "Salary")

    def test_a_name_that_is_too_long_is_refused(self):
        self.assertEqual(self.patch(self.me, "x" * 31).status_code, 400)


class ExpenseCategoryRenameTests(TestCase):
    def setUp(self):
        self.me = User.objects.create_user(username="exrenamer", email="exrenamer@example.com", password="x")
        self.other = User.objects.create_user(username="exintruder", email="exintruder@example.com", password="x")
        self.category = ExpenseCategory.objects.create(
            user=self.me, name="Everyday", monthly_limit="730", category_type=ExpenseCategory.FLOATING, position=1
        )

    def patch(self, user, data):
        client = APIClient()
        client.force_authenticate(user)
        return client.patch(f"/api/finance/expense-categories/{self.category.pk}/", data, format="json")

    def test_renaming_with_a_new_limit_changes_both_and_keeps_everything_else(self):
        wallet = Wallet.objects.create(user=self.me, name="Main")
        tx = Transaction.objects.create(
            user=self.me, category=self.category, amount="5", date=date(2026, 12, 1), wallet=wallet
        )
        self.assertEqual(self.patch(self.me, {"name": "Household", "monthly_limit": "800"}).status_code, 200)
        self.category.refresh_from_db()
        tx.refresh_from_db()
        self.assertEqual((self.category.name, str(self.category.monthly_limit)), ("Household", "800.00"))
        self.assertEqual((self.category.category_type, self.category.position), ("floating", 1))
        self.assertEqual(tx.category_id, self.category.pk, "its spending stays attached")

    def test_the_limit_can_still_be_changed_alone_or_cleared(self):
        self.assertEqual(self.patch(self.me, {"monthly_limit": "10"}).status_code, 200)
        self.assertEqual(self.patch(self.me, {"monthly_limit": None}).status_code, 200)
        self.category.refresh_from_db()
        self.assertEqual((self.category.name, self.category.monthly_limit), ("Everyday", None))

    def test_someone_else_cannot_rename_it(self):
        self.assertEqual(self.patch(self.other, {"name": "Hacked"}).status_code, 404)
        self.category.refresh_from_db()
        self.assertEqual(self.category.name, "Everyday")

    def test_an_empty_or_too_long_name_is_refused(self):
        self.assertEqual(self.patch(self.me, {"name": ""}).status_code, 400)
        self.assertEqual(self.patch(self.me, {"name": "x" * 31}).status_code, 400)


class MonthPlanTests(TestCase):
    """remainder = income - savings - every other category's max(limit, spent)."""

    def setUp(self):
        self.me = User.objects.create_user(username="plan", email="plan@example.com", password="x")
        self.wallet = Wallet.objects.create(user=self.me, name="Main")

        def make(name, **kw):
            return ExpenseCategory.objects.create(user=self.me, name=name, **kw)

        self.rent = make("Rent", monthly_limit=900, category_type="stable")
        self.food = make("Food", monthly_limit=500)
        self.rest = make("Unexpected", is_remainder=True)
        self.bills = make("Bills")
        salary = IncomeCategory.objects.create(user=self.me, name="Salary")
        Income.objects.create(
            user=self.me, wallet=self.wallet, category=salary, amount=2000, date=date(2026, 12, 1)
        )
        self.client = APIClient()
        self.client.force_authenticate(self.me)

    def get(self, month=12, year=2026):
        body = self.client.get(
            "/api/finance/stats/", {"wallet_id": str(self.wallet.pk), "month": month, "year": year}
        ).json()
        return body["summary"], {r["category_name"]: r for r in body["categories"]}

    def spend(self, category, amount, day=date(2026, 12, 2)):
        Transaction.objects.create(
            user=self.me, wallet=self.wallet, category=category, amount=amount, date=day
        )

    def put(self, path, **body):
        data = {"year": 2026, "month": 12, **body}
        return self.client.put(path, data, format="json")

    def set_plan(self, **body):
        return self.put("/api/finance/plan/", wallet=str(self.wallet.pk), **body)

    def test_the_remainder_is_income_minus_savings_and_limits(self):
        self.set_plan(savings=200)
        summary, rows = self.get()
        self.assertEqual(summary["auto_unexpected"], 2000 - 200 - 900 - 500)
        self.assertEqual(rows["Unexpected"]["monthly_limit"], 400)

    def test_going_over_a_limit_moves_the_excess_into_the_remainder(self):
        self.spend(self.food, 570)
        summary, rows = self.get()

        # The limit that was set stands, and the category is shown spending it.
        self.assertEqual(rows["Food"]["monthly_limit"], 500)
        self.assertEqual(rows["Food"]["spent"], 500)
        # What it really cost is kept, so the page can still say so.
        self.assertEqual(rows["Food"]["actual_spent"], 570)
        self.assertEqual(rows["Food"]["moved_out"], 70)

        # The excess lands in the remainder as spending, named.
        self.assertEqual(rows["Unexpected"]["monthly_limit"], 2000 - 900 - 500)
        self.assertEqual(rows["Unexpected"]["spent"], 70)
        self.assertEqual(summary["overspent"], [{"name": "Food", "over": 70}])
        self.assertEqual(summary["absorbed"], 70)

    def test_moving_the_excess_changes_nothing_about_the_money(self):
        """The old model took the excess off the remainder's allowance. This one
        spends it from the allowance instead, which has to come to the same."""
        self.spend(self.food, 570)
        _, rows = self.get()
        rest = rows["Unexpected"]

        left = rest["monthly_limit"] - rest["spent"]
        self.assertEqual(left, 2000 - 900 - 500 - 70)

    def test_nothing_is_counted_twice_or_lost(self):
        self.spend(self.food, 570)
        self.spend(self.rest, 30)
        summary, rows = self.get()

        # Every row's own figure, added up, is what was really spent.
        self.assertEqual(sum(r["spent"] for r in rows.values()), 600)
        self.assertEqual(summary["spent"], 600)

    def test_without_a_remainder_nothing_moves(self):
        self.rest.delete()
        self.spend(self.food, 570)
        summary, rows = self.get()

        self.assertEqual(rows["Food"]["spent"], 570)
        self.assertEqual(rows["Food"]["moved_out"], 0)
        self.assertEqual(summary["absorbed"], 0)
        # The allowance still has to answer for it, as it used to.
        self.assertEqual(summary["auto_unexpected"], 2000 - 900 - 500 - 70)

    def test_spending_in_a_category_without_a_limit_counts_too(self):
        self.spend(self.bills, 50)
        _, rows = self.get()
        self.assertEqual(rows["Unexpected"]["monthly_limit"], 550)

    def test_a_shortfall_is_negative_not_zero(self):
        self.set_plan(savings=1000)
        summary, _ = self.get()
        self.assertEqual(summary["auto_unexpected"], -400)

    def test_saved_is_income_minus_everything_spent(self):
        self.spend(self.rest, 1900)
        summary, _ = self.get()
        self.assertEqual(summary["saved"], 100)

    def test_a_typed_unexpected_wins_until_cleared(self):
        self.set_plan(unexpected=150)
        summary, rows = self.get()
        self.assertEqual((rows["Unexpected"]["monthly_limit"], summary["auto_unexpected"]), (150, 600))
        self.set_plan(unexpected=None)
        self.assertEqual(self.get()[1]["Unexpected"]["monthly_limit"], 600)

    def test_savings_carry_forward_but_not_backward_and_setting_one_field_keeps_the_other(self):
        self.set_plan(savings=200)
        self.set_plan(unexpected=10)
        self.assertEqual(self.get()[0]["savings"], 200)
        self.assertEqual(self.get(month=1, year=2027)[0]["savings"], 200)
        self.assertEqual(self.get(month=11)[0]["savings"], 0)

    def test_a_limit_changed_for_one_month_leaves_the_others_alone(self):
        response = self.put(
            "/api/finance/plan/limit/", category=str(self.bills.pk), amount=120,
            note="insurance", year=2027, month=1,
        )
        self.assertEqual(response.status_code, 204)
        january = self.get(month=1, year=2027)[1]["Bills"]
        self.assertEqual((january["monthly_limit"], january["note"], january["overridden"]), (120, "insurance", True))
        self.assertIsNone(self.get()[1]["Bills"]["monthly_limit"])

        self.put("/api/finance/plan/limit/", category=str(self.bills.pk), amount=None, year=2027, month=1)
        self.assertFalse(self.get(month=1, year=2027)[1]["Bills"]["overridden"])

    def test_only_one_category_takes_the_remainder(self):
        url = f"/api/finance/expense-categories/{self.bills.pk}/"
        self.assertEqual(self.client.patch(url, {"is_remainder": True}, format="json").status_code, 200)
        self.assertEqual(
            list(ExpenseCategory.objects.filter(is_remainder=True).values_list("name", flat=True)), ["Bills"]
        )

    def test_a_stranger_cannot_read_or_change_my_plan(self):
        stranger = User.objects.create_user(username="s", email="s@example.com", password="x")
        self.client.force_authenticate(stranger)
        self.assertEqual(self.set_plan(savings=1).status_code, 404)
        self.assertEqual(
            self.put("/api/finance/plan/limit/", category=str(self.food.pk), amount=1).status_code, 404
        )
        self.assertEqual(
            self.client.get("/api/finance/stats/", {"wallet_id": str(self.wallet.pk)}).status_code, 404
        )

    def test_bad_input_is_rejected(self):
        self.assertEqual(self.set_plan(savings=-5).status_code, 400)
        self.assertEqual(self.set_plan(month=13).status_code, 400)
        self.assertEqual(self.client.get("/api/finance/stats/", {"month": "abc"}).status_code, 400)


class IncomePlanTests(TestCase):
    """Expected income per source. Dates are relative to today because a running
    month and a finished one are counted differently."""

    def setUp(self):
        self.today = date.today().replace(day=1)
        self.me = User.objects.create_user(username="inc", email="inc@example.com", password="x")
        self.wallet = Wallet.objects.create(user=self.me, name="Main")
        self.salary = IncomeCategory.objects.create(user=self.me, name="Salary", monthly_amount=1600)
        self.kela = IncomeCategory.objects.create(user=self.me, name="Kela")
        ExpenseCategory.objects.create(user=self.me, name="Rent", monthly_limit=900, category_type="stable")
        ExpenseCategory.objects.create(user=self.me, name="Unexpected", is_remainder=True)
        self.client = APIClient()
        self.client.force_authenticate(self.me)

    def summary(self, day=None):
        day = day or self.today
        return self.client.get(
            "/api/finance/stats/",
            {"wallet_id": str(self.wallet.pk), "month": day.month, "year": day.year},
        ).json()["summary"]

    def receive(self, category, amount, day=None):
        Income.objects.create(
            user=self.me, wallet=self.wallet, category=category, amount=amount, date=day or self.today
        )

    def expect(self, category, amount, **extra):
        return self.client.put(
            "/api/finance/plan/income/",
            {"category": str(category.pk), "amount": amount, "year": self.today.year,
             "month": self.today.month, **extra},
            format="json",
        )

    def test_expected_money_counts_before_it_arrives(self):
        s = self.summary()
        self.assertEqual((s["income"], s["income_received"], s["auto_unexpected"]), (1600, 0, 700))

    def test_arrived_money_is_not_added_on_top_of_the_plan(self):
        self.receive(self.salary, 1620)
        self.assertEqual(self.summary()["income"], 1620)

    def test_a_part_payment_keeps_the_expected_amount_until_closed(self):
        self.receive(self.salary, 500)
        self.assertEqual(self.summary()["income"], 1600)
        self.expect(self.salary, 500)
        self.assertEqual(self.summary()["income"], 500)

    def test_a_source_without_a_plan_counts_what_arrived(self):
        self.receive(self.kela, 300)
        s = self.summary()
        self.assertEqual((s["income"], s["income_planned"]), (1900, 1900))

    def test_a_finished_month_counts_only_what_arrived(self):
        last = date(self.today.year - 1, 1, 1)
        self.receive(self.salary, 100, day=last)
        s = self.summary(last)
        self.assertEqual((s["month_over"], s["income"]), (True, 100))

    def test_removing_for_one_month_or_every_month(self):
        self.expect(self.salary, 0)
        self.assertEqual(self.summary()["income"], 0)
        self.salary.refresh_from_db()
        self.assertEqual(self.salary.monthly_amount, 1600)
        self.expect(self.salary, None, every_month=True)
        salary = next(r for r in self.summary()["sources"] if r["name"] == "Salary")
        self.assertEqual((salary["planned"], salary["usual"]), (None, None))

    def test_one_month_or_every_month(self):
        self.expect(self.kela, 300)
        self.salary.refresh_from_db()
        next_year = self.today.replace(year=self.today.year + 1)
        self.assertEqual((self.summary()["income"], self.summary(next_year)["income"]), (1900, 1600))
        self.expect(self.kela, 300, every_month=True)
        self.assertEqual(self.summary(next_year)["income"], 1900)

    def test_forecast_meets_the_goal_until_something_goes_wrong(self):
        self.client.put(
            "/api/finance/plan/",
            {"wallet": str(self.wallet.pk), "savings": 200, "year": self.today.year, "month": self.today.month},
            format="json",
        )
        self.assertEqual(self.summary()["forecast"], 200)
        Transaction.objects.create(
            user=self.me, wallet=self.wallet, amount=600, date=self.today,
            category=ExpenseCategory.objects.get(name="Unexpected"),
        )
        self.assertEqual(self.summary()["forecast"], 100)

    def test_a_stranger_cannot_plan_my_source(self):
        self.client.force_authenticate(
            User.objects.create_user(username="s2", email="s2@example.com", password="x")
        )
        self.assertEqual(self.expect(self.salary, 1).status_code, 404)

    def test_a_one_off_fixed_cost_shows_only_in_its_month(self):
        one_off = ExpenseCategory.objects.create(user=self.me, name="Insurance", category_type="stable")
        self.client.put(
            "/api/finance/plan/limit/",
            {"category": str(one_off.pk), "amount": 120, "year": self.today.year + 1, "month": 1},
            format="json",
        )

        def names(day):
            body = self.client.get(
                "/api/finance/stats/",
                {"wallet_id": str(self.wallet.pk), "month": day.month, "year": day.year},
            ).json()
            return {row["category_name"] for row in body["categories"]}

        self.assertIn("Insurance", names(date(self.today.year + 1, 1, 1)))
        self.assertNotIn("Insurance", names(self.today))
        january = self.summary(date(self.today.year + 1, 1, 1))
        self.assertEqual(january["fixed"], 1020)
