"""
Automated test suite for Role Management, WO Multi-Workspace, Couple Privacy Isolation,
Platform Admin ALL access, and Simulated Checkout.
"""
from django.test import TestCase, Client, override_settings
from django.urls import reverse
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError

from core.models import (
    AccountProfile,
    Wedding,
    WeddingMembership,
    WorkspaceInvitation,
    Order,
)


@override_settings(SUMOPOD_API_KEY='', SUMOPOD_TEST_AMOUNT=0)
class RoleManagementAndCheckoutTests(TestCase):
    def setUp(self):
        self.client = Client()

    def test_checkout_wedding_owner_provisions_workspace(self):
        # Layer 1: Register account
        reg = self.client.post(reverse('core:register'), {
            'username': 'pengantin_a',
            'email': 'a@example.com',
            'password': 'password123',
            'password_confirm': 'password123',
            'accept_terms': 'on',
        })
        self.assertRedirects(reg, reverse('core:onboarding'))

        # Layer 2: Checkout Paket Wedding Owner
        resp = self.client.post(reverse('core:checkout'), {
            'plan_type': 'wedding_owner',
            'payment_method': 'qris',
            'groom_name': 'Dimas',
            'bride_name': 'Nadya',
            'accept_terms': 'on',
        })
        self.assertRedirects(resp, reverse('core:dashboard'))
        user = User.objects.get(username='pengantin_a')
        self.assertEqual(user.profile.account_type, 'couple')
        self.assertEqual(user.profile.project_quota, 1)
        self.assertEqual(Order.objects.filter(user=user, status='paid', plan_type='wedding_owner').count(), 1)
        membership = WeddingMembership.objects.get(user=user)
        self.assertEqual(membership.role, 'owner')

    def test_checkout_wo_manager_provisions_wo_portal(self):
        # Layer 1: Register account
        reg = self.client.post(reverse('core:register'), {
            'username': 'wo_surya',
            'email': 'surya@example.com',
            'password': 'password123',
            'password_confirm': 'password123',
            'accept_terms': 'on',
        })
        self.assertRedirects(reg, reverse('core:onboarding'))

        # Layer 2: Checkout Paket WO Manager
        resp = self.client.post(reverse('core:checkout'), {
            'plan_type': 'wo_manager',
            'payment_method': 'qris',
            'organization_name': 'Surya Wedding Organizer',
            'accept_terms': 'on',
        })
        self.assertRedirects(resp, reverse('core:wo_portal'))
        user = User.objects.get(username='wo_surya')
        self.assertEqual(user.profile.account_type, 'wo_manager')
        self.assertEqual(user.profile.organization_name, 'Surya Wedding Organizer')
        self.assertEqual(user.profile.project_quota, 10)
        self.assertEqual(Order.objects.filter(user=user, status='paid', plan_type='wo_manager').count(), 1)

    def test_couple_owner_limited_to_one_wedding(self):
        u = User.objects.create_user(username='couple1', password='password123')
        AccountProfile.objects.create(user=u, account_type='couple', project_quota=1)
        w1 = Wedding.objects.create(groom_name='A', bride_name='B')
        w2 = Wedding.objects.create(groom_name='C', bride_name='D')
        WeddingMembership.objects.create(user=u, wedding=w1, role='owner')

        with self.assertRaises(ValidationError):
            WeddingMembership.objects.create(user=u, wedding=w2, role='co_owner')

    def test_wo_multi_project_switcher_and_couple_privacy(self):
        wo = User.objects.create_user(username='wo_lead', password='password123')
        AccountProfile.objects.create(
            user=wo,
            account_type='wo_manager',
            organization_name='Atelier WO',
            project_quota=5,
        )
        self.client.login(username='wo_lead', password='password123')

        # Create 2 client projects
        for g, b in [('Budi', 'Ani'), ('Reza', 'Dina')]:
            resp = self.client.post(reverse('core:wo_create_project'), {
                'groom_name': g,
                'bride_name': b,
                'budget_style': 'balanced',
            })
            self.assertRedirects(resp, reverse('core:wo_portal'))

        self.assertEqual(Wedding.objects.filter(managed_by=wo).count(), 2)
        w1, w2 = list(Wedding.objects.filter(managed_by=wo).order_by('pk'))

        # Switch to w1 (by default allow_wo_budget_access is False!)
        self.assertFalse(w1.allow_wo_budget_access)
        resp = self.client.get(reverse('core:switch_workspace', args=[w1.pk]))
        self.assertRedirects(resp, reverse('core:dashboard'))

        # WO Manager MUST be blocked (403) from private Savings Tracker
        resp_savings = self.client.get(reverse('finances:savings_tracker'))
        self.assertEqual(resp_savings.status_code, 403)

        # WO Manager ALWAYS has access to Vendors directory even when budget is locked
        self.assertEqual(self.client.get(reverse('vendors:compare')).status_code, 200)

        # By default (locked), GET /budgets/ renders friendly locked page; POST mutation returns 403
        resp_budget_locked = self.client.get(reverse('finances:dashboard'))
        self.assertEqual(resp_budget_locked.status_code, 200)
        self.assertContains(resp_budget_locked, 'Memerlukan Izin Akses')
        self.assertEqual(self.client.post(reverse('finances:add_item'), {}).status_code, 403)

        # Settings form hides total_budget from WO Manager while locked
        resp_settings = self.client.get(reverse('core:settings'))
        self.assertNotContains(resp_settings, 'name="total_budget"')

        # Couple joins via generated 2-use owner invite: spouse 1 -> owner, spouse 2 -> co_owner
        couple_inv = WorkspaceInvitation.objects.get(wedding=w1, role='owner')
        self.assertEqual(couple_inv.max_uses, 2)

        c_spouse1 = Client()
        c_spouse1.post(reverse('core:register'), {
            'username': 'budi_groom',
            'email': 'budi@example.com',
            'password': 'password123',
            'password_confirm': 'password123',
            'accept_terms': 'on',
        })
        resp_join1 = c_spouse1.post(reverse('core:join_workspace'), {'invite_code': couple_inv.code})
        self.assertRedirects(resp_join1, reverse('core:dashboard'))
        self.assertEqual(WeddingMembership.objects.get(user__username='budi_groom', wedding=w1).role, 'owner')

        # Couple CAN access Savings Tracker
        self.assertEqual(c_spouse1.get(reverse('finances:savings_tracker')).status_code, 200)

        # Couple toggles WO budget access ON -> WO Manager can now access /budgets/
        c_spouse1.post(reverse('core:toggle_wo_privacy'))
        w1.refresh_from_db()
        self.assertTrue(w1.allow_wo_budget_access)

        resp_budget_unlocked = self.client.get(reverse('finances:dashboard'))
        self.assertEqual(resp_budget_unlocked.status_code, 200)
        self.assertNotContains(resp_budget_unlocked, 'Memerlukan Izin Akses')

        # Spouse 2 joins with same invite -> becomes co_owner, then invite deactivates
        c_spouse2 = Client()
        c_spouse2.post(reverse('core:register'), {
            'username': 'ani_bride',
            'email': 'ani@example.com',
            'password': 'password123',
            'password_confirm': 'password123',
            'accept_terms': 'on',
        })
        c_spouse2.post(reverse('core:join_workspace'), {'invite_code': couple_inv.code})
        self.assertEqual(WeddingMembership.objects.get(user__username='ani_bride', wedding=w1).role, 'co_owner')
        couple_inv.refresh_from_db()
        self.assertFalse(couple_inv.is_active)

    def test_platform_admin_has_all_access(self):
        admin_user = User.objects.create_user(
            username='super_rangkai',
            password='password123',
            is_staff=True,
            is_superuser=True,
        )
        AccountProfile.objects.create(user=admin_user, account_type='admin', project_quota=0)

        w = Wedding.objects.create(groom_name='Klien', bride_name='Privat', allow_wo_budget_access=False)

        self.client.login(username='super_rangkai', password='password123')
        self.assertEqual(self.client.get(reverse('core:admin_console')).status_code, 200)
        self.assertEqual(self.client.get(reverse('core:wo_portal')).status_code, 200)

        # Admin can inspect ANY workspace including Savings & locked Budget
        self.client.get(reverse('core:switch_workspace', args=[w.pk]))
        self.assertEqual(self.client.get(reverse('finances:savings_tracker')).status_code, 200)
        self.assertEqual(self.client.get(reverse('finances:dashboard')).status_code, 200)
        self.assertEqual(self.client.get(reverse('vendors:compare')).status_code, 200)
        self.assertEqual(self.client.get(reverse('core:settings')).status_code, 200)

    def test_qa_regression_fixes(self):
        """Verify QA fixes: YYYY-MM-DD date rendering, invite preview, and clean vendor form."""
        import datetime
        u = User.objects.create_user(username='qa_fix_owner', password='password123')
        AccountProfile.objects.create(user=u, account_type='couple', project_quota=1)
        w = Wedding.objects.create(
            groom_name='Raka',
            bride_name='Sinta',
            wedding_date=datetime.date(2026, 12, 20),
        )
        WeddingMembership.objects.create(user=u, wedding=w, role='owner')
        inv = WorkspaceInvitation.objects.create(wedding=w, role='co_owner', max_uses=1, created_by=u)

        # 1. Settings renders HTML5 date value as YYYY-MM-DD (never blank!)
        self.client.login(username='qa_fix_owner', password='password123')
        resp_settings = self.client.get(reverse('core:settings'))
        self.assertContains(resp_settings, 'value="2026-12-20"')

        # 2. Vendor sheet hides raw English weight labels and renders weighted evaluation section
        resp_vendors = self.client.get(reverse('vendors:compare'))
        self.assertNotContains(resp_vendors, 'Weight price')
        self.assertContains(resp_vendors, 'Evaluasi Berbobot')
        self.assertContains(resp_vendors, 'Harga & Value')

        # 3. Adding vendor with category & 1-5 scores succeeds cleanly
        resp_add = self.client.post(reverse('vendors:add'), {
            'name': 'Catering Berkah',
            'category': 'catering',
            'price_estimate': '45000000',
            'status': 'shortlist',
            'score_price': '4',
            'score_quality': '5',
            'score_facility': '4',
            'score_reputation': '5',
        })
        self.assertRedirects(resp_add, reverse('vendors:compare'))
        self.assertContains(self.client.get(reverse('vendors:compare')), 'Catering Berkah')

        # 4. Register join page shows invite preview banner with workspace name & role
        c_guest = Client()
        resp_reg = c_guest.get(f"{reverse('core:register')}?mode=join&code={inv.code}")
        self.assertContains(resp_reg, 'Raka &amp; Sinta')
        self.assertContains(resp_reg, 'Co-Owner')

    def test_cross_tenant_idor_isolation(self):
        """Ensure User A (Workspace A) gets 404 when attempting IDOR mutations on Workspace B objects."""
        import datetime
        from finances.models import BudgetCategory, BudgetItem, SavingsGoal, SavingsDeposit
        from vendors.models import VendorCandidate
        from guests.models import Guest
        from operations.models import TaskMilestone

        # Workspace A + Owner A
        ua = User.objects.create_user(username='idor_owner_a', password='password123')
        AccountProfile.objects.create(user=ua, account_type='couple', project_quota=1)
        wa = Wedding.objects.create(groom_name='A1', bride_name='A2')
        WeddingMembership.objects.create(user=ua, wedding=wa, role='owner')

        # Workspace B + Owner B + Objects
        ub = User.objects.create_user(username='idor_owner_b', password='password123')
        AccountProfile.objects.create(user=ub, account_type='couple', project_quota=1)
        wb = Wedding.objects.create(groom_name='B1', bride_name='B2')
        mb = WeddingMembership.objects.create(user=ub, wedding=wb, role='owner')
        inv_b = WorkspaceInvitation.objects.create(wedding=wb, role='crew', created_by=ub)

        cat_b = BudgetCategory.objects.create(wedding=wb, name='Cat B', allocation_percentage=20)
        item_b = BudgetItem.objects.create(wedding=wb, category=cat_b, name='Secret Item B', actual_cost=10000000)
        goal_b = SavingsGoal.objects.create(wedding=wb, target_amount=50000000)
        dep_b = SavingsDeposit.objects.create(goal=goal_b, amount=5000000, date=datetime.date.today(), depositor='B1')
        vendor_b = VendorCandidate.objects.create(wedding=wb, name='Vendor B', category='catering')
        guest_b = Guest.objects.create(wedding=wb, name='Tamu B')
        task_b = TaskMilestone.objects.create(wedding=wb, phase='d30', title='Task B')

        # Login as Owner A and attempt IDOR across EVERY module against Workspace B IDs
        self.client.login(username='idor_owner_a', password='password123')

        idor_posts = [
            reverse('finances:delete_item', args=[item_b.pk]),
            reverse('finances:delete_category', args=[cat_b.pk]),
            reverse('finances:delete_savings_deposit', args=[dep_b.pk]),
            reverse('vendors:delete', args=[vendor_b.pk]),
            reverse('guests:delete', args=[guest_b.pk]),
            reverse('operations-checklist:toggle_task', args=[task_b.pk]),
            reverse('core:manage_member', args=[mb.pk]),
            reverse('core:revoke_invitation', args=[inv_b.pk]),
        ]
        for url in idor_posts:
            resp = self.client.post(url, {'action': 'remove'})
            self.assertEqual(resp.status_code, 404, f'IDOR failed on {url}: got {resp.status_code}')

        # Verify zero Workspace B objects were modified or deleted
        self.assertTrue(BudgetItem.objects.filter(pk=item_b.pk).exists())
        self.assertTrue(SavingsDeposit.objects.filter(pk=dep_b.pk).exists())
        self.assertTrue(VendorCandidate.objects.filter(pk=vendor_b.pk).exists())
        self.assertTrue(Guest.objects.filter(pk=guest_b.pk).exists())
        self.assertTrue(WeddingMembership.objects.filter(pk=mb.pk).exists())
        self.assertTrue(WorkspaceInvitation.objects.get(pk=inv_b.pk).is_active)

    def test_business_edge_cases_quota_join_and_excel(self):
        """Test WO full quota rejection, logged-in couple max-1 join block, multi-project crew switcher, and guest Excel download."""
        # 1. WO Manager with quota = 2
        wo = User.objects.create_user(username='edge_wo', password='password123')
        AccountProfile.objects.create(user=wo, account_type='wo_manager', organization_name='Edge WO', project_quota=2)
        self.client.login(username='edge_wo', password='password123')

        for g, b in [('P1', 'W1'), ('P2', 'W2')]:
            self.client.post(reverse('core:wo_create_project'), {'groom_name': g, 'bride_name': b, 'budget_style': 'balanced'})
        self.assertEqual(Wedding.objects.filter(managed_by=wo).count(), 2)

        # 3rd project MUST be rejected due to exhausted project credits (2/2)
        resp_3rd = self.client.post(reverse('core:wo_create_project'), {'groom_name': 'P3', 'bride_name': 'W3', 'budget_style': 'balanced'}, follow=True)
        self.assertEqual(Wedding.objects.filter(managed_by=wo).count(), 2)
        self.assertContains(resp_3rd, 'sudah habis terpakai')

        w1, w2 = list(Wedding.objects.filter(managed_by=wo).order_by('pk'))
        inv_owner_w2 = WorkspaceInvitation.objects.get(wedding=w2, role='owner')
        inv_crew_w1 = WorkspaceInvitation.objects.get(wedding=w1, role='crew')
        inv_crew_w2 = WorkspaceInvitation.objects.get(wedding=w2, role='crew')

        # 2. Logged-in Couple Owner tries to join 2nd wedding via /join/ -> rejected!
        u_couple = User.objects.create_user(username='edge_couple', password='password123')
        AccountProfile.objects.create(user=u_couple, account_type='couple', project_quota=1)
        WeddingMembership.objects.create(user=u_couple, wedding=w1, role='owner')
        c_couple = Client()
        c_couple.login(username='edge_couple', password='password123')
        resp_join_2nd = c_couple.post(reverse('core:join_workspace'), {'invite_code': inv_owner_w2.code})
        self.assertContains(resp_join_2nd, 'hanya bisa memiliki 1 workspace')
        self.assertEqual(WeddingMembership.objects.filter(user=u_couple).count(), 1)

        # 3. Logged-in Crew joins 2 projects -> succeeds & Workspace Switcher appears!
        u_crew = User.objects.create_user(username='edge_crew', password='password123')
        AccountProfile.objects.create(user=u_crew, account_type='crew', project_quota=0)
        c_crew = Client()
        c_crew.login(username='edge_crew', password='password123')
        c_crew.post(reverse('core:join_workspace'), {'invite_code': inv_crew_w1.code})
        c_crew.post(reverse('core:join_workspace'), {'invite_code': inv_crew_w2.code})
        self.assertEqual(WeddingMembership.objects.filter(user=u_crew).count(), 2)
        resp_crew_dash = c_crew.get(reverse('core:dashboard'))
        self.assertContains(resp_crew_dash, 'ui-ws-switcher')

        # 4. Guest Excel template download works for Owner & WO Manager, blocked (403) for Crew
        resp_tpl_couple = c_couple.get(reverse('guests:download_template'))
        self.assertEqual(resp_tpl_couple.status_code, 200)
        self.assertIn('spreadsheetml', resp_tpl_couple['Content-Type'])

        self.client.get(reverse('core:switch_workspace', args=[w1.pk]))
        resp_tpl_wo = self.client.get(reverse('guests:download_template'))
        self.assertEqual(resp_tpl_wo.status_code, 200)

        resp_tpl_crew = c_crew.get(reverse('guests:download_template'))
        self.assertEqual(resp_tpl_crew.status_code, 403)

    def test_password_reset_and_change_flows(self):
        """Test self-service email password reset, logged-in password change, and Admin Console password reset."""
        from django.core import mail
        from django.contrib.auth.tokens import default_token_generator
        from django.utils.http import urlsafe_base64_encode
        from django.utils.encoding import force_bytes

        u = User.objects.create_user(username='pwd_user', email='pwd_user@example.com', password='oldpassword123')
        AccountProfile.objects.create(user=u, account_type='couple', project_quota=1)
        w = Wedding.objects.create(groom_name='G', bride_name='B')
        WeddingMembership.objects.create(user=u, wedding=w, role='owner')

        # 1. Self-service password reset request sends email with valid token
        resp_req = self.client.post(reverse('core:password_reset'), {'email': 'pwd_user@example.com'})
        self.assertRedirects(resp_req, reverse('core:password_reset_done'))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Rangkai.click', mail.outbox[0].subject)

        uid = urlsafe_base64_encode(force_bytes(u.pk))
        token = default_token_generator.make_token(u)
        confirm_url = reverse('core:password_reset_confirm', args=[uid, token])
        # Django's PasswordResetConfirmView redirects to set-password session token first
        resp_get = self.client.get(confirm_url, follow=True)
        self.assertEqual(resp_get.status_code, 200)
        resp_post = self.client.post(resp_get.request['PATH_INFO'], {
            'new_password1': 'newpass12345',
            'new_password2': 'newpass12345',
        })
        self.assertRedirects(resp_post, reverse('core:password_reset_complete'))
        u.refresh_from_db()
        self.assertTrue(u.check_password('newpass12345'))

        # 2. Logged-in user changes own password via /account/password/
        self.client.login(username='pwd_user', password='newpass12345')
        resp_chg = self.client.post(reverse('core:change_password'), {
            'old_password': 'newpass12345',
            'new_password1': 'changedpass99',
            'new_password2': 'changedpass99',
        })
        self.assertRedirects(resp_chg, reverse('core:change_password'))
        u.refresh_from_db()
        self.assertTrue(u.check_password('changedpass99'))

        # 3. Platform Admin resets user password from Admin Console
        adm = User.objects.create_user(username='pwd_admin', password='adminpass123', is_staff=True, is_superuser=True)
        AccountProfile.objects.create(user=adm, account_type='admin', project_quota=0)
        c_adm = Client()
        c_adm.login(username='pwd_admin', password='adminpass123')
        resp_adm = c_adm.post(reverse('core:admin_console'), {
            'action': 'reset_password',
            'user_id': u.pk,
            'new_password': 'adminreset888',
        })
        self.assertRedirects(resp_adm, f"{reverse('core:admin_console')}?tab=users")
        u.refresh_from_db()
        self.assertTrue(u.check_password('adminreset888'))


class SumopodPaymentTests(TestCase):
    """End-to-end tests for Sumopod QRIS checkout, API status polling, and webhooks."""

    @staticmethod
    def _make_svix_sig(secret, svix_id, svix_ts, raw_body):
        import base64
        import hashlib
        import hmac
        clean = secret[6:] if secret.startswith('whsec_') else secret
        secret_bytes = base64.b64decode(clean)
        signed = f'{svix_id}.{svix_ts}.{raw_body}'.encode('utf-8')
        digest = base64.b64encode(hmac.new(secret_bytes, signed, hashlib.sha256).digest()).decode('utf-8')
        return f'v1,{digest}'

    def test_sumopod_checkout_and_api_polling_activation(self):
        from datetime import timedelta
        from unittest.mock import patch
        from django.test import override_settings
        from django.utils import timezone
        from core.models import Order

        mock_create_resp = {
            'payment_id': 'pay-uuid-1234',
            'order_id': 'RNK-MOCK',
            'amount': 99000,
            'fee': 1343,
            'net_amount': 147657,
            'payment_link_url': 'https://pay-sandbox.sumopod.com/pay/pay-uuid-1234',
            'payment_code': '',
            'status': 'pending',
            'expires_at': timezone.now() + timedelta(hours=24),
            'raw': {},
        }

        with override_settings(SUMOPOD_API_KEY='sk_sandbox_test'):
            # Layer 1: Register account first
            reg = self.client.post(reverse('core:register'), {
                'username': 'sumo_couple',
                'email': 'sumo@example.com',
                'password': 'password123',
                'password_confirm': 'password123',
                'accept_terms': 'on',
            })
            self.assertRedirects(reg, reverse('core:onboarding'))

            # Layer 2: Checkout generates Sumopod QRIS
            with patch('core.services.sumopod.create_payment', return_value=mock_create_resp) as m_create:
                resp = self.client.post(reverse('core:checkout'), {
                    'plan_type': 'wedding_owner',
                    'groom_name': 'Raka',
                    'bride_name': 'Sinta',
                    'payment_method': 'qris',
                    'accept_terms': 'on',
                })
                m_create.assert_called_once()

            order = Order.objects.get(user__username='sumo_couple')
            self.assertEqual(order.status, 'pending')
            self.assertEqual(order.gateway_ref, 'pay-uuid-1234')
            self.assertEqual(order.payment_link_url, 'https://pay-sandbox.sumopod.com/pay/pay-uuid-1234')
            self.assertEqual(order.user.profile.plan_status, 'pending')
            self.assertRedirects(resp, reverse('core:checkout_pay', kwargs={'order_code': order.order_code}))

            # Native Rangkai payment page renders embedded QRIS link
            pay_page = self.client.get(reverse('core:checkout_pay', kwargs={'order_code': order.order_code}))
            self.assertEqual(pay_page.status_code, 200)
            self.assertContains(pay_page, 'https://pay-sandbox.sumopod.com/pay/pay-uuid-1234')

            # API polling detects completed payment & provisions Wedding workspace
            mock_status_resp = {
                'payment_id': 'pay-uuid-1234',
                'order_id': order.order_code,
                'amount': 99000,
                'fee': 1343,
                'net_amount': 147657,
                'status': 'completed',
                'paid_at': timezone.now(),
                'raw': {},
            }
            with patch('core.services.sumopod.get_payment_status', return_value=mock_status_resp):
                poll_resp = self.client.get(
                    reverse('core:checkout_pay_status', kwargs={'order_code': order.order_code})
                )
            self.assertEqual(poll_resp.status_code, 200)
            payload = poll_resp.json()
            self.assertTrue(payload['paid'])

            order.refresh_from_db()
            self.assertEqual(order.status, 'paid')
            order.user.profile.refresh_from_db()
            self.assertEqual(order.user.profile.plan_status, 'active')
            self.assertEqual(WeddingMembership.objects.filter(user=order.user, role='owner').count(), 1)

            # Visiting checkout_pay auto-logs buyer in and redirects to dashboard
            done_resp = self.client.get(reverse('core:checkout_pay', kwargs={'order_code': order.order_code}))
            self.assertRedirects(done_resp, reverse('core:dashboard'))

    def test_sumopod_checkout_error_rolls_back_order_keeps_account(self):
        from unittest.mock import patch
        from django.test import override_settings
        from core.services.sumopod import SumopodError

        # Layer 1: Register account first
        self.client.post(reverse('core:register'), {
            'username': 'rollback_wo',
            'email': 'rollback@example.com',
            'password': 'password123',
            'password_confirm': 'password123',
            'accept_terms': 'on',
        })
        with override_settings(SUMOPOD_API_KEY='sk_sandbox_test'):
            with patch('core.services.sumopod.create_payment', side_effect=SumopodError('Gateway timeout')):
                resp = self.client.post(reverse('core:checkout'), {
                    'plan_type': 'wo_manager',
                    'organization_name': 'Rollback WO',
                    'payment_method': 'qris',
                    'accept_terms': 'on',
                })
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(User.objects.filter(username='rollback_wo').exists())
        self.assertEqual(Order.objects.filter(user__username='rollback_wo').count(), 0)

    def test_sumopod_webhook_token_svix_isolation_and_idempotency(self):
        import base64
        import json
        from django.test import override_settings
        from core.models import Order

        user = User.objects.create_user(username='wh_buyer', email='wh@example.com', password='password123')
        AccountProfile.objects.create(user=user, account_type='couple', project_quota=0, plan_status='pending')
        order = Order.objects.create(
            user=user,
            customer_email=user.email,
            plan_type='wedding_owner',
            amount=99000,
            payment_method='qris',
            status='pending',
            gateway_ref='pay-wh-999',
            metadata={'groom_name': 'Budi', 'bride_name': 'Ayu', 'wedding_date': '2027-05-10'},
        )

        secret_b64 = base64.b64encode(b'super-secret-svix-key-32-bytes!!').decode('utf-8')
        whsec = f'whsec_{secret_b64}'
        webhook_url = reverse('core:sumopod_webhook')

        with override_settings(
            SUMOPOD_WEBHOOK_TOKEN='whtok_test_123',
            SUMOPOD_WEBHOOK_SECRET=whsec,
            SUMOPOD_FORWARD_WEBHOOK_URL='',
        ):
            # 1. Invalid token/signature rejected with 401
            r_bad = self.client.post(
                webhook_url,
                data=json.dumps({'event_type': 'payment.test'}),
                content_type='application/json',
                HTTP_X_WEBHOOK_TOKEN='wrong_token',
            )
            self.assertEqual(r_bad.status_code, 401)

            # 2. Valid X-Webhook-Token + payment.test returns 200
            r_test = self.client.post(
                webhook_url,
                data=json.dumps({'event_type': 'payment.test', 'data': {}}),
                content_type='application/json',
                HTTP_X_WEBHOOK_TOKEN='whtok_test_123',
            )
            self.assertEqual(r_test.status_code, 200)
            self.assertTrue(r_test.json()['ok'])

            # 3. Non-RNK order (e.g. TickerWatch) is safely ignored with 200
            r_tw = self.client.post(
                webhook_url,
                data=json.dumps({
                    'event_type': 'payment.completed',
                    'data': {'payment_id': 'pay-tw-1', 'order_id': 'TW-2026-001', 'amount': 50000},
                }),
                content_type='application/json',
                HTTP_X_WEBHOOK_TOKEN='whtok_test_123',
            )
            self.assertEqual(r_tw.status_code, 200)
            self.assertTrue(r_tw.json()['ignored'])
            self.assertEqual(r_tw.json()['reason'], 'non_rangkai_order')

            # 4. Valid Svix HMAC signature completes order & provisions Wedding idempotently
            completed_body = json.dumps({
                'event_type': 'payment.completed',
                'data': {
                    'payment_id': 'pay-wh-999',
                    'order_id': order.order_code,
                    'amount': 99000,
                    'fee': 1343,
                    'net_amount': 147657,
                    'status': 'completed',
                    'paid_at': '2026-11-20T06:00:00Z',
                },
            })
            svix_id = 'msg_test_001'
            svix_ts = '1763618400'
            svix_sig = self._make_svix_sig(whsec, svix_id, svix_ts, completed_body)

            r_ok1 = self.client.post(
                webhook_url,
                data=completed_body,
                content_type='application/json',
                HTTP_SVIX_ID=svix_id,
                HTTP_SVIX_TIMESTAMP=svix_ts,
                HTTP_SVIX_SIGNATURE=svix_sig,
            )
            self.assertEqual(r_ok1.status_code, 200)
            self.assertEqual(r_ok1.json()['status'], 'paid')

            # Re-sending same webhook is idempotent (still 1 Wedding, no crash)
            r_ok2 = self.client.post(
                webhook_url,
                data=completed_body,
                content_type='application/json',
                HTTP_X_WEBHOOK_TOKEN='whtok_test_123',
            )
            self.assertEqual(r_ok2.status_code, 200)
            order.refresh_from_db()
            self.assertEqual(order.status, 'paid')
            self.assertEqual(order.gateway_fee, 1343)
            self.assertEqual(WeddingMembership.objects.filter(user=user, role='owner').count(), 1)

    def test_decoupled_3_layer_onboarding_pending_gate_and_admin_activation(self):
        from datetime import timedelta
        from unittest.mock import patch
        from django.test import override_settings
        from django.utils import timezone
        from core.models import Order

        # 1. Pending user logs in -> routed to /onboarding/ & blocked from Layer-3 app routes
        u1 = User.objects.create_user(username='unpaid_1', email='u1@example.com', password='password123')
        AccountProfile.objects.create(user=u1, account_type='couple', project_quota=0, plan_status='pending')
        o1 = Order.objects.create(
            user=u1,
            customer_email=u1.email,
            plan_type='wedding_owner',
            amount=99000,
            payment_method='qris',
            status='pending',
            payment_link_url='https://checkout.pymnt.app/payment-links/test-active',
            expires_at=timezone.now() + timedelta(hours=12),
            metadata={'groom_name': 'Aldi', 'bride_name': 'Rani'},
        )
        r1 = self.client.post(reverse('core:login'), {'username': 'unpaid_1', 'password': 'password123'})
        self.assertRedirects(r1, reverse('core:onboarding'))

        # Pending user cannot access Layer-3 routes (budgets, vendors, settings)
        self.assertRedirects(self.client.get(reverse('finances:dashboard')), reverse('core:onboarding'))
        self.assertRedirects(self.client.get(reverse('vendors:compare')), reverse('core:onboarding'))

        # Onboarding Hub shows resume banner for active pending QRIS
        onb_get = self.client.get(reverse('core:onboarding'))
        self.assertEqual(onb_get.status_code, 200)
        self.assertContains(onb_get, o1.order_code)

        # Submitting /checkout/ generates a fresh QRIS order & cancels the old pending order
        mock_create_resp = {
            'payment_id': 'pay-uuid-fresh',
            'order_id': 'RNK-FRESH',
            'amount': 299000,
            'fee': 3793,
            'net_amount': 495207,
            'payment_link_url': 'https://checkout.pymnt.app/payment-links/fresh-wo',
            'payment_code': '',
            'status': 'pending',
            'expires_at': timezone.now() + timedelta(hours=24),
            'raw': {},
        }
        with override_settings(SUMOPOD_API_KEY='sk_live_test'):
            with patch('core.services.sumopod.create_payment', return_value=mock_create_resp):
                co_post = self.client.post(reverse('core:checkout'), {
                    'plan_type': 'wo_manager',
                    'organization_name': 'Aldi Events WO',
                    'payment_method': 'qris',
                    'accept_terms': 'on',
                })
        o1.refresh_from_db()
        self.assertEqual(o1.status, 'cancelled')
        new_order = Order.objects.filter(user=u1, status='pending').first()
        self.assertIsNotNone(new_order)
        self.assertEqual(new_order.plan_type, 'wo_manager')
        self.assertRedirects(co_post, reverse('core:checkout_pay', kwargs={'order_code': new_order.order_code}))

        # 2. Admin Console manual "Tandai Lunas" activates pending order & profile
        adm = User.objects.create_user(username='pay_admin', password='adminpass123', is_staff=True, is_superuser=True)
        AccountProfile.objects.create(user=adm, account_type='admin', project_quota=0)
        c_adm = Client()
        c_adm.login(username='pay_admin', password='adminpass123')
        r_mark = c_adm.post(reverse('core:admin_console'), {
            'action': 'mark_order_paid',
            'order_id': new_order.pk,
        })
        self.assertRedirects(r_mark, reverse('core:admin_console'))
        new_order.refresh_from_db()
        self.assertEqual(new_order.status, 'paid')
        u1.profile.refresh_from_db()
        self.assertEqual(u1.profile.plan_status, 'active')
        self.assertEqual(u1.profile.account_type, 'wo_manager')

    def test_sumopod_webhook_forwards_non_rangkai_orders_when_configured(self):
        import json
        from unittest.mock import patch
        from django.test import override_settings

        webhook_url = reverse('core:sumopod_webhook')
        tw_payload = json.dumps({
            'event_type': 'payment.completed',
            'data': {'payment_id': 'pay-tw-99', 'order_id': 'TW-2026-099', 'amount': 50000},
        })
        with override_settings(
            SUMOPOD_WEBHOOK_TOKEN='whtok_fwd_123',
            SUMOPOD_FORWARD_WEBHOOK_URL='https://tickerwatch.example.com/webhooks/sumopod',
        ):
            with patch('core.services.sumopod.forward_webhook', return_value=(200, '{"ok":true}')) as m_fwd:
                resp = self.client.post(
                    webhook_url,
                    data=tw_payload,
                    content_type='application/json',
                    HTTP_X_WEBHOOK_TOKEN='whtok_fwd_123',
                )
                m_fwd.assert_called_once()
                call_args = m_fwd.call_args[0]
                self.assertEqual(call_args[0], 'https://tickerwatch.example.com/webhooks/sumopod')
                self.assertEqual(call_args[2], tw_payload.encode('utf-8'))
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()['forwarded'])

    def test_authenticated_pages_send_no_store_cache_headers(self):
        u = User.objects.create_user(username='cache_user', password='password123')
        AccountProfile.objects.create(user=u, account_type='couple', project_quota=1, plan_status='active')
        w = Wedding.objects.create(groom_name='A', bride_name='B')
        WeddingMembership.objects.create(user=u, wedding=w, role='owner')
        self.client.login(username='cache_user', password='password123')
        resp = self.client.get(reverse('core:dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertIn('no-store', resp.headers.get('Cache-Control', ''))
        self.assertEqual(resp.headers.get('Pragma'), 'no-cache')

    def test_pending_user_can_join_via_invite_code_and_guest_preserves_next(self):
        # Create an existing workspace + invite code
        owner = User.objects.create_user(username='inv_host', password='password123')
        AccountProfile.objects.create(user=owner, account_type='couple', project_quota=1, plan_status='active')
        w = Wedding.objects.create(groom_name='Bima', bride_name='Citra')
        WeddingMembership.objects.create(user=owner, wedding=w, role='owner')
        inv = WorkspaceInvitation.objects.create(wedding=w, role='co_owner', max_uses=1, created_by=owner)

        # 1. Guest opening /join/?code=XXXX redirects to /register/?next=... and shows preview
        r_guest = self.client.get(reverse('core:join_workspace') + f'?code={inv.code}', follow=True)
        self.assertEqual(r_guest.status_code, 200)
        self.assertContains(r_guest, 'Bima &amp; Citra')
        self.assertContains(r_guest, 'Co-Owner')

        # 2. Guest registers cleanly -> redirected to /join/?code=XXXX -> submits -> active free Co-Owner!
        r_reg = self.client.post(reverse('core:register'), {
            'username': 'invited_partner',
            'email': 'partner@example.com',
            'password': 'password123',
            'password_confirm': 'password123',
            'accept_terms': 'on',
            'next': reverse('core:join_workspace') + f'?code={inv.code}',
        })
        self.assertRedirects(r_reg, reverse('core:join_workspace') + f'?code={inv.code}')
        u_partner = User.objects.get(username='invited_partner')
        self.assertEqual(u_partner.profile.plan_status, 'pending')

        r_join = self.client.post(reverse('core:join_workspace'), {'invite_code': inv.code})
        self.assertRedirects(r_join, reverse('core:dashboard'))
        u_partner.profile.refresh_from_db()
        self.assertEqual(u_partner.profile.plan_status, 'active')
        self.assertTrue(WeddingMembership.objects.filter(user=u_partner, wedding=w, role='co_owner').exists())


@override_settings(SUMOPOD_API_KEY='', SUMOPOD_TEST_AMOUNT=0)
class CalendarAndPhaseRangeTests(TestCase):
    """Tests for TimelinePhase non-overlapping H-minus ranges and /calendar/ view."""

    def setUp(self):
        from datetime import timedelta
        from django.utils import timezone
        self.owner = User.objects.create_user(username='cal_owner', password='password123')
        AccountProfile.objects.create(user=self.owner, account_type='couple', project_quota=1, plan_status='active')
        self.wedding = Wedding.objects.create(
            groom_name='Fajar',
            bride_name='Laras',
            wedding_date=timezone.localdate() + timedelta(days=120),  # H-120 -> Fase 2 (180..91)
        )
        WeddingMembership.objects.create(user=self.owner, wedding=self.wedding, role='owner')
        self.client.login(username='cal_owner', password='password123')

    def test_calendar_page_detects_active_phase_and_respects_finance_privacy(self):
        from datetime import timedelta
        from django.utils import timezone
        from finances.models import BudgetCategory, BudgetItem
        from operations.models import TimelinePhase, TaskMilestone

        # Create a payment due date & a task deadline
        cat = BudgetCategory.objects.create(wedding=self.wedding, name='Venue', allocation_percentage=20)
        BudgetItem.objects.create(
            wedding=self.wedding,
            category=cat,
            name='DP Gedung Rahasia',
            actual_cost=25000000,
            due_date=timezone.localdate() + timedelta(days=5),
        )
        TaskMilestone.objects.create(
            wedding=self.wedding,
            phase='d180',
            title='Fitting Kebaya Final',
            due_date=timezone.localdate() + timedelta(days=7),
        )

        # 1. Owner sees active phase, task deadline, national holidays, and payment due date
        resp_owner = self.client.get(reverse('calendar'))
        self.assertEqual(resp_owner.status_code, 200)
        self.assertContains(resp_owner, 'H-180 s/d H-91')
        self.assertContains(resp_owner, 'DP Gedung Rahasia')
        self.assertContains(resp_owner, 'Fitting Kebaya Final')
        self.assertContains(resp_owner, 'Hari Kemerdekaan RI')
        self.assertEqual(TimelinePhase.objects.filter(wedding=self.wedding).count(), 5)

        # Dashboard Ringkasan shows today's active phase inside Hitung Mundur card
        resp_dash_in = self.client.get(reverse('core:dashboard'))
        self.assertContains(resp_dash_in, 'Fase 2: Vendor Utama &amp; Berkas')

        # When wedding date is outside all phase ranges (H-500), Dashboard falls back to pure countdown
        self.wedding.wedding_date = timezone.localdate() + timedelta(days=500)
        self.wedding.save(update_fields=['wedding_date'])
        resp_dash_out = self.client.get(reverse('core:dashboard'))
        self.assertContains(resp_dash_out, 'menuju hari pernikahan')
        self.wedding.wedding_date = timezone.localdate() + timedelta(days=120)
        self.wedding.save(update_fields=['wedding_date'])

        # 2. Crew sees phases & task deadlines, but NEVER sees financial payment due dates
        crew = User.objects.create_user(username='cal_crew', password='password123')
        AccountProfile.objects.create(user=crew, account_type='crew', project_quota=0, plan_status='active')
        WeddingMembership.objects.create(user=crew, wedding=self.wedding, role='crew')
        c_crew = Client()
        c_crew.login(username='cal_crew', password='password123')
        resp_crew = c_crew.get(reverse('calendar'))
        self.assertEqual(resp_crew.status_code, 200)
        self.assertContains(resp_crew, 'H-180 s/d H-91')
        self.assertContains(resp_crew, 'Fitting Kebaya Final')
        self.assertNotContains(resp_crew, 'DP Gedung Rahasia')

    def test_phase_range_overlap_validation_blocks_overlap_and_accepts_clean_custom(self):
        from operations.models import TimelinePhase

        # Trigger default 5-phase seed
        self.client.get(reverse('operations-checklist:checklist'))
        self.assertEqual(TimelinePhase.objects.filter(wedding=self.wedding).count(), 5)

        # 1. Adding a phase that overlaps existing H-180..H-91 is rejected
        self.client.post(reverse('operations-checklist:add_phase'), {
            'label': 'Fase Bentrok',
            'start_day_before': '150',
            'end_day_before': '100',
        })
        self.assertFalse(TimelinePhase.objects.filter(wedding=self.wedding, label='Fase Bentrok').exists())

        # 2. Adding a phase outside existing ranges (H-450..H-361) succeeds
        self.client.post(reverse('operations-checklist:add_phase'), {
            'label': 'Pra-Lamaran',
            'start_day_before': '450',
            'end_day_before': '361',
        })
        self.assertTrue(TimelinePhase.objects.filter(wedding=self.wedding, label='Pra-Lamaran').exists())

        # 3. Start from zero with overlapping custom phases is rejected & preserves existing phases
        self.client.post(reverse('operations-checklist:reset_or_apply_preset'), {
            'mode': 'start_from_zero',
            'custom_phase_labels': ['Tahap A', 'Tahap B'],
            'custom_phase_starts': ['180', '100'],
            'custom_phase_ends': ['90', '30'],  # 90..100 overlaps!
        })
        self.assertFalse(TimelinePhase.objects.filter(wedding=self.wedding, label='Tahap A').exists())
        self.assertTrue(TimelinePhase.objects.filter(wedding=self.wedding, label='Pra-Lamaran').exists())

        # 4. Start from zero with clean non-overlapping custom phases succeeds
        self.client.post(reverse('operations-checklist:reset_or_apply_preset'), {
            'mode': 'start_from_zero',
            'custom_phase_labels': ['Tahap 1', 'Tahap 2', 'Tahap 3'],
            'custom_phase_starts': ['120', '60', '14'],
            'custom_phase_ends': ['61', '15', '0'],
        })
        custom = list(TimelinePhase.objects.filter(wedding=self.wedding).order_by('sort_order'))
        self.assertEqual(len(custom), 3)
        self.assertEqual(custom[0].range_display, 'H-120 s/d H-61')
        self.assertEqual(custom[2].range_display, 'H-14 s/d Hari-H')


@override_settings(SUMOPOD_API_KEY='', SUMOPOD_TEST_AMOUNT=0)
class WeddingNotesPrivacyTests(TestCase):
    """Tests for /notes/ default-private owner notes, per-note sharing, global toggle, and Crew read-only."""

    def setUp(self):
        self.owner = User.objects.create_user(username='note_owner', password='password123')
        AccountProfile.objects.create(user=self.owner, account_type='couple', project_quota=1, plan_status='active')

        self.wo = User.objects.create_user(username='note_wo', password='password123')
        AccountProfile.objects.create(user=self.wo, account_type='wo_manager', project_quota=10, plan_status='active')

        self.crew = User.objects.create_user(username='note_crew', password='password123')
        AccountProfile.objects.create(user=self.crew, account_type='crew', project_quota=0, plan_status='active')

        self.wedding = Wedding.objects.create(groom_name='Raka', bride_name='Sinta', managed_by=self.wo)
        WeddingMembership.objects.create(user=self.owner, wedding=self.wedding, role='owner')
        WeddingMembership.objects.create(user=self.wo, wedding=self.wedding, role='wo_manager')
        WeddingMembership.objects.create(user=self.crew, wedding=self.wedding, role='crew')

    def test_notes_privacy_per_note_and_global_toggle_and_crew_readonly(self):
        import json
        from operations.models import WeddingNote

        c_owner = Client()
        c_owner.login(username='note_owner', password='password123')
        c_wo = Client()
        c_wo.login(username='note_wo', password='password123')
        c_crew = Client()
        c_crew.login(username='note_crew', password='password123')

        # 1. Owner creates a note -> PRIVATE by default
        r_create = c_owner.post(
            reverse('note_create'),
            data=json.dumps({'title': 'Diskusi Rahasia Keluarga', 'content': 'Anggaran pribadi'}),
            content_type='application/json',
        )
        self.assertEqual(r_create.status_code, 201)
        note1_id = r_create.json()['note']['id']
        self.assertFalse(WeddingNote.objects.get(pk=note1_id).is_shared_with_team)

        # 2. WO Manager & Crew CANNOT see the private note on /notes/ or mutate it
        self.assertNotContains(c_wo.get(reverse('notes')), 'Diskusi Rahasia Keluarga')
        self.assertNotContains(c_crew.get(reverse('notes')), 'Diskusi Rahasia Keluarga')
        self.assertEqual(
            c_wo.post(reverse('note_save', args=[note1_id]), data=json.dumps({'title': 'Hacked'}), content_type='application/json').status_code,
            404,
        )

        # 3. Owner shares note1 individually (per-note eye toggle) -> WO & Crew can now see it
        r_share = c_owner.post(
            reverse('note_save', args=[note1_id]),
            data=json.dumps({'is_shared_with_team': True}),
            content_type='application/json',
        )
        self.assertEqual(r_share.status_code, 200)
        self.assertContains(c_wo.get(reverse('notes')), 'Diskusi Rahasia Keluarga')
        self.assertContains(c_crew.get(reverse('notes')), 'Diskusi Rahasia Keluarga')

        # 4. Crew is strictly read-only (403 on create, save, delete, toggle-all)
        self.assertEqual(c_crew.post(reverse('note_create'), data='{}', content_type='application/json').status_code, 403)
        self.assertEqual(c_crew.post(reverse('note_save', args=[note1_id]), data='{"title":"x"}', content_type='application/json').status_code, 403)
        self.assertEqual(c_crew.post(reverse('note_delete', args=[note1_id])).status_code, 403)
        self.assertEqual(c_crew.post(reverse('notes_toggle_all_visibility')).status_code, 403)

        # 5. Owner creates a second private note -> hidden from WO until global toggle is turned ON
        r_create2 = c_owner.post(
            reverse('note_create'),
            data=json.dumps({'title': 'Catatan Privat Kedua', 'content': 'Detail internal'}),
            content_type='application/json',
        )
        self.assertEqual(r_create2.status_code, 201)
        self.assertNotContains(c_wo.get(reverse('notes')), 'Catatan Privat Kedua')

        # WO cannot toggle global visibility (403); Owner CAN
        self.assertEqual(c_wo.post(reverse('notes_toggle_all_visibility')).status_code, 403)
        r_toggle = c_owner.post(reverse('notes_toggle_all_visibility'))
        self.assertEqual(r_toggle.status_code, 200)
        self.assertTrue(r_toggle.json()['allow_wo_notes_access'])
        self.assertContains(c_wo.get(reverse('notes')), 'Catatan Privat Kedua')
        self.assertContains(c_crew.get(reverse('notes')), 'Catatan Privat Kedua')

        # 6. WO Manager creates a note -> automatically shared with team
        r_wo_note = c_wo.post(
            reverse('note_create'),
            data=json.dumps({'title': 'Notulensi TM Venue', 'category': 'tech_meeting'}),
            content_type='application/json',
        )
        self.assertEqual(r_wo_note.status_code, 201)
        self.assertTrue(r_wo_note.json()['note']['is_shared_with_team'])
        self.assertContains(c_owner.get(reverse('notes')), 'Notulensi TM Venue')


class InteractiveTutorialTests(TestCase):
    """End-to-end tests for Tur Praktik Rangkai (state, sample data, cleanup, HX-Trigger, role isolation)."""

    def setUp(self):
        from finances.models import BudgetCategory, BudgetItem, SavingsGoal
        from guests.models import Guest
        from vendors.models import VendorCandidate
        from operations.models import TaskMilestone

        self.owner = User.objects.create_user(username='tut_owner', password='password123')
        AccountProfile.objects.create(user=self.owner, account_type='couple', project_quota=1)
        self.wedding = Wedding.objects.create(groom_name='Bima', bride_name='Sari')
        self.membership = WeddingMembership.objects.create(
            user=self.owner, wedding=self.wedding, role='owner',
        )
        self.cat = BudgetCategory.objects.create(
            wedding=self.wedding, name='Venue & Gedung', allocation_percentage=30, sort_order=1,
        )
        SavingsGoal.objects.create(wedding=self.wedding, target_amount=0, monthly_deposit=0)

        # Real user records that MUST NEVER be touched by tutorial cleanup
        self.real_item = BudgetItem.objects.create(
            wedding=self.wedding, category=self.cat, name='Catering Asli', actual_cost=5000000,
        )
        self.real_guest = Guest.objects.create(
            wedding=self.wedding, name='Tamu Asli', relation_side='bride_family', pax_allocation=2,
        )
        self.real_vendor = VendorCandidate.objects.create(
            wedding=self.wedding, name='Vendor Asli', category='venue', price_estimate=20000000,
        )
        self.task = TaskMilestone.objects.create(
            wedding=self.wedding, title='Survey Venue', phase='d360', status='todo',
        )

        # Crew user in same workspace (limited permissions)
        self.crew = User.objects.create_user(username='tut_crew', password='password123')
        AccountProfile.objects.create(user=self.crew, account_type='crew', project_quota=1)
        WeddingMembership.objects.create(user=self.crew, wedding=self.wedding, role='crew')

        self.client = Client()
        self.client.login(username='tut_owner', password='password123')

    def test_first_run_banner_and_state_transitions(self):
        import json

        # Initially not_started -> welcome card is shown on dashboard
        r_dash = self.client.get(reverse('core:dashboard'))
        self.assertEqual(r_dash.status_code, 200)
        self.assertContains(r_dash, 'wp-tutorial-welcome-card')
        self.assertContains(r_dash, 'Mulai Tur Praktik')

        # Guide and Settings also expose Tur Praktik buttons
        self.assertContains(self.client.get(reverse('core:guide')), 'Mulai Tur Praktik')
        self.assertContains(self.client.get(reverse('core:settings')), 'Mulai Tur Praktik')

        # Start tutorial via state API
        r_start = self.client.post(
            reverse('core:tutorial_state'),
            data=json.dumps({'status': 'in_progress', 'step': 1, 'phase': 'impact', 'completed_mission': 'savings'}),
            content_type='application/json',
        )
        self.assertEqual(r_start.status_code, 200)
        tut = r_start.json()['tutorial']
        self.assertEqual(tut['status'], 'in_progress')
        self.assertEqual(tut['step'], 1)
        self.assertEqual(tut['phase'], 'impact')
        self.assertIn('savings', tut['completed_missions'])

        # Welcome card should no longer appear once started
        self.assertNotContains(self.client.get(reverse('core:dashboard')), 'wp-tutorial-welcome-card')

        # Dismiss / complete
        r_done = self.client.post(
            reverse('core:tutorial_state'),
            data=json.dumps({'status': 'completed'}),
            content_type='application/json',
        )
        self.assertEqual(r_done.json()['tutorial']['status'], 'completed')
        self.assertContains(self.client.get(reverse('core:settings')), 'Ulangi Tur Praktik')

    def test_sample_data_creation_and_surgical_cleanup(self):
        import json
        from finances.models import BudgetItem, SavingsDeposit, SavingsGoal
        from guests.models import Guest
        from vendors.models import VendorCandidate

        for mission in ('savings', 'budget', 'vendors', 'guests', 'tasks'):
            r = self.client.post(
                reverse('core:tutorial_sample'),
                data=json.dumps({'mission': mission}),
                content_type='application/json',
            )
            self.assertEqual(r.status_code, 200, f'Mission {mission} failed: {r.content}')
            self.assertTrue(r.json()['ok'])
            self.assertTrue(r.json()['tutorial']['has_sample_data'])

        self.wedding.refresh_from_db()
        self.assertEqual(int(self.wedding.total_budget), 150000000)
        self.assertEqual(SavingsDeposit.objects.filter(goal__wedding=self.wedding).count(), 1)
        self.assertEqual(BudgetItem.objects.filter(wedding=self.wedding).count(), 2)
        self.assertEqual(VendorCandidate.objects.filter(wedding=self.wedding).count(), 2)
        self.assertEqual(Guest.objects.filter(wedding=self.wedding).count(), 2)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, 'done')

        # Surgical cleanup deletes ONLY sample records and reverts sample task & budget
        # Also supports atomic finish_status='completed' in the same POST
        r_clean = self.client.post(
            reverse('core:tutorial_cleanup'),
            data=json.dumps({'finish_status': 'completed'}),
            content_type='application/json',
        )
        self.assertEqual(r_clean.status_code, 200)
        self.assertFalse(r_clean.json()['tutorial']['has_sample_data'])
        self.assertEqual(r_clean.json()['tutorial']['status'], 'completed')
        self.assertEqual(r_clean.json()['tutorial']['phase'], 'action')

        self.wedding.refresh_from_db()
        self.assertEqual(int(self.wedding.total_budget), 0)
        goal = SavingsGoal.objects.get(wedding=self.wedding)
        self.assertEqual(int(goal.target_amount), 0)
        self.assertEqual(SavingsDeposit.objects.filter(goal__wedding=self.wedding).count(), 0)
        # Real records remain untouched!
        self.assertEqual(list(BudgetItem.objects.filter(wedding=self.wedding).values_list('pk', flat=True)), [self.real_item.pk])
        self.assertEqual(list(VendorCandidate.objects.filter(wedding=self.wedding).values_list('pk', flat=True)), [self.real_vendor.pk])
        self.assertEqual(list(Guest.objects.filter(wedding=self.wedding).values_list('pk', flat=True)), [self.real_guest.pk])
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, 'todo')

    def test_crew_sample_data_respects_role_permissions(self):
        import json

        c_crew = Client()
        c_crew.login(username='tut_crew', password='password123')

        for forbidden_mission in ('savings', 'budget', 'vendors'):
            r = c_crew.post(
                reverse('core:tutorial_sample'),
                data=json.dumps({'mission': forbidden_mission}),
                content_type='application/json',
            )
            self.assertEqual(r.status_code, 400)
            self.assertFalse(r.json()['ok'])

        for allowed_mission in ('guests', 'tasks'):
            r = c_crew.post(
                reverse('core:tutorial_sample'),
                data=json.dumps({'mission': allowed_mission}),
                content_type='application/json',
            )
            self.assertEqual(r.status_code, 200)
            self.assertTrue(r.json()['ok'])

    def test_action_views_emit_tutorial_events(self):
        import json

        # 1. Redirecting view (add_guest) sets session pending event -> emitted on next HTMX GET
        r_post = self.client.post(reverse('guests:add'), {
            'name': 'Pak Joko',
            'relation_side': 'groom_family',
            'category': 'regular',
            'pax_allocation': 2,
            'rsvp_status': 'attending',
        })
        self.assertEqual(r_post.status_code, 302)
        self.assertEqual(self.client.session.get('tutorial_pending_event'), 'guest_saved')

        r_get = self.client.get(reverse('guests:list'), HTTP_HX_REQUEST='true')
        self.assertEqual(r_get.status_code, 200)
        hx_trigger = json.loads(r_get.headers.get('HX-Trigger', '{}'))
        self.assertEqual(hx_trigger.get('tutorialEvent'), {'action': 'guest_saved'})

        # 2. Direct HTMX 200 view (toggle_task_status) emits HX-Trigger immediately
        r_toggle = self.client.post(
            reverse('operations-checklist:toggle_task', args=[self.task.pk]),
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(r_toggle.status_code, 200)
        hx_trigger_task = json.loads(r_toggle.headers.get('HX-Trigger', '{}'))
        self.assertEqual(hx_trigger_task.get('tutorialEvent'), {'action': 'task_saved'})


class PreLaunchReadinessTests(TestCase):
    """Tests for OG image, env-driven pixels/WhatsApp CS, email-or-username login, and mobile QRIS guidance."""

    def setUp(self):
        self.user = User.objects.create_user(
            username='pengantin_ready',
            email='Ready.Couple@Example.com',
            password='Password123!',
        )
        AccountProfile.objects.create(
            user=self.user,
            account_type='couple',
            plan_status='pending',
        )

    def test_landing_has_og_image_and_conditional_pixels_and_whatsapp(self):
        with override_settings(
            META_PIXEL_ID='',
            GA4_MEASUREMENT_ID='',
            TIKTOK_PIXEL_ID='',
            SUPPORT_WHATSAPP_NUMBER='',
        ):
            r = self.client.get(reverse('core:landing'))
            self.assertEqual(r.status_code, 200)
            self.assertContains(r, 'property="og:image"')
            self.assertContains(r, 'og-rangkai.png')
            self.assertContains(r, 'name="twitter:image"')
            self.assertNotContains(r, 'fbevents.js')
            self.assertNotContains(r, 'googletagmanager.com/gtag/js')
            self.assertNotContains(r, 'analytics.tiktok.com')
            self.assertNotContains(r, 'Tanya via WhatsApp')

        with override_settings(
            META_PIXEL_ID='1234567890',
            GA4_MEASUREMENT_ID='G-TEST12345',
            TIKTOK_PIXEL_ID='TTPIXEL99',
            SUPPORT_WHATSAPP_NUMBER='6281234567890',
        ):
            r2 = self.client.get(reverse('core:landing'))
            self.assertEqual(r2.status_code, 200)
            self.assertContains(r2, "fbq('init', '1234567890')")
            self.assertContains(r2, 'G-TEST12345')
            self.assertContains(r2, "ttq.load('TTPIXEL99')")
            self.assertContains(r2, 'https://wa.me/6281234567890')
            self.assertContains(r2, 'Tanya via WhatsApp')

    def test_login_supports_email_and_username_and_register_blocks_duplicate_email(self):
        # Login with case-insensitive email
        resp_email = self.client.post(reverse('core:login'), {
            'username': 'ready.couple@example.com',
            'password': 'Password123!',
        })
        self.assertEqual(resp_email.status_code, 302)
        self.assertTrue(self.client.session.get('_auth_user_id'))

        self.client.logout()

        # Login with standard username still works
        resp_user = self.client.post(reverse('core:login'), {
            'username': 'pengantin_ready',
            'password': 'Password123!',
        })
        self.assertEqual(resp_user.status_code, 302)
        self.assertTrue(self.client.session.get('_auth_user_id'))

        self.client.logout()

        # Duplicate email rejected cleanly on registration
        resp_dup = self.client.post(reverse('core:register'), {
            'username': 'another_user',
            'email': 'ready.couple@example.com',
            'password': 'Password123!',
            'password_confirm': 'Password123!',
            'accept_terms': 'on',
        })
        self.assertEqual(resp_dup.status_code, 200)
        self.assertContains(resp_dup, 'Email ini sudah terdaftar')

    def test_registration_queues_conversion_event_and_checkout_pay_has_mobile_qris_tip(self):
        resp_reg = self.client.post(reverse('core:register'), {
            'username': 'new_ads_buyer',
            'email': 'new.buyer@example.com',
            'password': 'Password123!',
            'password_confirm': 'Password123!',
            'accept_terms': 'on',
        })
        self.assertEqual(resp_reg.status_code, 302)
        # Following redirect pops pending_track_events and renders CompleteRegistration
        resp_onb = self.client.get(reverse('core:onboarding'))
        self.assertContains(resp_onb, '"name": "CompleteRegistration"')

        # Second load should not re-fire CompleteRegistration
        resp_onb2 = self.client.get(reverse('core:onboarding'))
        self.assertContains(resp_onb2, 'var pending = [];')
        self.assertNotContains(resp_onb2, '"name": "CompleteRegistration"')

        # Pending QRIS checkout_pay renders mobile QRIS tip, AddPaymentInfo, and optional WA CS
        new_user = User.objects.get(username='new_ads_buyer')
        order = Order.objects.create(
            user=new_user,
            customer_email=new_user.email,
            plan_type='wedding_owner',
            amount=99000,
            payment_method='qris',
            status='pending',
            gateway_ref='pay_test_1',
            payment_link_url='https://checkout.pymnt.app/payment-links/test',
        )
        with override_settings(SUPPORT_WHATSAPP_NUMBER='6281234567890'):
            resp_pay = self.client.get(reverse('core:checkout_pay', kwargs={'order_code': order.order_code}))
            self.assertEqual(resp_pay.status_code, 200)
            self.assertContains(resp_pay, 'Buka dari HP yang sama?')
            self.assertContains(resp_pay, 'Upload dari Galeri')
            self.assertContains(resp_pay, 'AddPaymentInfo')
            self.assertContains(resp_pay, 'https://wa.me/6281234567890')


class ActivationCodeRedeemTests(TestCase):
    """End-to-end tests for ActivationCode generation, /redeem/, email-locking, and Platform Admin UI."""

    def setUp(self):
        from core.models import ActivationCode  # noqa: F401
        self.admin_user = User.objects.create_user(
            username='admin_codes',
            email='admin@rangkai.click',
            password='Password123!',
            is_staff=True,
            is_superuser=True,
        )
        AccountProfile.objects.create(
            user=self.admin_user,
            account_type='admin',
            project_quota=0,
            plan_status='active',
        )
        self.buyer = User.objects.create_user(
            username='clicky_buyer',
            email='buyer@clicky-user.com',
            password='Password123!',
        )
        AccountProfile.objects.create(
            user=self.buyer,
            account_type='couple',
            project_quota=0,
            plan_status='pending',
        )
        self.other_user = User.objects.create_user(
            username='other_buyer',
            email='other@example.com',
            password='Password123!',
        )
        AccountProfile.objects.create(
            user=self.other_user,
            account_type='couple',
            project_quota=0,
            plan_status='pending',
        )

    def test_admin_console_generate_update_and_revoke_codes(self):
        from core.models import ActivationCode

        self.client.login(username='admin_codes', password='Password123!')
        r_gen = self.client.post(reverse('core:admin_console'), {
            'action': 'generate_codes',
            'plan_type': 'wedding_owner',
            'channel': 'clicky',
            'quantity': 3,
            'amount': 99000,
            'note': 'Stok Clicky Batch 1',
        })
        self.assertRedirects(r_gen, f"{reverse('core:admin_console')}?tab=codes")
        codes = list(ActivationCode.objects.all())
        self.assertEqual(len(codes), 3)
        for c in codes:
            self.assertTrue(c.code.startswith('RNK-'))
            self.assertEqual(c.status, 'unused')
            self.assertEqual(c.channel, 'clicky')

        target = codes[0]
        r_upd = self.client.post(reverse('core:admin_console'), {
            'action': 'update_code',
            'code_id': target.pk,
            'locked_email': 'BUYER@Clicky-User.com',
            'note': 'Order Clicky #991',
        })
        self.assertRedirects(r_upd, f"{reverse('core:admin_console')}?tab=codes")
        target.refresh_from_db()
        self.assertEqual(target.locked_email, 'buyer@clicky-user.com')
        self.assertEqual(target.note, 'Order Clicky #991')

        r_rev = self.client.post(reverse('core:admin_console'), {
            'action': 'revoke_code',
            'code_id': codes[1].pk,
        })
        self.assertRedirects(r_rev, f"{reverse('core:admin_console')}?tab=codes")
        codes[1].refresh_from_db()
        self.assertEqual(codes[1].status, 'revoked')

        r_page = self.client.get(f"{reverse('core:admin_console')}?tab=codes")
        self.assertEqual(r_page.status_code, 200)
        self.assertContains(r_page, target.code)
        self.assertContains(r_page, 'Copy Pesan WA')

    def test_guest_preview_email_lock_and_couple_redemption_single_use(self):
        from core.models import ActivationCode

        ac = ActivationCode.objects.create(
            plan_type='wedding_owner',
            channel='clicky',
            amount=99000,
            locked_email='buyer@clicky-user.com',
        )

        # Guest sees preview + next-preserving register/login links
        r_guest = self.client.get(f"{reverse('core:redeem_code')}?code={ac.code}")
        self.assertEqual(r_guest.status_code, 200)
        self.assertContains(r_guest, ac.code)
        self.assertContains(r_guest, 'Paket Wedding Owner')
        self.assertContains(r_guest, 'Daftar Akun Baru')

        # Wrong email user is rejected and code stays unused
        self.client.login(username='other_buyer', password='Password123!')
        r_wrong = self.client.post(reverse('core:redeem_code'), {
            'code': ac.code,
            'groom_name': 'Budi',
            'bride_name': 'Sari',
        })
        self.assertEqual(r_wrong.status_code, 200)
        self.assertContains(r_wrong, 'dikunci untuk email pembeli yang berbeda')
        ac.refresh_from_db()
        self.assertEqual(ac.status, 'unused')

        # Preview API warns mismatch for wrong user
        r_prev_wrong = self.client.get(f"{reverse('core:redeem_code_preview')}?code={ac.code}")
        self.assertFalse(r_prev_wrong.json()['email_matches'])
        self.client.logout()

        # Matching buyer redeems successfully
        self.client.login(username='clicky_buyer', password='Password123!')
        r_prev_ok = self.client.get(f"{reverse('core:redeem_code_preview')}?code={ac.code}")
        self.assertTrue(r_prev_ok.json()['found'])
        self.assertTrue(r_prev_ok.json()['email_matches'])

        r_ok = self.client.post(reverse('core:redeem_code'), {
            'code': ac.code.lower(),
            'groom_name': 'Andi',
            'bride_name': 'Rina',
            'wedding_date': '2027-08-20',
        })
        self.assertRedirects(r_ok, reverse('core:dashboard'))

        ac.refresh_from_db()
        self.buyer.profile.refresh_from_db()
        self.assertEqual(ac.status, 'redeemed')
        self.assertEqual(ac.redeemed_by, self.buyer)
        self.assertIsNotNone(ac.order)
        self.assertEqual(ac.order.status, 'paid')
        self.assertEqual(ac.order.payment_method, 'clicky')
        self.assertEqual(self.buyer.profile.plan_status, 'active')
        self.assertTrue(WeddingMembership.objects.filter(user=self.buyer, role='owner').exists())

        # Second redemption attempt by another user fails
        self.client.logout()
        self.client.login(username='other_buyer', password='Password123!')
        r_reuse = self.client.post(reverse('core:redeem_code'), {
            'code': ac.code,
            'groom_name': 'Coba',
            'bride_name': 'Lagi',
        })
        self.assertEqual(r_reuse.status_code, 200)
        self.assertContains(r_reuse, 'sudah pernah digunakan')

    def test_wo_manager_redemption_and_join_box_smart_redirect(self):
        from core.models import ActivationCode

        wo_code = ActivationCode.objects.create(
            plan_type='wo_manager',
            channel='clicky',
            amount=299000,
        )
        self.client.login(username='other_buyer', password='Password123!')

        # Pasting RNK-... into /join/ redirects seamlessly to /redeem/?code=...
        r_join = self.client.post(reverse('core:join_workspace'), {'invite_code': wo_code.code})
        self.assertRedirects(r_join, f"{reverse('core:redeem_code')}?code={wo_code.code}")

        # Redeem WO Manager code
        r_wo = self.client.post(reverse('core:redeem_code'), {
            'code': wo_code.code,
            'organization_name': 'Surya Wedding Organizer',
        })
        self.assertRedirects(r_wo, reverse('core:wo_portal'))

        wo_code.refresh_from_db()
        self.other_user.profile.refresh_from_db()
        self.assertEqual(wo_code.status, 'redeemed')
        self.assertEqual(self.other_user.profile.plan_status, 'active')
        self.assertEqual(self.other_user.profile.account_type, 'wo_manager')
        self.assertEqual(self.other_user.profile.project_quota, 10)
        self.assertEqual(self.other_user.profile.organization_name, 'Surya Wedding Organizer')

    def test_register_and_login_with_redeem_next_shows_activation_preview(self):
        from urllib.parse import quote
        from core.models import ActivationCode

        ac = ActivationCode.objects.create(
            plan_type='wo_manager',
            channel='partner',
            amount=0,
        )
        next_param = quote(f"{reverse('core:redeem_code')}?code={ac.code}", safe='')

        # Guest clicking "Daftar Akun Baru & Klaim Kode" must NOT see workspace invite error
        r_reg = self.client.get(f"{reverse('core:register')}?next={next_param}")
        self.assertEqual(r_reg.status_code, 200)
        self.assertNotContains(r_reg, 'Kode undangan tidak ditemukan')
        self.assertContains(r_reg, ac.code)
        self.assertContains(r_reg, 'Paket WO Manager')

        # Same for Login page with ?next=/redeem/?code=...
        r_login = self.client.get(f"{reverse('core:login')}?next={next_param}")
        self.assertEqual(r_login.status_code, 200)
        self.assertNotContains(r_login, 'Kode undangan tidak ditemukan')
        self.assertContains(r_login, ac.code)

        # Direct /register/?code=RNK-... routes next to /redeem/?code=..., not /join/
        r_direct = self.client.get(f"{reverse('core:register')}?code={ac.code}")
        self.assertEqual(r_direct.status_code, 200)
        self.assertNotContains(r_direct, 'Kode undangan tidak ditemukan')
        self.assertContains(r_direct, f"/redeem/?code={ac.code}")


class WOWhitelabelAndFlowTests(TestCase):
    """End-to-end tests for Level-1 WO Whitelabel branding, invite flow, archive/quota, and Rundown PDF."""

    def setUp(self):
        self.wo_user = User.objects.create_user(
            username='wo_aurora',
            email='aurora@wo.id',
            password='Password123!',
        )
        self.wo_profile = AccountProfile.objects.create(
            user=self.wo_user,
            account_type='wo_manager',
            organization_name='Aurora Wedding Planner',
            project_quota=2,
            plan_status='active',
        )

    def _make_png_upload(self, filename='logo.png'):
        import io
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile

        img = Image.new('RGBA', (400, 200), (181, 72, 101, 255))
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        return SimpleUploadedFile(filename, buf.getvalue(), content_type='image/png')

    def test_wo_branding_upload_serve_and_propagation(self):
        from operations.models import RundownEvent, AssetCustodian
        from datetime import time

        self.client.login(username='wo_aurora', password='Password123!')

        # 1. Save WO branding with logo + rose accent
        resp = self.client.post(reverse('core:wo_update_branding'), {
            'organization_name': 'Aurora Bespoke WO',
            'brand_tagline': 'Wedding Planner · Bandung',
            'brand_contact': 'WA 0812-0000-1111 · @aurorawo',
            'brand_accent': 'rose',
            'brand_logo_file': self._make_png_upload(),
        })
        self.assertRedirects(resp, reverse('core:wo_portal'))

        self.wo_profile.refresh_from_db()
        self.assertEqual(self.wo_profile.organization_name, 'Aurora Bespoke WO')
        self.assertEqual(self.wo_profile.brand_accent, 'rose')
        self.assertTrue(self.wo_profile.has_brand_logo)

        # 2. Public logo endpoint serves PNG even to anonymous invited couples
        self.client.logout()
        logo_resp = self.client.get(reverse('core:brand_logo', args=[self.wo_profile.pk]))
        self.assertEqual(logo_resp.status_code, 200)
        self.assertEqual(logo_resp['Content-Type'], 'image/png')
        self.assertTrue(logo_resp.content.startswith(b'\x89PNG'))

        # 3. Create client project & verify branding inside workspace + Rundown print
        self.client.login(username='wo_aurora', password='Password123!')
        r_create = self.client.post(reverse('core:wo_create_project'), {
            'groom_name': 'Raka',
            'bride_name': 'Dina',
            'wedding_date': '2027-06-20',
            'budget_style': 'balanced',
        })
        self.assertRedirects(r_create, reverse('core:wo_portal'))
        wedding = Wedding.objects.get(groom_name='Raka', bride_name='Dina')

        self.client.get(reverse('core:switch_workspace', args=[wedding.pk]))
        dash = self.client.get(reverse('core:dashboard'))
        self.assertEqual(dash.status_code, 200)
        self.assertContains(dash, 'data-brand-accent="rose"')
        self.assertContains(dash, 'Aurora Bespoke WO')
        self.assertContains(dash, 'Powered by')

        # 4. Branded Print Rundown
        RundownEvent.objects.create(
            wedding=wedding,
            start_time=time(8, 0),
            end_time=time(9, 30),
            activity='Akad Nikah',
            location='Ballroom Utama',
            pic='WO Lead',
        )
        AssetCustodian.objects.create(
            wedding=wedding,
            name='Cincin & Mahar',
            asset_category='critical',
            pic_name='Budi (Kakak)',
            pic_contact='08123456789',
        )
        r_print = self.client.get(reverse('operations-hub:rundown_print'))
        self.assertEqual(r_print.status_code, 200)
        self.assertContains(r_print, 'Aurora Bespoke WO')
        self.assertContains(r_print, 'WA 0812-0000-1111 · @aurorawo')
        self.assertContains(r_print, '#b54865')
        self.assertContains(r_print, 'Akad Nikah')
        self.assertContains(r_print, 'Cincin &amp; Mahar')

        # 5. Invited couple flow: /join/?code=... -> /register/?next=... -> auto-branded -> joins free
        couple_inv = WorkspaceInvitation.objects.get(wedding=wedding, role='owner')
        self.client.logout()

        r_join_anon = self.client.get(f"{reverse('core:join_workspace')}?code={couple_inv.code}")
        self.assertEqual(r_join_anon.status_code, 302)
        self.assertIn('/register/?next=', r_join_anon['Location'])

        r_reg_page = self.client.get(r_join_anon['Location'])
        self.assertEqual(r_reg_page.status_code, 200)
        self.assertContains(r_reg_page, 'Aurora Bespoke WO')
        self.assertContains(r_reg_page, 'data-brand-accent="rose"')
        self.assertContains(r_reg_page, 'Raka &amp; Dina')

        # Submitting registration redirects directly to /join/?code=..., NOT /onboarding/
        r_reg_post = self.client.post(r_join_anon['Location'], {
            'username': 'raka_pengantin',
            'email': 'raka@example.com',
            'password': 'Password123!',
            'password_confirm': 'Password123!',
            'next': f'/join/?code={couple_inv.code}',
        })
        self.assertRedirects(r_reg_post, f'/join/?code={couple_inv.code}')

        # Joining workspace activates couple for free and inherits WO branding
        r_join_post = self.client.post(f'/join/?code={couple_inv.code}', {'invite_code': couple_inv.code})
        self.assertRedirects(r_join_post, reverse('core:dashboard'))
        r_couple_dash = self.client.get(reverse('core:dashboard'))
        self.assertContains(r_couple_dash, 'Aurora Bespoke WO')
        self.assertContains(r_couple_dash, 'data-brand-accent="rose"')

        # 6. hide_rangkai_branding=True hides Powered by Rangkai.click
        self.wo_profile.hide_rangkai_branding = True
        self.wo_profile.save(update_fields=['hide_rangkai_branding'])
        r_pro_dash = self.client.get(reverse('core:dashboard'))
        self.assertNotContains(r_pro_dash, 'Powered by')

    def test_wo_credit_per_project_archive_and_topup(self):
        from unittest.mock import patch

        self.client.login(username='wo_aurora', password='Password123!')

        # Create 2 projects (credit quota=2)
        for g, b in [('Andi', 'Siti'), ('Bima', 'Laras')]:
            self.client.post(reverse('core:wo_create_project'), {
                'groom_name': g, 'bride_name': b, 'budget_style': 'balanced',
            })
        self.assertEqual(Wedding.objects.filter(managed_by=self.wo_user, status='active').count(), 2)
        self.assertEqual(self.wo_profile.remaining_quota, 0)

        # 3rd project blocked because all 2 credits are used
        self.client.post(reverse('core:wo_create_project'), {
            'groom_name': 'Candra', 'bride_name': 'Maya', 'budget_style': 'balanced',
        })
        self.assertEqual(Wedding.objects.filter(managed_by=self.wo_user).count(), 2)

        # Archive 1st project -> puts project into Read-Only Mode, does NOT refund credit
        w1 = Wedding.objects.get(groom_name='Andi')
        w1_inv = WorkspaceInvitation.objects.get(wedding=w1, role='owner')
        r_arch = self.client.post(reverse('core:wo_toggle_project_status', args=[w1.pk]))
        self.assertRedirects(r_arch, reverse('core:wo_portal'))
        w1.refresh_from_db()
        self.assertEqual(w1.status, 'archived')
        self.assertEqual(self.wo_profile.remaining_quota, 0)
        self.assertFalse(self.wo_profile.can_create_wo_project)

        # Archived workspace: GET dashboard & Rundown print still work and show archive banner
        self.client.get(reverse('core:switch_workspace', args=[w1.pk]))
        r_dash_arch = self.client.get(reverse('core:dashboard'))
        self.assertEqual(r_dash_arch.status_code, 200)
        self.assertContains(r_dash_arch, 'Mode Arsip (Lihat Saja)')
        r_print_arch = self.client.get(reverse('operations-hub:rundown_print'))
        self.assertEqual(r_print_arch.status_code, 200)

        # Archived workspace: POST mutations blocked (HTMX -> 403, regular form -> redirect)
        from operations.models import TaskMilestone
        before_tasks = TaskMilestone.objects.filter(wedding=w1).count()
        r_htmx_block = self.client.post(
            reverse('operations-checklist:add_task'),
            {'title': 'Should Be Blocked', 'phase': 'd360', 'category': 'other', 'assignee': 'both'},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(r_htmx_block.status_code, 403)
        self.assertEqual(TaskMilestone.objects.filter(wedding=w1).count(), before_tasks)

        r_form_block = self.client.post(reverse('core:settings'), {'groom_name': 'Hacked', 'bride_name': 'Siti'})
        self.assertEqual(r_form_block.status_code, 302)
        w1.refresh_from_db()
        self.assertEqual(w1.groom_name, 'Andi')

        # Archived workspace: invite link no longer accepts new members
        from core.forms import resolve_invite_code
        _, _, _, inv_err = resolve_invite_code(w1_inv.code)
        self.assertIn('diarsipkan', inv_err)

        # Even after archiving w1, creating a brand-new 3rd project is STILL blocked (1 credit = 1 wedding)
        self.client.post(reverse('core:wo_create_project'), {
            'groom_name': 'Candra', 'bride_name': 'Maya', 'budget_style': 'balanced',
        })
        self.assertEqual(Wedding.objects.filter(managed_by=self.wo_user).count(), 2)

        # One-way archive: WO cannot reactivate an archived project themselves; Portal shows Contact Admin CTA
        r_wo_react = self.client.post(reverse('core:wo_toggle_project_status', args=[w1.pk]))
        self.assertRedirects(r_wo_react, reverse('core:wo_portal'))
        w1.refresh_from_db()
        self.assertEqual(w1.status, 'archived')
        r_portal = self.client.get(reverse('core:wo_portal'))
        self.assertContains(r_portal, 'Hubungi Admin untuk Mengaktifkan Kembali')
        self.assertContains(r_portal, 'Tidak sengaja menekan arsip?')

        # Platform Admin CAN reactivate an archived project if accidental
        adm = User.objects.create_superuser('arch_admin', 'arch@rangkai.click', 'AdminPass123!')
        AccountProfile.objects.create(user=adm, account_type='admin', project_quota=0, plan_status='active')
        c_adm = Client()
        c_adm.login(username='arch_admin', password='AdminPass123!')
        r_adm_react = c_adm.post(reverse('core:wo_toggle_project_status', args=[w1.pk]))
        self.assertRedirects(r_adm_react, reverse('core:wo_portal'))
        w1.refresh_from_db()
        self.assertEqual(w1.status, 'active')

        # WO cannot rename groom/bride in Settings, but CAN still update wedding_date (reschedule)
        from datetime import date, timedelta
        new_date = date.today() + timedelta(days=90)
        self.client.get(reverse('core:switch_workspace', args=[w1.pk]))
        self.client.post(reverse('core:settings'), {
            'groom_name': 'RenamedGroom',
            'bride_name': 'RenamedBride',
            'wedding_date': new_date.isoformat(),
        })
        w1.refresh_from_db()
        self.assertEqual(w1.groom_name, 'Andi')
        self.assertEqual(w1.bride_name, 'Siti')
        self.assertEqual(w1.wedding_date, new_date)

        # Auto-archive H+30: WO wedding past 30 days after wedding_date automatically enters Archived Read-Only
        w2 = Wedding.objects.get(groom_name='Bima')
        w2.wedding_date = date.today() - timedelta(days=31)
        w2.save(update_fields=['wedding_date'])
        self.client.get(reverse('core:wo_portal'))
        w2.refresh_from_db()
        self.assertEqual(w2.status, 'archived')

        # After Top-Up +1 credit (Rp 29.900), 3rd project now succeeds!
        with patch('core.services.sumopod.is_configured', return_value=False):
            self.client.post(reverse('core:wo_topup_checkout'), {'pack_key': 'slot_1'})
        self.wo_profile.refresh_from_db()
        self.assertEqual(self.wo_profile.remaining_quota, 1)
        self.client.post(reverse('core:wo_create_project'), {
            'groom_name': 'Candra', 'bride_name': 'Maya', 'budget_style': 'balanced',
        })
        self.assertEqual(Wedding.objects.filter(managed_by=self.wo_user).count(), 3)
        self.assertEqual(self.wo_profile.remaining_quota, 0)

    def test_admin_quota_adjust_and_wo_code_custom_quota(self):
        from core.models import ActivationCode

        admin_user = User.objects.create_superuser('admin_boss', 'admin@rangkai.click', 'AdminPass123!')
        AccountProfile.objects.create(user=admin_user, account_type='admin', project_quota=0, plan_status='active')

        self.client.login(username='admin_boss', password='AdminPass123!')

        # 1. Admin generates a WO Manager activation code with custom quota=2
        r_gen = self.client.post(reverse('core:admin_console'), {
            'action': 'generate_codes',
            'plan_type': 'wo_manager',
            'channel': 'partner',
            'quantity': '1',
            'amount': '0',
            'project_quota': '2',
            'note': 'Early Partner 2 Project',
        })
        self.assertRedirects(r_gen, f"{reverse('core:admin_console')}?tab=codes")
        ac = ActivationCode.objects.get(note='Early Partner 2 Project')
        self.assertEqual(ac.project_quota, 2)
        self.assertEqual(ac.effective_quota, 2)

        # Preview API exposes custom quota
        prev = self.client.get(f"{reverse('core:redeem_code_preview')}?code={ac.code}").json()
        self.assertTrue(prev['found'])
        self.assertEqual(prev['project_quota'], 2)
        self.assertIn('2 project aktif', prev['message'])

        # 2. A fresh WO redeems the code -> receives exact quota=2 (not default 10)
        new_wo = User.objects.create_user('wo_partner', 'partner@wo.id', 'Password123!')
        AccountProfile.objects.create(user=new_wo, account_type='couple', project_quota=0, plan_status='pending')
        self.client.logout()
        self.client.login(username='wo_partner', password='Password123!')

        r_redeem = self.client.post(reverse('core:redeem_code'), {
            'code': ac.code,
            'organization_name': 'Partner WO',
        })
        self.assertRedirects(r_redeem, reverse('core:wo_portal'))
        new_wo.profile.refresh_from_db()
        self.assertEqual(new_wo.profile.account_type, 'wo_manager')
        self.assertEqual(new_wo.profile.project_quota, 2)

        # 3. Admin freely adds (+1, +5) and subtracts (-1) quota via adjust_quota
        self.client.logout()
        self.client.login(username='admin_boss', password='AdminPass123!')

        self.client.post(reverse('core:admin_console'), {
            'action': 'adjust_quota', 'user_id': new_wo.pk, 'delta': '1',
        })
        new_wo.profile.refresh_from_db()
        self.assertEqual(new_wo.profile.project_quota, 3)

        self.client.post(reverse('core:admin_console'), {
            'action': 'adjust_quota', 'user_id': new_wo.pk, 'delta': '-2',
        })
        new_wo.profile.refresh_from_db()
        self.assertEqual(new_wo.profile.project_quota, 1)

        # Subtracting below 1 stays safely at 1 (never accidentally flips to 0 = Unlimited)
        self.client.post(reverse('core:admin_console'), {
            'action': 'adjust_quota', 'user_id': new_wo.pk, 'delta': '-1',
        })
        new_wo.profile.refresh_from_db()
        self.assertEqual(new_wo.profile.project_quota, 1)

        # 4. Bulk users: quota_set, quota_delta, and safe delete (protects admin)
        u_extra = User.objects.create_user('wo_extra', 'extra@wo.id', 'Password123!')
        AccountProfile.objects.create(user=u_extra, account_type='wo_manager', project_quota=2, plan_status='active')

        self.client.post(reverse('core:admin_console'), {
            'action': 'bulk_users', 'bulk_op': 'quota_set', 'quota_value': '4',
            'user_ids': [str(new_wo.pk), str(u_extra.pk)],
        })
        new_wo.profile.refresh_from_db()
        u_extra.profile.refresh_from_db()
        self.assertEqual(new_wo.profile.project_quota, 4)
        self.assertEqual(u_extra.profile.project_quota, 4)

        self.client.post(reverse('core:admin_console'), {
            'action': 'bulk_users', 'bulk_op': 'delete',
            'user_ids': [str(u_extra.pk), str(admin_user.pk)],
        })
        self.assertFalse(User.objects.filter(pk=u_extra.pk).exists())
        self.assertTrue(User.objects.filter(pk=admin_user.pk).exists())

        # 5. Bulk codes: set_quota, revoke, delete (protects redeemed code)
        c1 = ActivationCode.objects.create(plan_type='wo_manager', project_quota=2, channel='partner', amount=0)
        c2 = ActivationCode.objects.create(plan_type='wo_manager', project_quota=2, channel='partner', amount=0)
        self.client.post(reverse('core:admin_console'), {
            'action': 'bulk_codes', 'bulk_op': 'set_quota', 'quota_value': '5',
            'code_ids': [str(c1.pk), str(c2.pk)],
        })
        c1.refresh_from_db()
        c2.refresh_from_db()
        self.assertEqual(c1.project_quota, 5)
        self.assertEqual(c2.project_quota, 5)

        self.client.post(reverse('core:admin_console'), {
            'action': 'bulk_codes', 'bulk_op': 'delete',
            'code_ids': [str(c1.pk), str(c2.pk), str(ac.pk)],
        })
        self.assertFalse(ActivationCode.objects.filter(pk=c1.pk).exists())
        self.assertFalse(ActivationCode.objects.filter(pk=c2.pk).exists())
        # Redeemed code `ac` is preserved
        self.assertTrue(ActivationCode.objects.filter(pk=ac.pk).exists())

    def test_wo_slot_topup_order_and_idempotent_fulfillment(self):
        from unittest.mock import patch
        from core.models import Order
        from core.views import _fulfill_paid_order

        self.client.login(username='wo_aurora', password='Password123!')
        self.assertEqual(self.wo_profile.project_quota, 2)

        # Simulated dev mode top-up +5 slots (Rp 149.000)
        with patch('core.services.sumopod.is_configured', return_value=False):
            r1 = self.client.post(reverse('core:wo_topup_checkout'), {'pack_key': 'slot_5'})
        self.assertRedirects(r1, reverse('core:wo_portal'))

        self.wo_profile.refresh_from_db()
        self.assertEqual(self.wo_profile.project_quota, 7)

        order = Order.objects.get(user=self.wo_user, plan_type='wo_topup')
        self.assertEqual(int(order.amount), 149000)
        self.assertEqual(order.status, 'paid')

        # Re-calling _fulfill_paid_order is strictly idempotent (never double-credits slots)
        _fulfill_paid_order(order)
        self.wo_profile.refresh_from_db()
        self.assertEqual(self.wo_profile.project_quota, 7)

        # Top-up +1 slot (Rp 29.900)
        with patch('core.services.sumopod.is_configured', return_value=False):
            r2 = self.client.post(reverse('core:wo_topup_checkout'), {'pack_key': 'slot_1'})
        self.assertRedirects(r2, reverse('core:wo_portal'))
        self.wo_profile.refresh_from_db()
        self.assertEqual(self.wo_profile.project_quota, 8)

    def test_admin_outreach_crm_flow(self):
        from core.models import ActivationCode, OutreachLead

        admin_user = User.objects.create_superuser('outreach_adm', 'outreach@rangkai.click', 'AdminPass123!')
        AccountProfile.objects.create(user=admin_user, account_type='admin', project_quota=0, plan_status='active')
        self.client.login(username='outreach_adm', password='AdminPass123!')

        # 1. Add a manual WO lead via Admin Console
        r_add = self.client.post(reverse('core:admin_console'), {
            'action': 'outreach_add',
            'name': 'Seruni Planner',
            'city': 'Bandung',
            'phone': '0812-8899-7766',
            'source_platform': 'Instagram',
            'ig_handle': 'seruni.wedding',
            'notes': 'PIC: Ci Seruni',
        })
        self.assertRedirects(r_add, f"{reverse('core:admin_console')}?tab=outreach")
        lead = OutreachLead.objects.get(name='Seruni Planner')
        self.assertEqual(lead.phone, '+6281288997766')
        self.assertEqual(lead.wa_digits, '6281288997766')
        self.assertEqual(lead.ig_handle, '@seruni.wedding')

        # 2. AJAX quick-update marks sent and saves notes without reload
        r_upd = self.client.post(
            reverse('core:admin_outreach_update', args=[lead.pk]),
            data='{"mark_sent": true, "notes": "Tanya pricelist!"}',
            content_type='application/json',
        )
        self.assertEqual(r_upd.status_code, 200)
        self.assertTrue(r_upd.json()['ok'])
        lead.refresh_from_db()
        self.assertEqual(lead.status, 'sent')
        self.assertIsNotNone(lead.sent_at)
        self.assertEqual(lead.notes, 'Tanya pricelist!')

        # 3. 1-click generate free 2-project WO code linked to lead
        r_code = self.client.post(reverse('core:admin_console'), {
            'action': 'outreach_generate_code',
            'lead_id': lead.pk,
            'quota': '2',
        })
        self.assertRedirects(r_code, f"{reverse('core:admin_console')}?tab=outreach")
        lead.refresh_from_db()
        self.assertIsNotNone(lead.activation_code)
        self.assertEqual(lead.activation_code.plan_type, 'wo_manager')
        self.assertEqual(lead.activation_code.project_quota, 2)
        self.assertEqual(lead.status, 'replied')

        # 4. Outreach tab renders cleanly with lead data and 1-tab WA launcher
        r_page = self.client.get(f"{reverse('core:admin_console')}?tab=outreach")
        self.assertEqual(r_page.status_code, 200)
        self.assertContains(r_page, 'Outreach WO')
        self.assertContains(r_page, 'Seruni Planner')
        self.assertContains(r_page, lead.activation_code.code)
        self.assertContains(r_page, 'rangkai_wa_tab')

        # 5. When WO redeems the generated code, OutreachLead auto-syncs to 'activated'
        wo_new = User.objects.create_user('seruni_real', 'real@seruni.id', 'Pass1234!')
        AccountProfile.objects.create(user=wo_new, account_type='couple', project_quota=0, plan_status='pending')
        c_wo = Client()
        c_wo.login(username='seruni_real', password='Pass1234!')
        c_wo.post(reverse('core:redeem_code'), {
            'code': lead.activation_code.code,
            'organization_name': 'Seruni Planner',
        })
        lead.refresh_from_db()
        self.assertEqual(lead.status, 'activated')

    def test_pwa_endpoints_and_lightweight_head(self):
        """Verify manifest, service worker, offline fallback, and lightweight non-blocking head assets."""
        import json

        # 1. Manifest accessible to anonymous & unpaid users
        resp_m = self.client.get('/manifest.webmanifest')
        self.assertEqual(resp_m.status_code, 200)
        self.assertIn('application/manifest+json', resp_m['Content-Type'])
        data = json.loads(resp_m.content.decode('utf-8'))
        self.assertEqual(data['short_name'], 'Rangkai')
        self.assertEqual(data['display'], 'standalone')
        self.assertGreaterEqual(len(data['icons']), 3)

        # 2. Service worker served at root with no-cache & scope header
        resp_sw = self.client.get('/sw.js')
        self.assertEqual(resp_sw.status_code, 200)
        self.assertIn('javascript', resp_sw['Content-Type'])
        self.assertEqual(resp_sw['Service-Worker-Allowed'], '/')
        self.assertIn('no-cache', resp_sw['Cache-Control'])
        self.assertContains(resp_sw, 'HX-Request')

        # 3. Offline fallback page renders standalone HTML cleanly
        resp_off = self.client.get('/offline/')
        self.assertEqual(resp_off.status_code, 200)
        self.assertContains(resp_off, 'Koneksi Terputus')

        # 4. Unpaid authenticated user is NOT redirected away from PWA assets
        unpaid = User.objects.create_user('pwa_unpaid', 'pwa@example.com', 'Pass1234!')
        AccountProfile.objects.create(user=unpaid, account_type='couple', project_quota=0, plan_status='pending')
        c_unpaid = Client()
        c_unpaid.login(username='pwa_unpaid', password='Pass1234!')
        self.assertEqual(c_unpaid.get('/manifest.webmanifest').status_code, 200)
        self.assertEqual(c_unpaid.get('/sw.js').status_code, 200)
        self.assertEqual(c_unpaid.get('/offline/').status_code, 200)

        # 5. Landing page & authenticated page link manifest and omit removed blocking chart/driver CDNs
        resp_home = self.client.get('/')
        self.assertEqual(resp_home.status_code, 200)
        self.assertContains(resp_home, 'rel="manifest" href="/manifest.webmanifest"')
        self.assertNotContains(resp_home, 'gstatic.com/charts/loader.js')
        self.assertNotContains(resp_home, 'chart.umd.min.js')
        self.assertNotContains(resp_home, 'driver.css')

        # 6. Logged-out launch from installed PWA icon (/?source=pwa) routes cleanly to /login/
        resp_pwa_guest = self.client.get('/?source=pwa')
        self.assertRedirects(resp_pwa_guest, reverse('core:login'))

    def test_legal_consent_required_on_register_and_checkout(self):
        """Ensure explicit terms checkbox is enforced on /register/ & /checkout/, timestamped, and legal pages updated."""
        # 1. Register rejected without accept_terms
        r_fail = self.client.post(reverse('core:register'), {
            'username': 'no_consent_u',
            'email': 'noconsent@example.com',
            'password': 'Password123!',
            'password_confirm': 'Password123!',
        })
        self.assertEqual(r_fail.status_code, 200)
        self.assertContains(r_fail, 'Centang persetujuan')
        self.assertFalse(User.objects.filter(username='no_consent_u').exists())

        # 2. Register succeeds with accept_terms and stamps terms_accepted_at
        r_ok = self.client.post(reverse('core:register'), {
            'username': 'consent_u',
            'email': 'consent@example.com',
            'password': 'Password123!',
            'password_confirm': 'Password123!',
            'accept_terms': 'on',
        })
        self.assertRedirects(r_ok, reverse('core:onboarding'))
        u = User.objects.get(username='consent_u')
        self.assertIsNotNone(u.profile.terms_accepted_at)

        # 3. Checkout rejected without accept_terms
        r_co_fail = self.client.post(reverse('core:checkout'), {
            'plan_type': 'wedding_owner',
            'payment_method': 'qris',
            'groom_name': 'Rafi',
            'bride_name': 'Dina',
        })
        self.assertEqual(r_co_fail.status_code, 200)
        self.assertContains(r_co_fail, 'Centang persetujuan')
        self.assertEqual(Order.objects.filter(user=u).count(), 0)

        # 4. Updated legal pages include vendor directory disclaimer, support access boundary, & redeem code note
        self.assertContains(self.client.get(reverse('core:terms')), 'Direktori Vendor Pernikahan')
        self.assertContains(self.client.get(reverse('core:privacy_policy')), 'troubleshooting/support')
        self.assertContains(self.client.get(reverse('core:refund_policy')), 'Kode Aktivasi')






