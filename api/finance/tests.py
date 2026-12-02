import calendar
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from finance.models import ExpenseCategory, Income, IncomeCategory, Transaction, Wallet

User = get_user_model()


class ReportViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="owner", email="owner@example.com", password="pw"
        )
        self.wallet = Wallet.objects.create(user=self.user, name="Main", currency="EUR")
        self.rent = ExpenseCategory.objects.create(
            user=self.user, name="Rent", category_type=ExpenseCategory.STABLE
        )
        self.food = ExpenseCategory.objects.create(
            user=self.user, name="Food", category_type=ExpenseCategory.FLOATING
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def spend(self, category, when, amount):
        return Transaction.objects.create(
            user=self.user,
            wallet=self.wallet,
            category=category,
            amount=Decimal(amount),
            date=when,
        )

    def report(self, **params):
        response = self.client.get("/api/finance/report/", params)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def category(self, payload, name):
        return next(c for c in payload["categories"] if c["name"] == name)

    def test_finished_month_is_compared_whole(self):
        self.spend(self.food, date(2025, 1, 20), "100.00")
        self.spend(self.food, date(2025, 2, 15), "60.00")
        self.spend(self.food, date(2025, 2, 26), "40.00")

        payload = self.report(month=2, year=2025, wallet_id=str(self.wallet.id))

        self.assertEqual(payload["period"]["cutoff_day"], 28)
        self.assertFalse(payload["period"]["partial"])
        # Both February transactions count, including the one on the 26th.
        self.assertEqual(payload["totals"]["spent"], 100.0)
        self.assertEqual(payload["totals"]["previous"], 100.0)

    def test_running_month_stops_at_today(self):
        today = date.today()
        days_in_month = calendar.monthrange(today.year, today.month)[1]
        if today.day == days_in_month:
            self.skipTest("last day of the month leaves nothing to cut off")

        self.spend(self.food, today, "30.00")
        self.spend(self.food, date(today.year, today.month, days_in_month), "500.00")

        payload = self.report(month=today.month, year=today.year)

        self.assertEqual(payload["period"]["cutoff_day"], today.day)
        self.assertTrue(payload["period"]["partial"])
        # The later transaction exists but lies beyond today, so it is excluded.
        self.assertEqual(payload["totals"]["spent"], 30.0)

    def test_previous_month_is_cut_at_the_same_day(self):
        self.spend(self.food, date(2025, 3, 5), "10.00")
        self.spend(self.food, date(2025, 4, 5), "70.00")
        self.spend(self.food, date(2025, 4, 20), "200.00")

        # The cutoff comes from the month being viewed: May has 31 days, so the
        # April period runs 1..31 and both April transactions fall inside it.
        payload = self.report(month=5, year=2025)
        self.assertEqual(payload["totals"]["previous"], 270.0)

    def test_average_uses_only_months_with_activity(self):
        self.spend(self.food, date(2025, 1, 10), "100.00")
        self.spend(self.food, date(2025, 3, 10), "200.00")
        self.spend(self.food, date(2025, 4, 10), "50.00")

        payload = self.report(month=4, year=2025)

        # January and March are averaged; February never happened and does not
        # drag the figure down.
        self.assertEqual(payload["totals"]["average"], 150.0)
        self.assertEqual(payload["totals"]["compared_months"], 2)

    def test_projection_holds_todays_pace(self):
        self.spend(self.food, date(2025, 2, 1), "28.00")
        payload = self.report(month=2, year=2025)

        # A finished month: 28 spent over 28 days is 1.00 a day, 28.00 projected.
        self.assertEqual(payload["totals"]["daily_average"], 1.0)
        self.assertEqual(payload["totals"]["projected"], 28.0)

    def test_category_type_is_reported(self):
        self.spend(self.rent, date(2025, 2, 1), "800.00")
        self.spend(self.food, date(2025, 2, 2), "50.00")

        payload = self.report(month=2, year=2025)

        self.assertEqual(self.category(payload, "Rent")["category_type"], "stable")
        self.assertEqual(self.category(payload, "Food")["category_type"], "floating")
        # Sorted by spend, so rent leads.
        self.assertEqual(payload["categories"][0]["name"], "Rent")

    def test_wallet_filter_excludes_other_wallets(self):
        other = Wallet.objects.create(user=self.user, name="Cash", currency="EUR")
        self.spend(self.food, date(2025, 2, 1), "10.00")
        Transaction.objects.create(
            user=self.user, wallet=other, category=self.food,
            amount=Decimal("999.00"), date=date(2025, 2, 2),
        )

        payload = self.report(month=2, year=2025, wallet_id=str(self.wallet.id))
        self.assertEqual(payload["totals"]["spent"], 10.0)

    def test_another_users_spending_is_invisible(self):
        stranger = User.objects.create_user(
            username="stranger", email="stranger@example.com", password="pw"
        )
        stranger_wallet = Wallet.objects.create(
            user=stranger, name="Theirs", currency="EUR"
        )
        stranger_category = ExpenseCategory.objects.create(
            user=stranger, name="Theirs", category_type=ExpenseCategory.FLOATING
        )
        Transaction.objects.create(
            user=stranger, wallet=stranger_wallet, category=stranger_category,
            amount=Decimal("5000.00"), date=date(2025, 2, 1),
        )

        payload = self.report(month=2, year=2025)
        self.assertEqual(payload["totals"]["spent"], 0)
        self.assertEqual(payload["categories"], [])

    def test_bad_month_is_rejected(self):
        self.assertEqual(
            self.client.get("/api/finance/report/", {"month": 13}).status_code, 400
        )
        self.assertEqual(
            self.client.get("/api/finance/report/", {"month": "abc"}).status_code, 400
        )

    def test_anonymous_access_is_denied(self):
        self.assertEqual(
            APIClient().get("/api/finance/report/").status_code, 401
        )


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
        self.assertEqual(self.client.get("/api/finance/report/").status_code, 200)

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
        payload = {row["category_name"]: row for row in client.get("/api/finance/stats/").json()}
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
