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
