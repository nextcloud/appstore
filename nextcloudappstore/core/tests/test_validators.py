"""
SPDX-FileCopyrightText: 2026 Nextcloud GmbH and Nextcloud contributors
SPDX-License-Identifier: AGPL-3.0-or-later
"""

from django.test import SimpleTestCase

from nextcloudappstore.core.validators import is_valid_app_id


class IsValidAppIdTest(SimpleTestCase):
    def test_valid(self):
        for app_id in ("news", "my_app2", "a" * 32):
            self.assertTrue(is_valid_app_id(app_id), app_id)

    def test_invalid(self):
        for app_id in ("", "a" * 33, "News", "../x", "app_", "1app", "news\n"):
            self.assertFalse(is_valid_app_id(app_id), repr(app_id))
