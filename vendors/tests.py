from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from core.models import AccountProfile, Wedding, WeddingMembership
from vendors.models import DirectoryClaimRequest, DirectoryVendor, VendorCandidate


class VendorWeightedScoreTests(TestCase):
    def setUp(self):
        self.wedding = Wedding.objects.create(
            groom_name='Budi',
            bride_name='Ani',
            total_budget=100000000
        )

    def test_weighted_score_is_integer(self):
        vendor = VendorCandidate.objects.create(
            wedding=self.wedding,
            name='Luxury Catering',
            category='catering',
            score_price=4,
            score_quality=5,
            score_facility=4,
            score_reputation=4,
            weight_price=35,
            weight_quality=30,
            weight_facility=20,
            weight_reputation=15,
        )
        # raw calculation:
        # (4/5 * 35) + (5/5 * 30) + (4/5 * 20) + (4/5 * 15)
        # = 28 + 30 + 16 + 12 = 86
        self.assertIsInstance(vendor.weighted_total_score, int)
        self.assertEqual(vendor.weighted_total_score, 86)
        self.assertEqual(vendor.weighted_total_score_db, 86)


@override_settings(STORAGES={
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
})
class DirectoryVendorIntegrationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='couple1', password='Password123!')
        AccountProfile.objects.update_or_create(
            user=self.user,
            defaults={'account_type': 'couple', 'plan_status': 'active'},
        )
        self.wedding = Wedding.objects.create(
            groom_name='Andi',
            bride_name='Sari',
            total_budget=150000000,
        )
        WeddingMembership.objects.create(wedding=self.wedding, user=self.user, role='owner')

        self.dv_venue = DirectoryVendor.objects.create(
            city_slug='bandung',
            city_name='Bandung',
            name='Bumi Samami Garden',
            slug='bandung-bumi-samami-garden',
            category='venue',
            subsegment='Outdoor / Villa & Taman',
            rating=4.8,
            review_count=320,
            phone='0812-3456-7890',
            wa_digits='6281234567890',
            instagram_handle='bumisamami',
            instagram_url='https://instagram.com/bumisamami',
            address='Jl. Terusan Cigadung, Bandung',
            is_featured=True,
            rank_order=1,
        )
        self.dv_wo = DirectoryVendor.objects.create(
            city_slug='bandung',
            city_name='Bandung',
            name='Rival WO Bandung',
            slug='bandung-rival-wo-bandung',
            category='wo_package',
            subsegment='Wedding Organizer',
            phone='0813-9999-8888',
            wa_digits='6281399998888',
            rank_order=2,
        )

    def test_public_directory_seo_and_freemium_masking(self):
        # Anonymous visitor: HTTP 200, contacts masked, SEO structured data present
        r_home = self.client.get(reverse('public_directory_home'))
        self.assertEqual(r_home.status_code, 200)
        self.assertContains(r_home, 'Bandung')

        r_city = self.client.get(reverse('public_directory_city', kwargs={'city_slug': 'bandung'}))
        self.assertEqual(r_city.status_code, 200)
        self.assertContains(r_city, 'Bumi Samami Garden')
        self.assertContains(r_city, '0812-••••-90')
        self.assertNotContains(r_city, 'https://wa.me/6281234567890')

        r_cat = self.client.get(reverse('public_directory_category', kwargs={'city_slug': 'bandung', 'category_slug': 'venue'}))
        self.assertEqual(r_cat.status_code, 200)
        self.assertContains(r_cat, 'Bumi Samami Garden')
        self.assertNotContains(r_cat, 'Rival WO Bandung')

        # Sitemap & robots
        r_sm = self.client.get(reverse('sitemap_xml'))
        self.assertEqual(r_sm.status_code, 200)
        self.assertContains(r_sm, '/direktori/bandung/venue/')
        r_rb = self.client.get(reverse('robots_txt'))
        self.assertEqual(r_rb.status_code, 200)
        self.assertContains(r_rb, 'Sitemap:')

    def test_authenticated_shortlist_and_claim_flow(self):
        self.client.login(username='couple1', password='Password123!')

        # Public page unlocks 1-click WA & Shortlist for logged-in user
        r_city = self.client.get(reverse('public_directory_city', kwargs={'city_slug': 'bandung'}))
        self.assertContains(r_city, 'https://wa.me/6281234567890')

        # Inside-app HTMX picker shows both venue & WO for independent couple
        r_pick = self.client.get(reverse('vendors:directory_picker'))
        self.assertEqual(r_pick.status_code, 200)
        self.assertContains(r_pick, 'Bumi Samami Garden')
        self.assertContains(r_pick, 'Rival WO Bandung')

        # 1-click shortlist is idempotent
        r_add = self.client.post(
            reverse('vendors:directory_shortlist', kwargs={'pk': self.dv_venue.pk}),
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(r_add.status_code, 200)
        self.assertEqual(VendorCandidate.objects.filter(wedding=self.wedding, directory_vendor=self.dv_venue).count(), 1)
        self.client.post(reverse('vendors:directory_shortlist', kwargs={'pk': self.dv_venue.pk}))
        self.assertEqual(VendorCandidate.objects.filter(wedding=self.wedding, directory_vendor=self.dv_venue).count(), 1)

        # Public claim submission creates DirectoryClaimRequest
        r_claim = self.client.post(reverse('public_directory_claim'), {
            'vendor_id': self.dv_venue.pk,
            'vendor_name': self.dv_venue.name,
            'request_type': 'claim',
            'requester_name': 'Owner Samami',
            'requester_phone': '081234567890',
            'message': 'Update paket 2026',
        })
        self.assertEqual(r_claim.status_code, 302)
        self.assertEqual(DirectoryClaimRequest.objects.filter(vendor=self.dv_venue).count(), 1)

    def test_wo_managed_client_cannot_see_rival_wo_in_directory(self):
        wo_user = User.objects.create_user(username='wo_agency', password='Password123!')
        AccountProfile.objects.update_or_create(
            user=wo_user,
            defaults={'account_type': 'wo_manager', 'plan_status': 'active', 'organization_name': 'Agency X'},
        )
        self.wedding.managed_by = wo_user
        self.wedding.save(update_fields=['managed_by'])

        self.client.login(username='couple1', password='Password123!')
        r_pick = self.client.get(reverse('vendors:directory_picker'))
        self.assertEqual(r_pick.status_code, 200)
        self.assertContains(r_pick, 'Bumi Samami Garden')
        self.assertNotContains(r_pick, 'Rival WO Bandung')

        r_block = self.client.post(reverse('vendors:directory_shortlist', kwargs={'pk': self.dv_wo.pk}))
        self.assertEqual(r_block.status_code, 404)

    def test_dedicated_directory_explore_split_pane_and_json_shortlist(self):
        self.dv_venue.latitude = -6.8851
        self.dv_venue.longitude = 107.6242
        self.dv_venue.save(update_fields=['latitude', 'longitude'])

        self.client.login(username='couple1', password='Password123!')

        # Full page render includes sidebar link, search rows & maps embed payload
        r_full = self.client.get(reverse('vendors:directory_explore'))
        self.assertEqual(r_full.status_code, 200)
        self.assertContains(r_full, 'Direktori Vendor')
        self.assertContains(r_full, 'Bumi Samami Garden')
        self.assertContains(r_full, 'll=-6.885100,107.624200')
        self.assertContains(r_full, 'output=embed')

        # HTMX filtered partial swap
        r_htmx = self.client.get(
            reverse('vendors:directory_explore') + '?city=bandung&category=venue&wa=1',
            HTTP_HX_REQUEST='true',
            HTTP_HX_TARGET='dir-results-shell',
        )
        self.assertEqual(r_htmx.status_code, 200)
        self.assertContains(r_htmx, 'Bumi Samami Garden')
        self.assertNotContains(r_htmx, 'Rival WO Bandung')

        # JSON 1-click shortlist from split-pane
        r_json = self.client.post(
            reverse('vendors:directory_shortlist', kwargs={'pk': self.dv_venue.pk}),
            HTTP_ACCEPT='application/json',
        )
        self.assertEqual(r_json.status_code, 200)
        payload = r_json.json()
        self.assertTrue(payload['ok'])
        self.assertTrue(payload['created'])
        self.assertEqual(payload['shortlist_count'], 1)

        # WO-managed couple cannot see rival WO on /vendors/explore/ either
        wo_user = User.objects.create_user(username='wo_agency_2', password='Password123!')
        AccountProfile.objects.update_or_create(
            user=wo_user,
            defaults={'account_type': 'wo_manager', 'plan_status': 'active', 'organization_name': 'Agency Y'},
        )
        self.wedding.managed_by = wo_user
        self.wedding.save(update_fields=['managed_by'])

        r_wo_explore = self.client.get(reverse('vendors:directory_explore'))
        self.assertEqual(r_wo_explore.status_code, 200)
        self.assertContains(r_wo_explore, 'Bumi Samami Garden')
        self.assertNotContains(r_wo_explore, 'Rival WO Bandung')

