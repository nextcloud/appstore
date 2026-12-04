"""
SPDX-FileCopyrightText: 2026 Nextcloud GmbH and Nextcloud contributors
SPDX-License-Identifier: AGPL-3.0-or-later
"""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class AppRegisterViewTest(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user("alice", "alice@example.com", "password")
        self.client.force_login(user)
        self.url = reverse("app-register")

    def test_without_app_id_leaves_certificate_empty(self):
        response = self.client.get(self.url)
        self.assertEqual(200, response.status_code)
        self.assertEqual("", response.context["form"]["certificate"].value() or "")
        self.assertFalse(response.context["certificate_load_error"])
        self.assertNotIn("app_id", response.context)

    @patch("nextcloudappstore.core.views.fetch_app_certificate")
    def test_with_app_id_prefills_certificate(self, fetch):
        pem = "-----BEGIN CERTIFICATE-----\nABC\n-----END CERTIFICATE-----"
        fetch.return_value = pem
        response = self.client.get(self.url, {"app_id": "news"})
        self.assertEqual(200, response.status_code)
        self.assertEqual(pem, response.context["form"]["certificate"].value())
        self.assertEqual("news", response.context["app_id"])
        self.assertFalse(response.context["certificate_load_error"])
        fetch.assert_called_once()

    @patch("nextcloudappstore.core.views.fetch_app_certificate")
    def test_with_app_id_shows_error_when_missing(self, fetch):
        fetch.return_value = None
        response = self.client.get(self.url, {"app_id": "news"})
        self.assertEqual(200, response.status_code)
        self.assertTrue(response.context["certificate_load_error"])
        self.assertEqual("", response.context["form"]["certificate"].value() or "")

    @patch("nextcloudappstore.core.views.fetch_app_certificate")
    def test_invalid_app_id_is_ignored(self, fetch):
        response = self.client.get(self.url, {"app_id": "Invalid-Id"})
        self.assertEqual(200, response.status_code)
        fetch.assert_not_called()
        self.assertFalse(response.context["certificate_load_error"])
        self.assertNotIn("app_id", response.context)
