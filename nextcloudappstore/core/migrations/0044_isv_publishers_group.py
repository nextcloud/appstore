# SPDX-FileCopyrightText: 2026 Nextcloud GmbH and Nextcloud contributors
# SPDX-License-Identifier: AGPL-3.0-or-later

from django.db import migrations


def create_group(apps, schema_editor):
    # The name of nextcloudappstore.core.enterprise.ISV_PUBLISHERS_GROUP when this migration was written.
    apps.get_model("auth", "Group").objects.get_or_create(name="ISV publishers")


class Migration(migrations.Migration):
    dependencies = [
        ("auth", "__latest__"),
        ("core", "0043_translation_unique_constraints"),
    ]

    operations = [
        migrations.RunPython(create_group, migrations.RunPython.noop),
    ]
