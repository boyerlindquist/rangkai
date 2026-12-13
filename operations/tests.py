from django.test import TestCase
from django.contrib.auth.models import User
from django.urls import reverse

from core.models import Wedding, WeddingMembership
from operations.models import TimelinePhase, TaskMilestone


class ChecklistCustomPhasesTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='testbride', password='password123')
        self.wedding = Wedding.objects.create(
            groom_name='Budi',
            bride_name='Siti',
            total_budget=100_000_000,
        )
        WeddingMembership.objects.create(user=self.user, wedding=self.wedding, role='owner')
        self.client.force_login(self.user)

    def test_safe_delete_phase_moves_tasks_to_target_phase(self):
        # Load checklist to initialize default phases
        resp = self.client.get(reverse('operations-checklist:checklist'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(TimelinePhase.objects.filter(wedding=self.wedding).count(), 5)

        # Create 2 tasks in d360
        TaskMilestone.objects.create(wedding=self.wedding, phase='d360', title='Task A')
        TaskMilestone.objects.create(wedding=self.wedding, phase='d360', title='Task B')

        # Safe delete d360 and move tasks to d180
        del_resp = self.client.post(
            reverse('operations-checklist:delete_phase', args=['d360']),
            {'task_action': 'move', 'target_phase_key': 'd180'},
        )
        self.assertEqual(del_resp.status_code, 302)
        self.assertFalse(TimelinePhase.objects.filter(wedding=self.wedding, key='d360').exists())
        self.assertEqual(TaskMilestone.objects.filter(wedding=self.wedding, phase='d180').count(), 2)

    def test_start_from_zero_and_add_from_guide(self):
        TaskMilestone.objects.create(wedding=self.wedding, phase='d360', title='Old Task')
        resp = self.client.post(
            reverse('operations-checklist:reset_or_apply_preset'),
            {
                'mode': 'start_from_zero',
                'custom_phase_labels': ['Bulan 1: Lamaran & Budget', 'Bulan 2: Vendor & KUA'],
            },
        )
        self.assertEqual(resp.status_code, 302)
        phases = list(TimelinePhase.objects.filter(wedding=self.wedding).order_by('sort_order'))
        self.assertEqual(len(phases), 2)
        self.assertEqual(phases[0].label, 'Bulan 1: Lamaran & Budget')
        self.assertEqual(TaskMilestone.objects.filter(wedding=self.wedding).count(), 0)

        # Add a task from Smart Task Guide into the first custom phase via HTMX
        guide_resp = self.client.post(
            reverse('operations-checklist:add_guide_task'),
            {'topic_key': 'foundation', 'item_idx': '0', 'phase': phases[0].key},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(guide_resp.status_code, 200)
        self.assertEqual(TaskMilestone.objects.filter(wedding=self.wedding, phase=phases[0].key).count(), 1)


class ChecklistReorderTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='reorderbride', password='password123')
        self.wedding = Wedding.objects.create(
            groom_name='Andi',
            bride_name='Rina',
            total_budget=150_000_000,
        )
        WeddingMembership.objects.create(user=self.user, wedding=self.wedding, role='owner')
        self.client.force_login(self.user)

        self.t1 = TaskMilestone.objects.create(wedding=self.wedding, phase='d360', title='Pertama', sort_order=1)
        self.t2 = TaskMilestone.objects.create(wedding=self.wedding, phase='d360', title='Kedua', sort_order=2)
        self.t3 = TaskMilestone.objects.create(wedding=self.wedding, phase='d360', title='Ketiga', sort_order=3)
        self.other_phase_task = TaskMilestone.objects.create(wedding=self.wedding, phase='d180', title='Fase Lain', sort_order=1)

    def test_reorder_persists_across_requests_and_scopes_to_wedding_and_phase(self):
        other_wedding = Wedding.objects.create(groom_name='X', bride_name='Y', total_budget=50_000_000)
        foreign_task = TaskMilestone.objects.create(wedding=other_wedding, phase='d360', title='Foreign', sort_order=10)

        resp = self.client.post(
            reverse('operations-checklist:reorder_tasks'),
            data={
                'phase': 'd360',
                'ordered_ids': [self.t3.pk, self.t1.pk, foreign_task.pk, self.other_phase_task.pk],
            },
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body['ok'])
        # t2 was omitted (simulating concurrent add) -> preserved cleanly at the end
        self.assertEqual(body['ordered_ids'], [self.t3.pk, self.t1.pk, self.t2.pk])

        ordered_titles = list(
            TaskMilestone.objects.filter(wedding=self.wedding, phase='d360').values_list('title', flat=True)
        )
        self.assertEqual(ordered_titles, ['Ketiga', 'Pertama', 'Kedua'])

        # Foreign task & other phase task remain untouched
        foreign_task.refresh_from_db()
        self.other_phase_task.refresh_from_db()
        self.assertEqual(foreign_task.sort_order, 10)
        self.assertEqual(self.other_phase_task.sort_order, 1)

        # Rendered checklist page reflects exact saved order
        page = self.client.get(reverse('operations-checklist:checklist'))
        html = page.content.decode('utf-8')
        self.assertLess(html.index('Ketiga'), html.index('Pertama'))
        self.assertLess(html.index('Pertama'), html.index('Kedua'))

    def test_new_custom_task_appends_after_reordered_tasks(self):
        resp = self.client.post(
            reverse('operations-checklist:add_task'),
            {
                'title': 'Tugas Baru Keempat',
                'phase': 'd360',
                'category': 'other',
                'assignee': 'both',
            },
        )
        self.assertEqual(resp.status_code, 302)
        new_task = TaskMilestone.objects.get(wedding=self.wedding, title='Tugas Baru Keempat')
        self.assertEqual(new_task.sort_order, 4)

    def test_crew_cannot_reorder_tasks(self):
        crew = User.objects.create_user(username='crewuser', password='password123')
        WeddingMembership.objects.create(user=crew, wedding=self.wedding, role='crew')
        self.client.force_login(crew)

        resp = self.client.post(
            reverse('operations-checklist:reorder_tasks'),
            data={'phase': 'd360', 'ordered_ids': [self.t3.pk, self.t2.pk, self.t1.pk]},
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 403)
