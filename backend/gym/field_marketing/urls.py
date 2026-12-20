"""نشانی‌های بازاریابانِ میدانی: لینکِ ارجاعِ عمومیِ /m/<کد>/ و پنلِ /marketer/… (namespace = field_marketing)."""
from django.urls import path

from . import views

app_name = 'field_marketing'

urlpatterns = [
    path('m/<slug:code>/', views.ref_redirect, name='ref'),
    path('marketer/login/', views.login_view, name='login'),
    path('marketer/logout/', views.logout_view, name='logout'),
    path('marketer/password/', views.password_view, name='password'),
    path('marketer/', views.dashboard, name='dashboard'),
    path('marketer/link/', views.link_view, name='link'),
    path('marketer/link/qr.<str:kind>', views.link_qr, name='link_qr'),
    path('marketer/link/card/', views.link_card, name='link_card'),
    path('marketer/customers/', views.customers, name='customers'),
    path('marketer/customers/new/', views.customer_new, name='customer_new'),
    path('marketer/customers/<int:pk>/', views.customer_detail, name='customer'),
    path('marketer/customers/<int:pk>/edit/', views.customer_edit, name='customer_edit'),
    path('marketer/customers/<int:pk>/heatmap/', views.customer_heatmap, name='customer_heatmap'),
    path('marketer/customers/<int:pk>/replay/', views.customer_replay, name='customer_replay'),
    path('marketer/assets/<str:name>', views.asset, name='asset'),
    path('marketer/plans/', views.plans, name='plans'),
    path('marketer/plans/new/', views.plan_new, name='plan_new'),
    path('marketer/plans/<int:pk>/', views.plan_detail, name='plan'),
    path('marketer/plans/<int:pk>/edit/', views.plan_edit, name='plan_edit'),
    path('marketer/earnings/', views.earnings_view, name='earnings'),
    path('marketer/reports/', views.reports_view, name='reports'),
    # chgfield3: قیمتِ توکن و درخواستِ شارژ؛ کدهای تخفیفِ خودِ بازاریاب
    path('marketer/wallet/', views.wallet_view, name='wallet'),
    path('marketer/wallet/<int:pk>/cancel/', views.topup_cancel, name='topup_cancel'),
    path('marketer/codes/', views.codes_view, name='codes'),
    path('marketer/codes/new/', views.code_new, name='code_new'),
    path('marketer/codes/<int:pk>/edit/', views.code_edit, name='code_edit'),
    path('marketer/codes/<int:pk>/delete/', views.code_delete, name='code_delete'),
]
