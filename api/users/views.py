from django.conf import settings
from rest_framework import viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from users.models import User
from users.serializers import UserSerializer

class UserViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = User.objects.all()
    serializer_class = UserSerializer

    def get_queryset(self):
        return User.objects.filter(pk=self.request.user.pk)


REFRESH_COOKIE = "refresh"
# Only the auth endpoints ever need the cookie, so only they receive it.
REFRESH_COOKIE_PATH = "/api/auth/jwt/"


def set_refresh_cookie(response, token):
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds()),
        path=REFRESH_COOKIE_PATH,
        # HttpOnly: scripts on the page cannot read it, which is the point.
        httponly=True,
        # Plain http is only used on a developer's machine.
        secure=not settings.DEBUG,
        # Sent only on requests that start from our own site. The frontend and
        # the API are different origins but the same site, so this works.
        samesite="Strict",
    )


def clear_refresh_cookie(response):
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH, samesite="Strict")


class LoginView(TokenObtainPairView):
    """Djoser's jwt/create/ with a brute-force limit (rate under
    DEFAULT_THROTTLE_RATES["login"]). The refresh token goes into an HttpOnly
    cookie; the body carries only the short-lived access token."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        if response.status_code == 200:
            set_refresh_cookie(response, response.data.pop("refresh"))
        return response


class RefreshView(TokenRefreshView):
    """Trades the refresh cookie for a new access token and a new cookie.

    The token is read from the cookie only, never from the body: a refresh token
    that can be pasted into a request is one that can be stolen and replayed."""

    def post(self, request, *args, **kwargs):
        raw = request.COOKIES.get(REFRESH_COOKIE)
        serializer = self.get_serializer(data={"refresh": raw or ""})
        try:
            serializer.is_valid(raise_exception=True)
        except (TokenError, ValidationError):
            response = Response({"detail": "Signed out."}, status=401)
            clear_refresh_cookie(response)
            return response

        data = serializer.validated_data
        response = Response({"access": data["access"]})
        if data.get("refresh"):
            set_refresh_cookie(response, data["refresh"])
        return response


class LogoutView(APIView):
    """Burns the refresh token on the server and removes the cookie. Clearing
    only the browser's copy would leave a stolen copy working."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        raw = request.COOKIES.get(REFRESH_COOKIE)
        if raw:
            try:
                RefreshToken(raw).blacklist()
            except TokenError:
                pass  # already expired or burned: nothing left to revoke
        response = Response(status=204)
        clear_refresh_cookie(response)
        return response
