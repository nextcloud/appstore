"""
SPDX-FileCopyrightText: 2026 Nextcloud GmbH and Nextcloud contributors
SPDX-License-Identifier: AGPL-3.0-or-later
"""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from nextcloudappstore.core.models import App, Screenshot
from nextcloudappstore.core.usercontent import (
    usercontent_proxy_url,
    usercontent_source_url,
)

# Longer than 162 characters, so the proxy URL is longer than the form fields' 256 characters.
SCREENSHOT = "https://example.com/" + "s" * 180 + ".png"
THUMBNAIL = "https://example.com/" + "t" * 180 + "-small.png"


class IntegrationFormTest(TestCase):
    fixtures = ["categories.json"]

    def setUp(self):
        self.owner = get_user_model().objects.create_user(username="owner", password="owner", email="o@example.com")
        self.admin = get_user_model().objects.create_superuser(username="admin", password="admin", email="a@e.com")
        self.app = App.objects.create(id="my_tool", owner=self.owner, is_integration=True, approved=True)
        self.app.set_current_language("en")
        self.app.name = "My Tool"
        self.app.summary = "Summary"
        self.app.description = "Description"
        self.app.save()
        Screenshot.objects.create(
            app=self.app,
            url=usercontent_proxy_url(SCREENSHOT),
            small_thumbnail=usercontent_proxy_url(THUMBNAIL),
            ordering=1,
        )

    def edit_form(self, user, view="user:account-integration"):
        self.client.force_login(user)
        response = self.client.get(reverse(view, kwargs={"pk": self.app.id}))
        self.assertEqual(200, response.status_code)
        return response.context["form"]

    def submit(self, form, view="user:account-integration", **extra):
        data = {name: value for name, value in form.initial.items() if name != "categories"}
        return self.client.post(reverse(view, kwargs={"pk": self.app.id}), {**data, **extra})

    def test_the_edit_form_shows_the_urls_the_developer_entered(self):
        form = self.edit_form(self.owner)
        self.assertEqual(SCREENSHOT, form.initial["screenshot"])
        self.assertEqual(THUMBNAIL, form.initial["screenshot_thumbnail"])

    def test_saving_the_edit_form_unchanged_keeps_the_urls_proxied_once(self):
        response = self.submit(self.edit_form(self.owner))
        self.assertEqual(302, response.status_code)
        screenshot = self.app.screenshots.get()
        self.assertEqual(usercontent_proxy_url(SCREENSHOT), screenshot.url)
        self.assertEqual(usercontent_proxy_url(THUMBNAIL), screenshot.small_thumbnail)

    def test_saving_the_edit_form_unchanged_keeps_a_url_that_only_looks_proxied(self):
        stored = usercontent_proxy_url("https://example.com/1.png") + "?v=2"
        Screenshot.objects.filter(app=self.app).update(url=stored)
        response = self.submit(self.edit_form(self.owner))
        self.assertEqual(302, response.status_code)
        self.assertEqual(stored, self.app.screenshots.get().url)

    def test_a_moderator_can_approve_an_integration_with_long_urls(self):
        App.objects.filter(id=self.app.id).update(approved=False)
        response = self.submit(self.edit_form(self.admin, "user:account-integration-moderate"), approve="")
        self.assertEqual(302, response.status_code)
        self.app.refresh_from_db()
        self.assertTrue(self.app.approved)


class UsercontentSourceUrlTest(TestCase):
    def test_returns_the_source_of_a_proxy_url(self):
        for url in (SCREENSHOT, "https://example.com/~~~?>>>.png", "https://example.com/ü.png"):
            self.assertEqual(url, usercontent_source_url(usercontent_proxy_url(url)))

    def test_leaves_other_urls_unchanged(self):
        for url in ("", None, "https://example.com/1.png"):
            self.assertEqual(url or "", usercontent_source_url(url))
        proxied = usercontent_proxy_url("https://example.com/1.png")
        not_proxy_urls = (
            f"{settings.USERCONTENT_PROXY_URL}/abc",  # wrong padding
            f"{settings.USERCONTENT_PROXY_URL}/_w==",  # not UTF-8
            f"{settings.USERCONTENT_PROXY_URL}/aGk=ü",  # not ASCII
            f"{settings.USERCONTENT_PROXY_URL}/",
            f"{proxied}?v=2",
            f"{proxied}=",
            proxied.replace("usercontent.apps.nextcloud.com", "usercontent.apps.nextcloud.comevil.com"),
        )
        for url in not_proxy_urls:
            self.assertEqual(url, usercontent_source_url(url))
