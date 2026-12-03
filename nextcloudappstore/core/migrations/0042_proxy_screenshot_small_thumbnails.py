# SPDX-FileCopyrightText: 2026 Nextcloud GmbH and Nextcloud contributors
# SPDX-License-Identifier: AGPL-3.0-or-later

from base64 import urlsafe_b64encode

from django.db import migrations, models


def _proxy_if_needed(url: str, base: str) -> str | None:
    """Return the proxied URL, or None if url is empty or already proxied."""
    if not url or url.startswith(base):
        return None
    return f"{base}/{urlsafe_b64encode(url.encode()).decode()}"


def convert_screenshot_images_to_usercontent(apps, schema_editor):
    """Proxy small_thumbnail, and any url still raw from scaffolding saves after 0037."""
    from django.conf import settings

    Screenshot = apps.get_model("core", "Screenshot")
    base = settings.USERCONTENT_PROXY_URL
    for screenshot in Screenshot.objects.iterator():
        update_fields = []
        proxied_url = _proxy_if_needed(screenshot.url, base)
        if proxied_url is not None:
            screenshot.url = proxied_url
            update_fields.append("url")
        proxied_thumb = _proxy_if_needed(screenshot.small_thumbnail, base)
        if proxied_thumb is not None:
            screenshot.small_thumbnail = proxied_thumb
            update_fields.append("small_thumbnail")
        if update_fields:
            screenshot.save(update_fields=update_fields)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0041_app_rating_reply"),
    ]

    operations = [
        # Same arithmetic as migration 0037: proxied secure-url values need more than 256 chars.
        migrations.AlterField(
            model_name="screenshot",
            name="small_thumbnail",
            field=models.URLField(default="", max_length=512, verbose_name="Small thumbnail"),
        ),
        migrations.RunPython(
            convert_screenshot_images_to_usercontent,
            migrations.RunPython.noop,
        ),
    ]
