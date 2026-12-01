from django.contrib import admin
from django.urls import path, include
from users.views import LoginView, LogoutView, RefreshView

urlpatterns = [
    # Before djoser's jwt include: first match wins, so this one is the login.
    path('api/auth/jwt/create/', LoginView.as_view()),
    path('api/auth/jwt/refresh/', RefreshView.as_view()),
    path('api/auth/jwt/logout/', LogoutView.as_view()),
    path("admin/", admin.site.urls),
    path('api/finance/', include('finance.urls')),
    path('api/banking/', include('banking.urls')),
    path('api/users/', include('users.urls')),
    path('api-auth/', include('rest_framework.urls')),
    path('api/core/', include('core.urls')),
    path('api/auth/', include('djoser.urls')),
    path('api/auth/', include('djoser.urls.jwt')),
]
