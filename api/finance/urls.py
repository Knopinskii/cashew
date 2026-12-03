from django.urls import path, include
from rest_framework.routers import DefaultRouter

from finance import views


router = DefaultRouter()
router.register('income-categories', views.IncomeCategoryViewSet)
router.register('expense-categories', views.ExpenseCategoryViewSet)
router.register('incomes', views.IncomeViewSet)
router.register('transactions', views.TransactionViewSet)
router.register('wallets', views.WalletViewSet)


urlpatterns = [
    path('', include(router.urls)),
    path('stats/', views.StatsView.as_view()),
    path('plan/', views.MonthPlanView.as_view()),
    path('plan/limit/', views.MonthLimitView.as_view()),
    path('plan/income/', views.MonthIncomeView.as_view()),
]