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

from banking import booking, client, services, views
from banking.merchants import best_rule, normalize, suggest_pattern
from banking.models import BankAccount, BankConnection, BankTransaction, MerchantRule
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
        self.assertEqual(response.json(), {"new": 3, "auto_booked": 0})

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


class MerchantMatchingTests(TestCase):
    def test_normalising_meets_the_ways_a_bank_spells_one_shop(self):
        self.assertEqual(normalize("K-market Kartanonkoski 12"), "k market kartanonkoski")
        self.assertEqual(normalize("K MARKET  KARTANONKOSKI"), "k market kartanonkoski")
        self.assertEqual(normalize("Revolut**8131*"), "revolut")
        self.assertEqual(normalize(None), "")

    def test_a_chain_spelled_four_ways_gets_one_suggested_pattern(self):
        names = ["LIDLVANTAATAMMISTO", "LIDLMAVERICK", "Lidl Vantaa-Tammisto", "LIDLHELSINKISORNAINEN"]
        for name in names:
            self.assertEqual(suggest_pattern(name, names), "lidl", name)

    def test_a_shop_nobody_else_resembles_gets_its_whole_name(self):
        self.assertEqual(suggest_pattern("Telia Finland Oyj", ["Lidl Espoo", "Alepa Backas"]), "telia finland oyj")

    def test_the_longest_matching_rule_wins(self):
        class Rule:
            def __init__(self, pattern):
                self.pattern = pattern

        general, specific = Rule("lidl"), Rule("lidl vantaa")
        self.assertIs(best_rule([general, specific], "Lidl Vantaa-Tammisto"), specific)
        self.assertIs(best_rule([general, specific], "LIDLMAVERICK"), general)
        self.assertIsNone(best_rule([general, specific], "Alepa Backas"))
        self.assertIsNone(best_rule([general], ""))


class MerchantRuleApiTests(TestCase):
    def setUp(self):
        self.me = User.objects.create_user(username="me", email="me@example.com", password="x")
        self.stranger = User.objects.create_user(username="other", email="o@example.com", password="x")
        self.wallet = Wallet.objects.create(user=self.me, name="Main")
        self.food = ExpenseCategory.objects.create(user=self.me, name="Food")
        self.fuel = ExpenseCategory.objects.create(user=self.me, name="Fuel")
        self.salary = IncomeCategory.objects.create(user=self.me, name="Salary")
        connection = BankConnection.objects.create(
            user=self.me, aspsp_name="Aktia", aspsp_country="FI", session_id="s",
            valid_until="2099-01-01T00:00:00Z",
        )
        self.account = BankAccount.objects.create(connection=connection, uid="a", currency="EUR", wallet=self.wallet)
        self.rows = {}
        for index, name in enumerate(
            ["LIDLVANTAATAMMISTO", "LIDLMAVERICK", "Lidl Vantaa-Tammisto", "Telia Finland Oyj", "Alepa Backas"]
        ):
            self.rows[name] = BankTransaction.objects.create(
                account=self.account, external_id=f"e{index}", booked_on="2026-11-20",
                amount="10.00", currency="EUR", direction="out", counterparty=name,
            )
        self.client = APIClient()
        self.client.force_authenticate(self.me)
        self.stranger_client = APIClient()
        self.stranger_client.force_authenticate(self.stranger)

    def accept(self, name, category=None, **extra):
        return self.client.post(
            f"/api/banking/inbox/{self.rows[name].pk}/accept/",
            {"category": str((category or self.food).pk), **extra},
        )

    def inbox(self, client=None):
        return {r["counterparty"]: r for r in (client or self.client).get("/api/banking/inbox/").json()["results"]}

    def test_the_inbox_suggests_a_pattern_for_a_chain_with_variants(self):
        row = self.inbox()["LIDLVANTAATAMMISTO"]
        self.assertEqual(row["suggested_pattern"], "lidl")
        self.assertIsNone(row["suggested_category"])

    def test_remembering_a_shop_books_every_other_variant_at_once_for_review(self):
        self.assertEqual(self.accept("LIDLVANTAATAMMISTO", remember_pattern="lidl").status_code, 200)
        self.assertEqual(Transaction.objects.filter(category=self.food).count(), 3)
        waiting = self.inbox()
        self.assertNotIn("LIDLMAVERICK", waiting, "booked, so no longer waiting in the inbox")
        self.assertIn("Alepa Backas", waiting)
        for name in ("LIDLMAVERICK", "Lidl Vantaa-Tammisto"):
            row = BankTransaction.objects.get(counterparty=name)
            self.assertEqual((row.status, row.needs_review), ("accepted", True), name)
        # The one the user picked by hand is not flagged: they already looked.
        by_hand = BankTransaction.objects.get(counterparty="LIDLVANTAATAMMISTO")
        self.assertFalse(by_hand.needs_review)

    def test_a_pattern_that_is_not_the_start_of_this_shop_is_refused_and_nothing_is_booked(self):
        response = self.accept("LIDLVANTAATAMMISTO", remember_pattern="alepa")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Transaction.objects.count(), 0)
        self.assertEqual(MerchantRule.objects.count(), 0)

    def test_a_pattern_too_short_to_be_safe_is_refused(self):
        self.assertEqual(self.accept("LIDLVANTAATAMMISTO", remember_pattern="li").status_code, 400)

    def test_accepting_a_row_into_another_category_corrects_the_rule(self):
        MerchantRule.objects.create(user=self.me, direction="out", pattern="lidl", expense_category=self.food)
        # A row the user took back waits for a hand-picked category.
        BankTransaction.objects.filter(counterparty="LIDLMAVERICK").update(manual_only=True)
        self.accept("LIDLMAVERICK", category=self.fuel, remember_pattern="lidl")
        self.assertEqual(MerchantRule.objects.get().category, self.fuel)

    def test_accept_suggested_books_leftover_rows_a_rule_covers_without_flagging_them(self):
        # Rows that were waiting when the rule appeared (a wallet was missing,
        # say) are picked up by the button; pressing it is the confirmation.
        MerchantRule.objects.create(user=self.me, direction="out", pattern="lidl", expense_category=self.food)
        response = self.client.post("/api/banking/inbox/accept-suggested/")
        self.assertEqual(response.json(), {"accepted": 3, "skipped": 0})
        self.assertEqual(Transaction.objects.filter(category=self.food).count(), 3)
        self.assertEqual(BankTransaction.objects.filter(needs_review=True).count(), 0)
        self.assertEqual(sorted(self.inbox()), ["Alepa Backas", "Telia Finland Oyj"], "uncovered rows stay pending")

    def test_accept_suggested_skips_rows_it_cannot_book_instead_of_failing(self):
        MerchantRule.objects.create(user=self.me, direction="out", pattern="lidl", expense_category=self.food)
        BankAccount.objects.update(wallet=None)
        response = self.client.post("/api/banking/inbox/accept-suggested/")
        self.assertEqual(response.json(), {"accepted": 0, "skipped": 3})

    def test_the_preview_counts_what_a_pattern_would_catch(self):
        def matches(pattern):
            response = self.client.get("/api/banking/rules/preview/", {"pattern": pattern})
            return response.json()["matches"]

        self.assertEqual(matches("lidl"), 3)
        self.assertEqual(matches("lidl vantaa"), 1)
        self.assertEqual(matches("zz"), 0)

    def test_rules_are_private_to_their_owner(self):
        self.accept("LIDLVANTAATAMMISTO", remember_pattern="lidl")
        self.assertEqual(self.stranger_client.get("/api/banking/rules/").json(), [])
        # And they never apply to someone else's inbox.
        self.assertEqual(self.stranger_client.post("/api/banking/inbox/accept-suggested/").json(), {"accepted": 0, "skipped": 0})

    def test_only_the_owner_can_delete_a_rule(self):
        self.accept("LIDLVANTAATAMMISTO", remember_pattern="lidl")
        rule = MerchantRule.objects.get()
        self.assertEqual(self.stranger_client.delete(f"/api/banking/rules/{rule.pk}/").status_code, 404)
        self.assertEqual(self.client.delete(f"/api/banking/rules/{rule.pk}/").status_code, 204)
        self.assertEqual(MerchantRule.objects.count(), 0)

    # --- rules for money coming in ---------------------------------------------

    def incoming(self, name, external_id, amount="1620.00"):
        return BankTransaction.objects.create(
            account=self.account, external_id=external_id, booked_on="2026-12-01",
            amount=amount, currency="EUR", direction="in", counterparty=name,
        )

    def test_an_income_source_can_be_remembered_and_the_other_spelling_is_booked_for_review(self):
        first = self.incoming("IFK Handboll, Helsingfors rf", "i1")
        second = self.incoming("IFK Handboll Helsingfors", "i2", "1500.00")
        response = self.client.post(
            f"/api/banking/inbox/{first.pk}/accept/",
            {"category": str(self.salary.pk), "remember_pattern": "ifk handboll"},
        )
        self.assertEqual(response.status_code, 200)
        rule = MerchantRule.objects.get()
        self.assertEqual((rule.direction, rule.income_category, rule.expense_category), ("in", self.salary, None))

        second.refresh_from_db()
        self.assertEqual((second.status, second.needs_review), ("accepted", True))
        self.assertEqual(Income.objects.filter(category=self.salary).count(), 2)

    def test_a_rule_for_money_out_never_applies_to_money_in_or_the_other_way_round(self):
        refund = self.incoming("Lidl refund", "i3", "12.00")
        self.accept("LIDLVANTAATAMMISTO", remember_pattern="lidl")
        refund.refresh_from_db()
        self.assertEqual(refund.status, "pending", "an expense rule does not touch money coming in")

        self.client.post(
            f"/api/banking/inbox/{refund.pk}/accept/",
            {"category": str(self.salary.pk), "remember_pattern": "lidl"},
        )
        self.assertEqual(MerchantRule.objects.count(), 2, "same pattern, one rule per direction")
        self.assertEqual(Transaction.objects.filter(category=self.food).count(), 3, "outgoing Lidl stayed with the expense rule")

    def test_the_database_refuses_a_rule_whose_category_does_not_match_its_direction(self):
        from django.db import IntegrityError, transaction

        with self.assertRaises(IntegrityError), transaction.atomic():
            MerchantRule.objects.create(user=self.me, direction="in", pattern="x", expense_category=self.food)

    def test_the_preview_counts_waiting_rows_of_the_asked_direction(self):
        self.incoming("Kansaelakelaitos", "i4", "575.38")
        def preview(**query):
            return self.client.get("/api/banking/rules/preview/", query).json()["matches"]

        self.assertEqual(preview(pattern="kansael", direction="in"), 1)
        self.assertEqual(preview(pattern="kansael"), 0, "outgoing by default")

    def test_the_rules_list_shows_both_directions(self):
        self.accept("LIDLVANTAATAMMISTO", remember_pattern="lidl")
        income = self.incoming("IFK Handboll", "i5")
        self.client.post(
            f"/api/banking/inbox/{income.pk}/accept/",
            {"category": str(self.salary.pk), "remember_pattern": "ifk"},
        )
        listed = {r["pattern"]: r for r in self.client.get("/api/banking/rules/").json()}
        self.assertEqual((listed["lidl"]["direction"], listed["lidl"]["category_name"]), ("out", "Food"))
        self.assertEqual((listed["ifk"]["direction"], listed["ifk"]["category_name"]), ("in", "Salary"))


class UndoAcceptTests(TestCase):
    """Deleting what came from the bank puts it back in the inbox. Without that,
    a wrongly accepted payment that was deleted just vanished as "accepted"."""

    def setUp(self):
        self.me = User.objects.create_user(username="undo", email="undo@example.com", password="x")
        self.wallet = Wallet.objects.create(user=self.me, name="Main")
        self.food = ExpenseCategory.objects.create(user=self.me, name="Food")
        self.salary = IncomeCategory.objects.create(user=self.me, name="Salary")
        connection = BankConnection.objects.create(
            user=self.me, aspsp_name="Aktia", aspsp_country="FI", session_id="s",
            valid_until="2099-01-01T00:00:00Z",
        )
        self.account = BankAccount.objects.create(connection=connection, uid="a", currency="EUR", wallet=self.wallet)
        self.out = BankTransaction.objects.create(
            account=self.account, external_id="o", booked_on="2026-12-01", amount="9.00",
            currency="EUR", direction="out", counterparty="Shop",
        )
        self.inc = BankTransaction.objects.create(
            account=self.account, external_id="i", booked_on="2026-12-01", amount="100.00",
            currency="EUR", direction="in", counterparty="Employer",
        )
        self.client = APIClient()
        self.client.force_authenticate(self.me)

    def accept(self, row, category):
        return self.client.post(f"/api/banking/inbox/{row.pk}/accept/", {"category": str(category.pk)})

    def pending_ids(self):
        return {r["id"] for r in self.client.get("/api/banking/inbox/").json()["results"]}

    def test_deleting_an_accepted_payment_returns_it_to_the_inbox_and_it_can_be_booked_again(self):
        self.accept(self.out, self.food)
        Transaction.objects.get().delete()
        self.out.refresh_from_db()
        self.assertEqual((self.out.status, self.out.transaction_id), ("pending", None))
        self.assertIn(str(self.out.pk), self.pending_ids())

        self.assertEqual(self.accept(self.out, self.food).status_code, 200)
        self.assertEqual(Transaction.objects.count(), 1, "booked again once, not twice")

    def test_deleting_an_accepted_income_returns_it_to_the_inbox(self):
        self.accept(self.inc, self.salary)
        Income.objects.get().delete()
        self.inc.refresh_from_db()
        self.assertEqual((self.inc.status, self.inc.income_id), ("pending", None))

    def test_deleting_a_whole_category_reopens_the_payments_that_were_booked_into_it(self):
        self.accept(self.out, self.food)
        self.food.delete()
        self.out.refresh_from_db()
        self.assertEqual(self.out.status, "pending")
        self.assertEqual(Transaction.objects.count(), 0)

    def test_deleting_something_that_never_came_from_the_bank_is_untouched(self):
        manual = Transaction.objects.create(
            user=self.me, category=self.food, amount="3", date=date(2026, 12, 1), wallet=self.wallet
        )
        manual.delete()
        self.out.refresh_from_db()
        self.assertEqual(self.out.status, "pending")

    def test_a_skipped_row_stays_skipped_when_something_else_is_deleted(self):
        BankTransaction.objects.filter(pk=self.out.pk).update(status="ignored")
        self.accept(self.inc, self.salary)
        Income.objects.get().delete()
        self.out.refresh_from_db()
        self.assertEqual(self.out.status, "ignored")


class AutoBookReviewTests(TestCase):
    """A remembered name books by itself and the user is shown it afterwards, so
    nothing sits waiting for a click and nothing lands in the books unseen."""

    def setUp(self):
        self.me = User.objects.create_user(username="auto", email="auto@example.com", password="x")
        self.stranger = User.objects.create_user(username="other", email="other@example.com", password="x")
        self.wallet = Wallet.objects.create(user=self.me, name="Main")
        self.food = ExpenseCategory.objects.create(user=self.me, name="Food")
        self.fuel = ExpenseCategory.objects.create(user=self.me, name="Fuel")
        self.salary = IncomeCategory.objects.create(user=self.me, name="Salary")
        self.connection = BankConnection.objects.create(
            user=self.me, aspsp_name="Aktia", aspsp_country="FI", session_id="s",
            valid_until="2099-01-01T00:00:00Z",
        )
        self.account = BankAccount.objects.create(connection=self.connection, uid="a", currency="EUR", wallet=self.wallet)
        MerchantRule.objects.create(user=self.me, direction="out", pattern="lidl", expense_category=self.food)
        self.client = APIClient()
        self.client.force_authenticate(self.me)
        self.stranger_client = APIClient()
        self.stranger_client.force_authenticate(self.stranger)

    def sync(self, entries):
        with mock.patch("banking.client.fetch_transactions", return_value=iter(entries)):
            return services.sync_account(self.account, today=date(2026, 12, 2))

    def lidl(self, reference="r1", amount="8.40"):
        return entry(reference=reference, amount=amount, creditor={"name": "LIDLVANTAATAMMISTO"})

    def review(self, client=None):
        return (client or self.client).get("/api/banking/review/").json()

    # --- booking happens by itself ---------------------------------------------

    def test_a_sync_books_what_a_rule_covers_and_flags_it_for_review(self):
        self.sync([self.lidl(), entry(reference="r2", creditor={"name": "Mystery Shop"})])
        tx = Transaction.objects.get()
        self.assertEqual((tx.category, str(tx.amount)), (self.food, "8.40"))
        flagged = BankTransaction.objects.get(external_id="r1")
        self.assertEqual((flagged.status, flagged.needs_review), ("accepted", True))
        unknown = BankTransaction.objects.get(external_id="r2")
        self.assertEqual((unknown.status, unknown.needs_review), ("pending", False), "no rule: waits in the inbox")

    def test_a_row_the_wallet_cannot_take_is_left_waiting_not_booked(self):
        BankAccount.objects.update(wallet=None)
        self.sync([self.lidl()])
        self.assertEqual(Transaction.objects.count(), 0)
        self.assertEqual(BankTransaction.objects.get().status, "pending")

    def test_the_sync_endpoint_reports_how_many_it_booked_by_itself(self):
        with mock.patch("banking.client.fetch_transactions", return_value=iter([self.lidl("a"), self.lidl("b")])):
            response = self.client.post(f"/api/banking/accounts/{self.account.pk}/sync/")
        self.assertEqual(response.json(), {"new": 2, "auto_booked": 2})

    # --- the review list ---------------------------------------------------------

    def test_the_review_list_shows_what_was_booked_and_where(self):
        self.sync([self.lidl()])
        (row,) = self.review()
        self.assertEqual((row["counterparty"], row["category_name"], row["amount"]), ("LIDLVANTAATAMMISTO", "Food", "8.40"))

    def test_the_review_list_and_everything_in_it_is_private(self):
        self.sync([self.lidl()])
        row_id = self.review()[0]["id"]
        self.assertEqual(self.review(self.stranger_client), [])
        for action in ("confirm", "undo"):
            self.assertEqual(self.stranger_client.post(f"/api/banking/review/{row_id}/{action}/").status_code, 404, action)
        self.assertEqual(
            self.stranger_client.post(f"/api/banking/review/{row_id}/category/", {"category": str(self.fuel.pk)}).status_code, 404
        )
        self.assertEqual(Transaction.objects.count(), 1)

    def test_confirming_clears_the_flag_and_keeps_the_booking(self):
        self.sync([self.lidl()])
        row_id = self.review()[0]["id"]
        self.assertEqual(self.client.post(f"/api/banking/review/{row_id}/confirm/").status_code, 204)
        self.assertEqual(self.review(), [])
        self.assertEqual(Transaction.objects.count(), 1)

    def test_confirm_all_clears_everything_at_once(self):
        self.sync([self.lidl("a"), self.lidl("b")])
        self.assertEqual(self.client.post("/api/banking/review/confirm-all/").json(), {"confirmed": 2})
        self.assertEqual(self.review(), [])

    def test_changing_the_category_changes_only_that_booking_and_clears_the_flag(self):
        self.sync([self.lidl("a"), self.lidl("b")])
        first, _ = self.review()
        response = self.client.post(f"/api/banking/review/{first['id']}/category/", {"category": str(self.fuel.pk)})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(sorted(t.category.name for t in Transaction.objects.all()), ["Food", "Fuel"])
        self.assertEqual(len(self.review()), 1, "the other one is still waiting for a look")
        self.assertEqual(MerchantRule.objects.get().expense_category, self.food, "the rule is left alone")

    def test_a_category_of_the_wrong_kind_or_another_user_is_refused(self):
        self.sync([self.lidl()])
        row_id = self.review()[0]["id"]
        theirs = ExpenseCategory.objects.create(user=self.stranger, name="Theirs")
        for bad in (self.salary, theirs):
            response = self.client.post(f"/api/banking/review/{row_id}/category/", {"category": str(bad.pk)})
            self.assertEqual(response.status_code, 400)
        self.assertEqual(Transaction.objects.get().category, self.food)

    # --- taking a booking back -----------------------------------------------------

    def test_undo_returns_the_row_to_the_inbox_and_no_rule_books_it_again(self):
        self.sync([self.lidl()])
        row_id = self.review()[0]["id"]
        self.assertEqual(self.client.post(f"/api/banking/review/{row_id}/undo/").status_code, 204)
        self.assertEqual(Transaction.objects.count(), 0)
        self.assertEqual(self.review(), [])

        row = BankTransaction.objects.get()
        self.assertEqual((row.status, row.needs_review, row.manual_only), ("pending", False, True))
        # The next sync, with the rule still in place, must leave it alone.
        self.sync([self.lidl()])
        self.assertEqual(Transaction.objects.count(), 0)
        self.assertEqual(BankTransaction.objects.get().status, "pending")

    def test_the_add_button_still_books_a_row_the_user_took_back(self):
        self.sync([self.lidl()])
        self.client.post(f"/api/banking/review/{self.review()[0]['id']}/undo/")
        booked = self.client.post("/api/banking/inbox/accept-suggested/").json()
        self.assertEqual(booked, {"accepted": 1, "skipped": 0})
        self.assertEqual(BankTransaction.objects.filter(needs_review=True).count(), 0, "their own click, no review needed")

    def test_deleting_a_booking_from_the_transactions_screen_counts_as_taking_it_back(self):
        self.sync([self.lidl()])
        Transaction.objects.get().delete()
        self.sync([self.lidl()])
        self.assertEqual(Transaction.objects.count(), 0, "deleting it was a decision, not a glitch to repair")

    # --- the badge -------------------------------------------------------------------

    def test_the_summary_counts_what_waits_and_what_needs_a_look(self):
        self.sync([self.lidl(), entry(reference="r2", creditor={"name": "Mystery Shop"})])
        self.assertEqual(self.client.get("/api/banking/summary/").json(), {"pending": 1, "to_check": 1})
        self.assertEqual(self.stranger_client.get("/api/banking/summary/").json(), {"pending": 0, "to_check": 0})


class EmptyConnectionTests(TestCase):
    """A bank can approve the connection and still share no accounts."""

    def setUp(self):
        self.me = User.objects.create_user(username="empty", email="empty@example.com", password="x")
        self.stranger = User.objects.create_user(username="intruder2", email="intruder2@example.com", password="x")
        self.empty = BankConnection.objects.create(
            user=self.me, aspsp_name="S-Pankki", aspsp_country="FI", session_id="e",
            valid_until="2099-01-01T00:00:00Z",
        )
        self.full = BankConnection.objects.create(
            user=self.me, aspsp_name="Aktia", aspsp_country="FI", session_id="f",
            valid_until="2099-01-01T00:00:00Z",
        )
        BankAccount.objects.create(connection=self.full, uid="a")
        self.client = APIClient()
        self.client.force_authenticate(self.me)

    def test_an_empty_connection_can_be_removed(self):
        self.assertEqual(self.client.delete(f"/api/banking/connections/{self.empty.pk}/").status_code, 204)
        self.assertFalse(BankConnection.objects.filter(pk=self.empty.pk).exists())

    def test_a_connection_with_accounts_is_not_removed(self):
        response = self.client.delete(f"/api/banking/connections/{self.full.pk}/")
        self.assertEqual(response.status_code, 409)
        self.assertTrue(BankConnection.objects.filter(pk=self.full.pk).exists())

    def test_someone_elses_connection_does_not_exist_for_me(self):
        other = APIClient()
        other.force_authenticate(self.stranger)
        self.assertEqual(other.delete(f"/api/banking/connections/{self.empty.pk}/").status_code, 404)
        self.assertTrue(BankConnection.objects.filter(pk=self.empty.pk).exists())

    def test_the_callback_reports_a_session_with_no_accounts_as_it_is(self):
        state = signing.dumps({"user": str(self.me.pk), "bank": "S-Pankki", "country": "FI"}, salt=views.STATE_SALT)
        session = {"session_id": "none", "access": {"valid_until": "2027-03-01T00:00:00Z"}, "accounts": []}
        with mock.patch("banking.client.create_session", return_value=session):
            response = self.client.post("/api/banking/callback/", {"code": "c", "state": state})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["accounts"], [])


class ManualRuleTests(MerchantRuleApiTests):
    """Rules written or edited by hand on the bank page. Reuses the fixtures of
    MerchantRuleApiTests (so its own tests run again here, which is harmless)."""

    def make(self, **body):
        data = {"pattern": "Rimi", "direction": "out", "category": str(self.food.pk)}
        data.update(body)
        return self.client.post("/api/banking/rules/", data)

    def test_a_rule_can_be_written_by_hand_and_is_normalised(self):
        response = self.make(pattern="  RIMI Hyper-market 12 ")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["pattern"], "rimi hyper market")
        self.assertEqual(response.json()["category_name"], "Food")

    def test_a_pattern_needs_at_least_three_letters(self):
        self.assertEqual(self.make(pattern="ab 1").status_code, 400)

    def test_an_income_rule_needs_an_income_category(self):
        self.assertEqual(self.make(direction="in").status_code, 400)
        self.assertEqual(self.make(direction="in", category=str(self.salary.pk)).status_code, 201)

    def test_someone_elses_category_is_refused(self):
        theirs = ExpenseCategory.objects.create(user=self.stranger, name="Theirs")
        self.assertEqual(self.make(category=str(theirs.pk)).status_code, 400)
        self.assertFalse(MerchantRule.objects.exists())

    def test_the_same_pattern_twice_is_refused(self):
        self.assertEqual(self.make().status_code, 201)
        self.assertEqual(self.make(pattern="rimi").status_code, 400)

    def test_a_new_rule_books_the_waiting_rows_it_covers_for_review(self):
        self.assertEqual(self.make(pattern="alepa", category=str(self.food.pk)).status_code, 201)
        row = self.rows["Alepa Backas"]
        row.refresh_from_db()
        self.assertEqual((row.status, row.needs_review), ("accepted", True))

    def test_a_rule_can_be_edited_but_not_turned_around(self):
        rule = self.make().json()
        url = f"/api/banking/rules/{rule['id']}/"
        changed = self.client.patch(url, {"pattern": "Rimi Hyper", "category": str(self.fuel.pk)})
        self.assertEqual(changed.status_code, 200)
        self.assertEqual((changed.json()["pattern"], changed.json()["category_name"]), ("rimi hyper", "Fuel"))
        self.assertEqual(self.client.patch(url, {"direction": "in"}).status_code, 400)

    def test_editing_into_an_existing_pattern_is_refused_but_keeping_your_own_is_fine(self):
        first = self.make(pattern="rimi").json()
        self.make(pattern="neste")
        url = f"/api/banking/rules/{first['id']}/"
        self.assertEqual(self.client.patch(url, {"pattern": "neste"}).status_code, 400)
        self.assertEqual(self.client.patch(url, {"pattern": "rimi"}).status_code, 200)

    def test_someone_elses_rule_cannot_be_edited(self):
        rule = self.make().json()
        other = self.stranger_client.patch(f"/api/banking/rules/{rule['id']}/", {"pattern": "hacked"})
        self.assertEqual(other.status_code, 404)


class BulkClearTests(UndoAcceptTests):
    """Remove all / skip all. Reuses the fixtures of UndoAcceptTests."""

    def book_for_review(self):
        MerchantRule.objects.create(user=self.me, direction="out", pattern="shop", expense_category=self.food)
        MerchantRule.objects.create(user=self.me, direction="in", pattern="employer", income_category=self.salary)
        booking.auto_book_pending(self.me, needs_review=True)

    def test_remove_all_deletes_the_bookings_and_skips_the_rows_for_good(self):
        self.book_for_review()
        self.assertEqual((Transaction.objects.count(), Income.objects.count()), (1, 1))

        response = self.client.post("/api/banking/review/remove-all/")
        self.assertEqual(response.json(), {"removed": 2})
        self.assertEqual((Transaction.objects.count(), Income.objects.count()), (0, 0))
        for row in (self.out, self.inc):
            row.refresh_from_db()
            self.assertEqual((row.status, row.needs_review), ("ignored", False))

        # A later sync or rule must not book them again.
        booking.auto_book_pending(self.me, needs_review=True, include_manual=True)
        self.assertEqual(Transaction.objects.count(), 0)

    def test_remove_all_leaves_confirmed_bookings_alone(self):
        self.book_for_review()
        self.client.post("/api/banking/review/confirm-all/")
        self.assertEqual(self.client.post("/api/banking/review/remove-all/").json(), {"removed": 0})
        self.assertEqual(Transaction.objects.count(), 1)

    def test_skip_all_ignores_only_what_is_waiting(self):
        self.accept(self.out, self.food)
        response = self.client.post("/api/banking/inbox/ignore-all/")
        self.assertEqual(response.json(), {"skipped": 1})
        self.out.refresh_from_db()
        self.inc.refresh_from_db()
        self.assertEqual((self.out.status, self.inc.status), ("accepted", "ignored"))

    def test_nobody_else_is_affected(self):
        stranger = User.objects.create_user(username="x", email="x@example.com", password="x")
        other = APIClient()
        other.force_authenticate(stranger)
        self.book_for_review()
        self.assertEqual(other.post("/api/banking/review/remove-all/").json(), {"removed": 0})
        self.assertEqual(other.post("/api/banking/inbox/ignore-all/").json(), {"skipped": 0})
        self.assertEqual(Transaction.objects.count(), 1)

    def test_rows_say_which_bank_they_came_from(self):
        inbox = self.client.get("/api/banking/inbox/").json()["results"]
        self.assertEqual({r["bank"] for r in inbox}, {"Aktia"})
        self.book_for_review()
        review = self.client.get("/api/banking/review/").json()
        self.assertEqual({r["bank"] for r in review}, {"Aktia"})
