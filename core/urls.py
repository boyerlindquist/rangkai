"""Core URL patterns."""
from django.urls import path, reverse_lazy
from django.contrib.auth import views as auth_views
from core import views

app_name = 'core'

urlpatterns = [
    path('', views.home_view, name='dashboard'),
    path('landing/', views.landing_view, name='landing'),
    path('untuk-wo/', views.landing_wo_view, name='landing_wo'),
    path('privasi/', views.privacy_policy_view, name='privacy_policy'),
    path('syarat-ketentuan/', views.terms_view, name='terms'),
    path('kebijakan-refund/', views.refund_policy_view, name='refund_policy'),
    path('checkout/', views.checkout_view, name='checkout'),
    path('checkout/select-plan/', views.checkout_select_plan_view, name='checkout_select_plan'),
    path('checkout/pay/<str:order_code>/', views.checkout_pay_view, name='checkout_pay'),
    path('checkout/pay/<str:order_code>/status/', views.checkout_pay_status_view, name='checkout_pay_status'),
    path('webhooks/sumopod/', views.sumopod_webhook_view, name='sumopod_webhook'),
    path('dashboard/', views.dashboard_view, name='dashboard_alias'),
    path('guide/', views.guide_view, name='guide'),
    path('register/', views.register_view, name='register'),
    path('onboarding/', views.onboarding_view, name='onboarding'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('join/', views.join_workspace_view, name='join_workspace'),
    path('redeem/', views.redeem_code_view, name='redeem_code'),
    path('redeem/preview/', views.redeem_code_preview_api, name='redeem_code_preview'),

    # Password Reset (Self-Service via Email) & Logged-In Change Password
    path(
        'password-reset/',
        auth_views.PasswordResetView.as_view(
            template_name='core/password_reset.html',
            email_template_name='core/password_reset_email.txt',
            subject_template_name='core/password_reset_subject.txt',
            success_url=reverse_lazy('core:password_reset_done'),
        ),
        name='password_reset',
    ),
    path(
        'password-reset/done/',
        auth_views.PasswordResetDoneView.as_view(
            template_name='core/password_reset_done.html',
        ),
        name='password_reset_done',
    ),
    path(
        'password-reset/<uidb64>/<token>/',
        auth_views.PasswordResetConfirmView.as_view(
            template_name='core/password_reset_confirm.html',
            success_url=reverse_lazy('core:password_reset_complete'),
        ),
        name='password_reset_confirm',
    ),
    path(
        'password-reset/complete/',
        auth_views.PasswordResetCompleteView.as_view(
            template_name='core/password_reset_complete.html',
        ),
        name='password_reset_complete',
    ),
    path('account/password/', views.change_password_view, name='change_password'),

    # Multi-workspace switcher
    path('switch-workspace/<int:pk>/', views.switch_workspace_view, name='switch_workspace'),
    path('switch-workspace/exit/', views.exit_workspace_inspect_view, name='exit_workspace'),

    # WO Portal (WO Manager & Admin)
    path('wo/', views.wo_portal_view, name='wo_portal'),
    path('wo/create-project/', views.wo_create_project_view, name='wo_create_project'),
    path('wo/branding/', views.wo_update_branding_view, name='wo_update_branding'),
    path('wo/topup/', views.wo_topup_checkout_view, name='wo_topup_checkout'),
    path('wo/project/<int:pk>/toggle-status/', views.wo_toggle_project_status_view, name='wo_toggle_project_status'),
    path('brand-logo/<int:profile_id>/', views.brand_logo_view, name='brand_logo'),
    path('brand-signature/<int:profile_id>/', views.brand_signature_view, name='brand_signature'),

    # Platform Admin Console (ALL access)
    path('platform-admin/', views.admin_console_view, name='admin_console'),
    path('platform-admin/outreach/<int:pk>/update/', views.admin_outreach_update_view, name='admin_outreach_update'),
    path('platform-admin/vendor/<int:pk>/moderate/', views.admin_vendor_moderate_view, name='admin_vendor_moderate'),

    # Workspace Settings & Role-Bound Invitations
    path('settings/', views.settings_view, name='settings'),
    path('settings/regenerate-code/', views.regenerate_invite_code_view, name='regenerate_invite_code'),
    path('settings/invitations/create/', views.create_invitation_view, name='create_invitation'),
    path('settings/invitations/<int:pk>/revoke/', views.revoke_invitation_view, name='revoke_invitation'),
    path('settings/wo-privacy/', views.toggle_wo_privacy_view, name='toggle_wo_privacy'),
    path('settings/member/<int:pk>/', views.manage_member_view, name='manage_member'),

    # Interactive Guided Tutorial ("Tur Praktik") API
    path('tutorial/state/', views.tutorial_state_api, name='tutorial_state'),
    path('tutorial/sample/', views.tutorial_sample_api, name='tutorial_sample'),
    path('tutorial/cleanup/', views.tutorial_cleanup_api, name='tutorial_cleanup'),
]
