from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path("", views.index, name="index"),
    path("healthz", views.healthz, name="healthz"),
    path("register/", views.register, name="register"),
    path("login/", auth_views.LoginView.as_view(redirect_authenticated_user=True), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    # JSON API used by static/finance/js/app.js
    path("api/dashboard", views.dashboard, name="api-dashboard"),
    path("api/transactions", views.transactions, name="api-transactions"),
    path("api/transactions/import", views.import_csv, name="api-import"),
    path("api/transactions/<int:tx_id>", views.transaction_detail, name="api-transaction"),
    path("api/export.csv", views.export_csv, name="api-export"),
    path("api/reset", views.reset, name="api-reset"),
    path("api/budgets", views.budgets, name="api-budgets"),
    path("api/savings", views.savings, name="api-savings"),
    path("api/chat", views.chat, name="api-chat"),
]
