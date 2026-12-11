"""
SPDX-FileCopyrightText: 2026 Nextcloud GmbH and Nextcloud contributors
SPDX-License-Identifier: AGPL-3.0-or-later
"""

from allauth.account.models import EmailAddress
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class AppSubmitViewTest(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("alice", "alice@example.com", "password")
        self.client.force_login(self.user)
        self.url = reverse("app-submit")

    def test_form_disabled_without_verified_email(self):
        response = self.client.get(self.url)
        self.assertEqual(200, response.status_code)
        self.assertFalse(response.context["email_verified"])
        self.assertContains(response, "<fieldset disabled>")

    def test_form_enabled_with_verified_email(self):
        EmailAddress.objects.create(user=self.user, email=self.user.email, primary=True, verified=True)
        response = self.client.get(self.url)
        self.assertEqual(200, response.status_code)
        self.assertTrue(response.context["email_verified"])
        self.assertNotContains(response, "<fieldset disabled>")
