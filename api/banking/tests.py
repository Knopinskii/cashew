import tempfile
from datetime import date
from pathlib import Path
from unittest import mock

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from banking import client, services
from banking.models import BankAccount, BankConnection, BankTransaction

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
