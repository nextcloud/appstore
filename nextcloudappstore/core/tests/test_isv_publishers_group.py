"""
SPDX-FileCopyrightText: 2026 Nextcloud GmbH and Nextcloud contributors
SPDX-License-Identifier: AGPL-3.0-or-later
"""

from importlib import import_module

from django.apps import apps
from django.contrib.auth.models import Group
from django.test import TestCase

from nextcloudappstore.core.enterprise import ISV_PUBLISHERS_GROUP

migration = import_module("nextcloudappstore.core.migrations.0044_isv_publishers_group")


class IsvPublishersGroupMigrationTest(TestCase):
    def test_creates_the_group_once(self):
        Group.objects.filter(name=ISV_PUBLISHERS_GROUP).delete()
        migration.create_group(apps, None)
        migration.create_group(apps, None)
        self.assertEqual(1, Group.objects.filter(name=ISV_PUBLISHERS_GROUP).count())
