"""
SPDX-FileCopyrightText: 2026 Nextcloud GmbH and Nextcloud contributors
SPDX-License-Identifier: AGPL-3.0-or-later
"""

import json
import os
import tempfile
from io import StringIO
from unittest.mock import Mock, patch

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from nextcloudappstore.core import enterprise
from nextcloudappstore.core.enterprise import subscription_key_digest
from nextcloudappstore.core.files import replace_file


class SubscriptionKeyCheckTest(TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = os.path.join(directory.name, "subscription-keys.json")
        settings = override_settings(
            ENABLE_ENTERPRISE_ONLY_APPS=True,
            ENTERPRISE_SUBSCRIPTION_KEYS_FILE=self.path,
            ENTERPRISE_KEY_VALIDATION_API_KEY="secret-of-the-store",
        )
        settings.enable()
        self.addCleanup(settings.disable)
        reset = patch.object(enterprise, "_synced_keys", (None, frozenset()))
        reset.start()
        self.addCleanup(reset.stop)
        self.url = reverse("api:v1:subscription-key-check")

    def write(self, content):
        # Each write gets a later file time, as syncs minutes apart do, so the check always sees the change.
        self.mtime = getattr(self, "mtime", 1_800_000_000) + 1
        replace_file(self.path, content.encode(), self.mtime)

    def sync(self, *keys):
        self.write(json.dumps([subscription_key_digest(key) for key in keys]))

    def check(self, key=None):
        headers = {} if key is None else {"HTTP_X_NC_SUBSCRIPTION_KEY": key}
        return self.client.get(self.url, **headers).status_code

    def test_accepts_a_synced_key_without_using_the_database(self):
        self.sync("subscription-key-1", "subscription-key-2")
        with self.assertNumQueries(0):
            self.assertEqual(204, self.check("subscription-key-2"))

    @override_settings(ENTERPRISE_SUBSCRIPTION_KEYS_ENDPOINT="https://keys.example.com/api/query/subscriptionkeys")
    def test_accepts_a_key_whose_digest_the_key_service_sent(self):
        # hash_hmac("sha256", "subscription-key-1", "secret-of-the-store") in PHP
        answer = Mock(status_code=200)
        answer.json.return_value = ["fe231c1c49043794514a04a6df34314ba1f2becda45d36f7a2e9537dc78a0aaa"]
        with patch(
            "nextcloudappstore.core.management.commands.syncsubscriptionkeys.requests.post", return_value=answer
        ):
            call_command("syncsubscriptionkeys", stdout=StringIO())
        self.assertEqual(204, self.check("subscription-key-1"))
        self.assertEqual(403, self.check("subscription-key-2"))

    def test_refuses_an_unknown_or_missing_key(self):
        self.sync("subscription-key-1")
        with self.assertNoLogs("django.request", "WARNING"):
            self.assertEqual(403, self.check("subscription-key-3"))
            self.assertEqual(403, self.check(""))
            self.assertEqual(403, self.check())

    def test_refuses_every_key_while_enterprise_only_apps_are_off(self):
        self.sync("subscription-key-1")
        with override_settings(ENABLE_ENTERPRISE_ONLY_APPS=False):
            self.assertEqual(403, self.check("subscription-key-1"))

    def test_reads_the_file_again_after_a_sync_replaced_it(self):
        self.sync("subscription-key-1")
        self.assertEqual(204, self.check("subscription-key-1"))
        self.sync("subscription-key-2")
        self.assertEqual(403, self.check("subscription-key-1"))
        self.assertEqual(204, self.check("subscription-key-2"))

    def test_reads_the_file_only_after_a_sync_replaced_it(self):
        self.sync("subscription-key-1")
        with patch("nextcloudappstore.core.enterprise.json.load", wraps=json.load) as load:
            self.assertEqual(204, self.check("subscription-key-1"))
            self.assertEqual(403, self.check("subscription-key-2"))
            self.assertEqual(1, load.call_count)
            self.sync("subscription-key-2")
            self.assertEqual(204, self.check("subscription-key-2"))
            self.assertEqual(2, load.call_count)

    def test_keeps_the_keys_read_last_when_the_file_cannot_be_read(self):
        self.sync("subscription-key-1")
        self.assertEqual(204, self.check("subscription-key-1"))
        for content in ("not json", '{"digests": []}', '[{"digest": 1}]', None):
            with self.subTest(content=content):
                if content is None:
                    os.unlink(self.path)
                else:
                    self.write(content)
                with self.assertLogs("nextcloudappstore.core.enterprise", "WARNING"):
                    self.assertEqual(204, self.check("subscription-key-1"))

    def test_refuses_every_key_without_a_file(self):
        with self.assertLogs("nextcloudappstore.core.enterprise", "WARNING"):
            self.assertEqual(403, self.check("subscription-key-1"))
        with override_settings(ENTERPRISE_SUBSCRIPTION_KEYS_FILE=""):
            self.assertEqual(403, self.check("subscription-key-1"))
