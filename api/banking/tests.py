import tempfile
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from banking import client, services, views
from banking.models import BankAccount, BankConnection, BankTransaction
from finance.models import ExpenseCategory, Income, IncomeCategory, Transaction, Wallet

User = get_user_model()


def entry(reference="ref-1", amount="12.50", indicator="DBIT", status="BOOK", **extra):
    raw = {
        "entry_reference": reference,
        "transaction_amount": {"amount": amount, "currency": "EUR"},
        "credit_debit_indicator": indicator,
        "status": status,
        "booking_date": "2026-11-20",
        "creditor": {"name": "K-Market"},
        "remittance_information": ["Card purchase"],
    }
    raw.update(extra)
    if reference is None:
        del raw["entry_reference"]
    return raw


class SyncTests(TestCase):
    def setUp(self):
        user = User.objects.create_user(username="saver", email="s@example.com", password="x")
        connection = BankConnection.objects.create(
            user=user,
            aspsp_name="Aktia",
            aspsp_country="FI",
            session_id="session-1",
            valid_until="2027-05-01T00:00:00Z",
        )
        self.account = BankAccount.objects.create(connection=connection, uid="acc-1")

    def sync(self, entries):
        with mock.patch("banking.client.fetch_transactions", return_value=iter(entries)):
            return services.sync_account(self.account, today=date(2026, 11, 30))

    def test_a_booked_debit_is_imported_as_a_pending_row(self):
        self.assertEqual(self.sync([entry()]), 1)
        row = BankTransaction.objects.get()
        self.assertEqual(
            (row.amount, row.direction, row.counterparty, row.status),
            (12.5, "out", "K-Market", "pending"),
        )

    def test_the_same_entry_fetched_twice_is_stored_once(self):
        self.sync([entry()])
        self.assertEqual(self.sync([entry()]), 0)
        self.assertEqual(BankTransaction.objects.count(), 1)

    def test_pending_entries_are_ignored_until_the_bank_books_them(self):
        self.assertEqual(self.sync([entry(status="PDNG")]), 0)

    def test_money_coming_in_is_kept_but_marked_as_incoming(self):
        self.sync([entry(indicator="CRDT", amount="-300.00", debtor={"name": "Employer"})])
        row = BankTransaction.objects.get()
        self.assertEqual((row.direction, row.amount, row.counterparty), ("in", 300, "Employer"))

    def test_without_a_bank_reference_identical_purchases_are_both_kept_and_never_doubled(self):
        twins = [entry(reference=None), entry(reference=None)]
        self.assertEqual(self.sync(twins), 2)
        self.assertEqual(self.sync(twins), 0)
        self.assertEqual(BankTransaction.objects.count(), 2)

    def test_the_merchant_category_code_is_kept_for_later_categorising(self):
        self.sync([entry(merchant_category_code="5411")])
        self.assertEqual(BankTransaction.objects.get().mcc, "5411")

    def test_a_failed_fetch_does_not_mark_the_account_as_synced(self):
        with mock.patch("banking.client.fetch_transactions", side_effect=client.BankingError(500, "x")):
            with self.assertRaises(client.BankingError):
                services.sync_account(self.account, today=date(2026, 11, 30))
        self.account.refresh_from_db()
        self.assertIsNone(self.account.last_synced_at)


class ClientTests(TestCase):
    def test_the_token_is_signed_the_way_enable_banking_requires(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "key.pem"
            path.write_bytes(pem)
            with override_settings(ENABLE_BANKING_APP_ID="app-123", ENABLE_BANKING_KEY_PATH=str(path)):
                token = client.make_token()

        header = jwt.get_unverified_header(token)
        self.assertEqual((header["alg"], header["typ"], header["kid"]), ("RS256", "JWT", "app-123"))
        claims = jwt.decode(
            token, key.public_key(), algorithms=["RS256"], audience="api.enablebanking.com"
        )
        self.assertEqual(claims["iss"], "enablebanking.com")
        self.assertLessEqual(claims["exp"] - claims["iat"], 86400)

    @override_settings(ENABLE_BANKING_APP_ID=None, ENABLE_BANKING_KEY_PATH=None)
    def test_missing_credentials_fail_loudly(self):
        from django.core.exceptions import ImproperlyConfigured

        with self.assertRaises(ImproperlyConfigured):
            client.make_token()

    def test_transactions_are_read_across_every_page(self):
        def reply(body):
            response = mock.Mock(status_code=200, text="")
            response.json.return_value = body
            return response

        pages = [
            reply({"transactions": [{"id": 1}], "continuation_key": "next"}),
            reply({"transactions": [{"id": 2}], "continuation_key": None}),
        ]
        with mock.patch("banking.client.make_token", return_value="t"), mock.patch(
            "banking.client.requests.request", side_effect=pages
        ) as request:
            got = list(client.fetch_transactions("acc-1", date(2026, 11, 1), date(2026, 11, 30)))

        self.assertEqual(got, [{"id": 1}, {"id": 2}])
        self.assertEqual(request.call_args_list[1].kwargs["params"]["continuation_key"], "next")

    def test_an_error_from_the_bank_api_is_raised_not_swallowed(self):
        bad = mock.Mock(status_code=401, text="bad token")
        with mock.patch("banking.client.make_token", return_value="t"), mock.patch(
            "banking.client.requests.request", return_value=bad
        ):
            with self.assertRaises(client.BankingError):
                client.list_banks("FI")


class BankingApiTests(TestCase):
    def setUp(self):
        self.me = User.objects.create_user(username="me", email="me@example.com", password="x")
        self.stranger = User.objects.create_user(username="other", email="o@example.com", password="x")

        self.wallet = Wallet.objects.create(user=self.me, name="Main")
        self.food = ExpenseCategory.objects.create(user=self.me, name="Food")
        self.salary = IncomeCategory.objects.create(user=self.me, name="Salary")

        connection = BankConnection.objects.create(
            user=self.me,
            aspsp_name="Mock ASPSP",
            aspsp_country="FI",
            session_id="s-1",
            valid_until="2099-01-01T00:00:00Z",
        )
        self.account = BankAccount.objects.create(connection=connection, uid="a-1", wallet=self.wallet)
        self.out = BankTransaction.objects.create(
            account=self.account, external_id="e1", booked_on="2026-11-20", amount="12.50",
            currency="EUR", direction="out", counterparty="K-Market Kamppi Helsinki Finland",
        )
        self.incoming = BankTransaction.objects.create(
            account=self.account, external_id="e2", booked_on="2026-11-25", amount="2000",
            currency="EUR", direction="in", counterparty="Employer",
        )

        self.client = APIClient()
        self.client.force_authenticate(self.me)
        self.stranger_client = APIClient()
        self.stranger_client.force_authenticate(self.stranger)

    # --- connecting a bank -------------------------------------------------

    def test_connect_returns_the_bank_url_and_signs_a_state_for_this_user(self):
        with mock.patch("banking.client.start_auth", return_value={"url": "https://bank/login"}) as start:
            response = self.client.post("/api/banking/connect/", {"bank_name": "Mock ASPSP", "country": "fi"})
        self.assertEqual(response.json(), {"url": "https://bank/login"})
        state = start.call_args.args[3]
        self.assertEqual(signing.loads(state, salt=views.STATE_SALT)["user"], str(self.me.pk))

    def session_reply(self):
        return {
            "session_id": "s-new",
            "access": {"valid_until": "2027-02-01T00:00:00Z"},
            "accounts": [{"uid": "acc-9", "name": "Everyday", "currency": "EUR"}],
        }

    def state_for(self, user):
        return signing.dumps({"user": str(user.pk), "bank": "Mock ASPSP", "country": "FI"}, salt=views.STATE_SALT)

    def test_the_callback_stores_the_connection_and_its_accounts(self):
        with mock.patch("banking.client.create_session", return_value=self.session_reply()):
            response = self.client.post("/api/banking/callback/", {"code": "c", "state": self.state_for(self.me)})
        self.assertEqual(response.status_code, 201)
        connection = BankConnection.objects.get(session_id="s-new")
        self.assertEqual((connection.user, connection.aspsp_name), (self.me, "Mock ASPSP"))
        self.assertEqual(connection.accounts.get().uid, "acc-9")

    def test_a_state_made_for_someone_else_is_rejected(self):
        with mock.patch("banking.client.create_session") as create:
            response = self.client.post("/api/banking/callback/", {"code": "c", "state": self.state_for(self.stranger)})
        self.assertEqual(response.status_code, 400)
        create.assert_not_called()

    def test_a_tampered_or_expired_state_is_rejected(self):
        with mock.patch("banking.client.create_session") as create:
            tampered = self.client.post("/api/banking/callback/", {"code": "c", "state": "junk"})
            with mock.patch("banking.views.STATE_MAX_AGE", -1):
                expired = self.client.post("/api/banking/callback/", {"code": "c", "state": self.state_for(self.me)})
        self.assertEqual((tampered.status_code, expired.status_code), (400, 400))
        create.assert_not_called()

    def test_a_bank_api_failure_is_not_leaked_to_the_browser(self):
        failure = client.BankingError(500, "internal upstream detail")
        with mock.patch("banking.client.create_session", side_effect=failure):
            response = self.client.post("/api/banking/callback/", {"code": "c", "state": self.state_for(self.me)})
        self.assertEqual(response.status_code, 502)
        self.assertNotIn("upstream", response.content.decode())

    # --- accounts and sync ---------------------------------------------------

    def test_an_account_can_only_be_pointed_at_my_own_wallet(self):
        theirs = Wallet.objects.create(user=self.stranger, name="Theirs")
        bad = self.client.patch(f"/api/banking/accounts/{self.account.pk}/", {"wallet": str(theirs.pk)})
        self.assertEqual(bad.status_code, 400)

    def test_a_wallet_in_another_currency_is_refused(self):
        BankAccount.objects.update(currency="EUR")
        dollars = Wallet.objects.create(user=self.me, name="Dollars", currency="USD")
        refused = self.client.patch(f"/api/banking/accounts/{self.account.pk}/", {"wallet": str(dollars.pk)})
        self.assertEqual(refused.status_code, 400)
        accepted = self.client.patch(f"/api/banking/accounts/{self.account.pk}/", {"wallet": str(self.wallet.pk)})
        self.assertEqual(accepted.status_code, 200)

    def test_accepting_a_row_into_a_wallet_of_another_currency_is_refused(self):
        # The account's own currency may be unknown at connect time, so the
        # check is repeated against each transaction.
        Wallet.objects.filter(pk=self.wallet.pk).update(currency="USD")
        response = self.client.post(f"/api/banking/inbox/{self.out.pk}/accept/", {"category": str(self.food.pk)})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Transaction.objects.count(), 0)

    def test_someone_elses_account_does_not_exist_for_me(self):
        self.assertEqual(self.stranger_client.patch(f"/api/banking/accounts/{self.account.pk}/", {"wallet": None}, format="json").status_code, 404)
        self.assertEqual(self.stranger_client.post(f"/api/banking/accounts/{self.account.pk}/sync/").status_code, 404)

    def test_sync_reports_how_many_rows_are_new(self):
        with mock.patch("banking.services.sync_account", return_value=3):
            response = self.client.post(f"/api/banking/accounts/{self.account.pk}/sync/")
        self.assertEqual(response.json(), {"new": 3})

    def test_an_expired_connection_cannot_sync(self):
        BankConnection.objects.update(valid_until="2020-01-01T00:00:00Z")
        with mock.patch("banking.services.sync_account") as sync:
            response = self.client.post(f"/api/banking/accounts/{self.account.pk}/sync/")
        self.assertEqual(response.status_code, 409)
        sync.assert_not_called()

    # --- the inbox -------------------------------------------------------------

    def test_the_inbox_lists_only_my_pending_rows(self):
        BankTransaction.objects.filter(pk=self.incoming.pk).update(status="ignored")
        mine = self.client.get("/api/banking/inbox/").json()["results"]
        self.assertEqual([row["id"] for row in mine], [str(self.out.pk)])
        self.assertEqual(self.stranger_client.get("/api/banking/inbox/").json()["results"], [])

    def test_accepting_an_outgoing_row_creates_a_transaction(self):
        response = self.client.post(f"/api/banking/inbox/{self.out.pk}/accept/", {"category": str(self.food.pk)})
        self.assertEqual(response.status_code, 200)
        tx = Transaction.objects.get()
        self.assertEqual((tx.user, tx.category, tx.wallet, str(tx.amount), str(tx.date)), (self.me, self.food, self.wallet, "12.50", "2026-11-20"))
        self.assertLessEqual(len(tx.note), 30)
        self.out.refresh_from_db()
        self.assertEqual((self.out.status, self.out.transaction), ("accepted", tx))

    def test_accepting_incoming_money_creates_an_income(self):
        self.client.post(f"/api/banking/inbox/{self.incoming.pk}/accept/", {"category": str(self.salary.pk)})
        self.assertEqual(Income.objects.get().category, self.salary)
        self.assertEqual(Transaction.objects.count(), 0)

    def test_a_row_can_only_be_accepted_once(self):
        url = f"/api/banking/inbox/{self.out.pk}/accept/"
        self.client.post(url, {"category": str(self.food.pk)})
        self.assertEqual(self.client.post(url, {"category": str(self.food.pk)}).status_code, 409)
        self.assertEqual(Transaction.objects.count(), 1)

    def test_the_wrong_kind_of_category_is_refused(self):
        # Income category on money going out.
        response = self.client.post(f"/api/banking/inbox/{self.out.pk}/accept/", {"category": str(self.salary.pk)})
        self.assertEqual(response.status_code, 400)

    def test_someone_elses_category_is_refused(self):
        theirs = ExpenseCategory.objects.create(user=self.stranger, name="Theirs")
        response = self.client.post(f"/api/banking/inbox/{self.out.pk}/accept/", {"category": str(theirs.pk)})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Transaction.objects.count(), 0)

    def test_a_stranger_cannot_accept_or_ignore_my_rows(self):
        accept = self.stranger_client.post(f"/api/banking/inbox/{self.out.pk}/accept/", {"category": str(self.food.pk)})
        ignore = self.stranger_client.post(f"/api/banking/inbox/{self.out.pk}/ignore/")
        self.assertEqual((accept.status_code, ignore.status_code), (404, 404))
        self.out.refresh_from_db()
        self.assertEqual(self.out.status, "pending")

    def test_accepting_needs_a_wallet_on_the_account(self):
        BankAccount.objects.update(wallet=None)
        response = self.client.post(f"/api/banking/inbox/{self.out.pk}/accept/", {"category": str(self.food.pk)})
        self.assertEqual(response.status_code, 400)

    def test_ignoring_marks_the_row_and_creates_nothing(self):
        self.client.post(f"/api/banking/inbox/{self.out.pk}/ignore/")
        self.out.refresh_from_db()
        self.assertEqual(self.out.status, "ignored")
        self.assertEqual(Transaction.objects.count(), 0)

    def test_every_banking_endpoint_requires_a_login(self):
        anonymous = APIClient()
        for path in ("banks/", "connections/", "inbox/"):
            self.assertEqual(anonymous.get(f"/api/banking/{path}").status_code, 401, path)


class SyncBanksCommandTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="auto", email="auto@example.com", password="x")
        self.wallet = Wallet.objects.create(user=self.user, name="Main")

    def connection(self, valid_until=None, status="active", session_id="s"):
        return BankConnection.objects.create(
            user=self.user,
            aspsp_name="Aktia",
            aspsp_country="FI",
            session_id=session_id,
            valid_until=valid_until or timezone.now() + timedelta(days=120),
            status=status,
        )

    def account(self, connection, uid, wallet=True):
        return BankAccount.objects.create(
            connection=connection, uid=uid, wallet=self.wallet if wallet else None
        )

    def run_command(self):
        with mock.patch("banking.services.sync_account", return_value=1) as sync, mock.patch(
            "banking.management.commands.sync_banks.sentry_sdk"
        ) as sentry:
            call_command("sync_banks", stdout=mock.MagicMock(), stderr=mock.MagicMock())
        return sync, sentry

    def test_it_syncs_each_account_that_has_a_wallet(self):
        connection = self.connection()
        self.account(connection, "a")
        self.account(connection, "b")
        self.account(connection, "no-wallet", wallet=False)
        sync, _ = self.run_command()
        self.assertEqual(sync.call_count, 2)

    def test_an_expired_connection_is_marked_reported_and_not_synced(self):
        connection = self.connection(valid_until=timezone.now() - timedelta(days=1))
        self.account(connection, "a")
        sync, sentry = self.run_command()
        connection.refresh_from_db()
        self.assertEqual(connection.status, "expired")
        sync.assert_not_called()
        sentry.capture_message.assert_called_once()

    def test_a_connection_close_to_expiry_still_syncs_but_warns(self):
        connection = self.connection(valid_until=timezone.now() + timedelta(days=5))
        self.account(connection, "a")
        sync, sentry = self.run_command()
        self.assertEqual(sync.call_count, 1)
        sentry.capture_message.assert_called_once()

    def test_one_failing_account_does_not_stop_the_others_but_fails_the_run(self):
        connection = self.connection()
        self.account(connection, "bad")
        self.account(connection, "good")
        calls = []

        def flaky(account):
            calls.append(account.uid)
            if account.uid == "bad":
                raise client.BankingError(429, "too many requests")
            return 0

        with mock.patch("banking.services.sync_account", side_effect=flaky), mock.patch(
            "banking.management.commands.sync_banks.sentry_sdk"
        ) as sentry:
            with self.assertRaises(CommandError):
                call_command("sync_banks", stdout=mock.MagicMock(), stderr=mock.MagicMock())
        self.assertCountEqual(calls, ["bad", "good"])
        sentry.capture_exception.assert_called_once()

    def test_the_same_data_arriving_from_the_command_and_the_button_is_stored_once(self):
        # A cron run and a click on "Sync now" can overlap; rows are keyed by
        # the bank's reference, so the second one adds nothing.
        connection = self.connection()
        account = self.account(connection, "a")
        entries = [entry()]
        with mock.patch("banking.client.fetch_transactions", side_effect=lambda *a, **k: iter(entries)):
            first = services.sync_account(account, today=date(2026, 11, 30))
            second = services.sync_account(account, today=date(2026, 11, 30))
        self.assertEqual((first, second), (1, 0))
        self.assertEqual(BankTransaction.objects.count(), 1)
