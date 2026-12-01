from rest_framework import viewsets
from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.views import TokenObtainPairView
from users.models import User
from users.serializers import UserSerializer

class UserViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = User.objects.all()
    serializer_class = UserSerializer

    def get_queryset(self):
        return User.objects.filter(pk=self.request.user.pk)


class LoginView(TokenObtainPairView):
    """Djoser's jwt/create/ with a brute-force limit; the rate is under
    DEFAULT_THROTTLE_RATES["login"] in settings."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"
