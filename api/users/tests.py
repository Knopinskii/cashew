from django.core.cache import cache
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

User = get_user_model()

LOGIN = "/api/auth/jwt/create/"


class LoginThrottleTests(TestCase):
    """Throttle counters live in the cache, so they must not leak between tests."""

    def setUp(self):
        cache.clear()
        self.password = "not-a-real-password"
        self.user = User.objects.create_user(
            username="guarded", email="guarded@example.com", password=self.password
        )
        self.client = APIClient()

    def attempt(self, password, ip="10.0.0.1"):
        return self.client.post(
            LOGIN,
            {"email": self.user.email, "password": password},
            REMOTE_ADDR=ip,
        )

    def test_the_sixth_attempt_in_a_minute_is_refused(self):
        for _ in range(5):
            self.assertEqual(self.attempt("wrong").status_code, 401)
        self.assertEqual(self.attempt("wrong").status_code, 429)

    def test_a_blocked_client_cannot_log_in_even_with_the_right_password(self):
        for _ in range(5):
            self.attempt("wrong")
        self.assertEqual(self.attempt(self.password).status_code, 429)

    def test_another_client_is_not_blocked_by_someone_elses_failures(self):
        for _ in range(6):
            self.attempt("wrong", ip="10.0.0.1")
        self.assertEqual(self.attempt(self.password, ip="10.0.0.2").status_code, 200)

    def test_the_real_client_is_read_from_the_proxy_header(self):
        # Behind Caddy REMOTE_ADDR is always Caddy; the client is in
        # X-Forwarded-For. Two different clients must not share one bucket.
        def via_proxy(password, client_ip):
            return self.client.post(
                LOGIN,
                {"email": self.user.email, "password": password},
                REMOTE_ADDR="172.18.0.3",
                HTTP_X_FORWARDED_FOR=client_ip,
            )

        for _ in range(6):
            via_proxy("wrong", "203.0.113.5")
        self.assertEqual(via_proxy(self.password, "203.0.113.6").status_code, 200)


class SessionCookieTests(TestCase):
    """The refresh token lives in an HttpOnly cookie, so a script on the page
    cannot read it, and it is rotated so a copy of it goes stale."""

    def setUp(self):
        cache.clear()
        self.password = "not-a-real-password"
        self.user = User.objects.create_user(
            username="cookie", email="cookie@example.com", password=self.password
        )
        self.client = APIClient()

    def login(self):
        return self.client.post(
            LOGIN, {"email": self.user.email, "password": self.password}
        )

    def test_login_puts_the_refresh_token_in_a_locked_down_cookie(self):
        response = self.login()
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertIn("access", body)
        self.assertNotIn("refresh", body, "the refresh token must not be readable from JSON")

        cookie = response.cookies["refresh"]
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["samesite"], "Strict")
        self.assertEqual(cookie["path"], "/api/auth/jwt/")
        self.assertTrue(cookie["secure"])  # DEBUG is off under the test runner

    def test_a_refresh_token_in_the_body_is_not_accepted(self):
        cookie = self.login().cookies["refresh"].value
        stranger = APIClient()  # no cookie of its own
        response = stranger.post("/api/auth/jwt/refresh/", {"refresh": cookie})
        self.assertEqual(response.status_code, 401)

    def test_every_refresh_issues_a_new_cookie_and_burns_the_old_one(self):
        first = self.login().cookies["refresh"].value

        renewed = self.client.post("/api/auth/jwt/refresh/")
        self.assertEqual(renewed.status_code, 200)
        second = renewed.cookies["refresh"].value
        self.assertNotEqual(first, second)

        replay = APIClient()
        replay.cookies["refresh"] = first
        self.assertEqual(replay.post("/api/auth/jwt/refresh/").status_code, 401)

    def test_a_failed_refresh_clears_the_stale_cookie(self):
        self.client.cookies["refresh"] = "not.a.token"
        response = self.client.post("/api/auth/jwt/refresh/")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.cookies["refresh"].value, "")

    def test_refreshing_with_no_cookie_at_all_is_a_plain_401(self):
        self.assertEqual(self.client.post("/api/auth/jwt/refresh/").status_code, 401)

    def test_logout_revokes_the_token_on_the_server_and_clears_the_cookie(self):
        copy = self.login().cookies["refresh"].value

        response = self.client.post("/api/auth/jwt/logout/")
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.cookies["refresh"].value, "")

        # A copy someone took earlier is dead too, not just the browser's.
        thief = APIClient()
        thief.cookies["refresh"] = copy
        self.assertEqual(thief.post("/api/auth/jwt/refresh/").status_code, 401)

    def test_logging_out_when_already_signed_out_is_harmless(self):
        self.assertEqual(self.client.post("/api/auth/jwt/logout/").status_code, 204)
