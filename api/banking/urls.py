from django.urls import path

from banking import views

urlpatterns = [
    path("banks/", views.BanksView.as_view()),
    path("connect/", views.ConnectView.as_view()),
    path("callback/", views.CallbackView.as_view()),
    path("connections/", views.ConnectionListView.as_view()),
    path("connections/<uuid:pk>/", views.ConnectionDetailView.as_view()),
    path("accounts/<uuid:pk>/", views.AccountView.as_view()),
    path("accounts/<uuid:pk>/sync/", views.SyncView.as_view()),
    path("inbox/", views.InboxView.as_view()),
    path("inbox/accept-suggested/", views.AcceptSuggestedView.as_view()),
    path("inbox/<uuid:pk>/accept/", views.AcceptView.as_view()),
    path("review/", views.ReviewListView.as_view()),
    path("review/confirm-all/", views.ReviewConfirmAllView.as_view()),
    path("review/remove-all/", views.ReviewRemoveAllView.as_view()),
    path("review/<uuid:pk>/confirm/", views.ReviewConfirmView.as_view()),
    path("review/<uuid:pk>/category/", views.ReviewCategoryView.as_view()),
    path("review/<uuid:pk>/undo/", views.ReviewUndoView.as_view()),
    path("summary/", views.SummaryView.as_view()),
    path("rules/", views.RuleListView.as_view()),
    path("rules/preview/", views.RulePreviewView.as_view()),
    path("rules/<uuid:pk>/", views.RuleDetailView.as_view()),
    path("inbox/<uuid:pk>/ignore/", views.IgnoreView.as_view()),
    path("inbox/ignore-all/", views.IgnoreAllView.as_view()),
]
