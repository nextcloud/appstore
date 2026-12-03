"""
SPDX-FileCopyrightText: 2026 Nextcloud GmbH and Nextcloud contributors
SPDX-License-Identifier: AGPL-3.0-or-later
"""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from nextcloudappstore.core.models import App


class IntegrationViewTest(TestCase):
    fixtures = ["categories.json"]

    def setUp(self):
        self.owner = get_user_model().objects.create_user(username="owner", password="owner", email="o@example.com")
        self.admin = get_user_model().objects.create_superuser(username="admin", password="admin", email="a@e.com")
        # An id that is not the slug of the name, as for integrations renamed or registered under another name.
        self.app = App.objects.create(id="connector", owner=self.owner, is_integration=True, approved=False)
        self.app.set_current_language("en")
        self.app.name = "Exchange Connector"
        self.app.summary = "Summary"
        self.app.description = "Description"
        self.app.save()

    def post(self, user, view, kwargs=None, **data):
        self.client.force_login(user)
        form = {
            "name": "Exchange Connector",
            "summary": "Summary",
            "description": "Description",
            "screenshot": "",
            "screenshot_thumbnail": "",
            **data,
        }
        return self.client.post(reverse(view, kwargs=kwargs), form)

    def test_approving_approves_the_integration_of_the_url(self):
        response = self.post(self.admin, "user:account-integration-moderate", {"pk": "connector"}, approve="")
        self.assertEqual(302, response.status_code)
        self.app.refresh_from_db()
        self.assertTrue(self.app.approved)
        self.assertEqual(["connector"], list(App.objects.values_list("id", flat=True)))

    def test_rejecting_deletes_the_integration_of_the_url(self):
        response = self.post(self.admin, "user:account-integration-moderate", {"pk": "connector"}, reject="")
        self.assertEqual(302, response.status_code)
        self.assertFalse(App.objects.exists())

    def test_renaming_keeps_the_same_integration(self):
        App.objects.filter(id="connector").update(approved=True)
        response = self.post(self.owner, "user:account-integration", {"pk": "connector"}, name="New Name")
        self.assertEqual(302, response.status_code)
        self.app.refresh_from_db()
        self.assertEqual("New Name", self.app.name)
        self.assertEqual(["connector"], list(App.objects.values_list("id", flat=True)))

    def test_a_new_integration_gets_the_id_from_its_name(self):
        response = self.post(self.owner, "integration-scaffold", name="Calendar Bridge")
        self.assertEqual(302, response.status_code)
        self.assertTrue(App.objects.get(id="calendar_bridge").is_integration)
