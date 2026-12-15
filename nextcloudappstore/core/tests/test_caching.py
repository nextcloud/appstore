"""
SPDX-FileCopyrightText: 2018 Nextcloud GmbH and Nextcloud contributors
SPDX-License-Identifier: AGPL-3.0-or-later
"""

import datetime
from unittest.mock import patch
from urllib.request import Request

from django.contrib.auth.models import Group, User
from django.test import RequestFactory, TestCase
from django.utils import timezone
from django.utils.translation import override

from nextcloudappstore.core.caching import (
    app_etag,
    app_ratings_etag,
    apps_all_etag,
    apps_all_last_modified,
    apps_etag,
    apps_last_modified,
    categories_etag,
    nextcloud_release_etag,
)
from nextcloudappstore.core.enterprise import ISV_PUBLISHERS_GROUP
from nextcloudappstore.core.models import App, AppRating, Category, NextcloudRelease


class CachingTest(TestCase):
    def test_cache_nextcloud_release_etag_is_stable(self):
        NextcloudRelease.objects.create(version="12.0.2")
        NextcloudRelease.objects.create(version="12.0.1")

        self.assertEqual(nextcloud_release_etag(Request("https://")), nextcloud_release_etag(Request("https://")))

    def test_cache_nextcloud_release_etag_changes_with_new_release(self):
        NextcloudRelease.objects.create(version="12.0.1")
        before = nextcloud_release_etag(Request("https://"))
        NextcloudRelease.objects.create(version="12.0.2")

        self.assertNotEqual(before, nextcloud_release_etag(Request("https://")))

    def test_cache_nextcloud_release_etag_changes_with_flags(self):
        release = NextcloudRelease.objects.create(version="35.0.0")
        before = nextcloud_release_etag(Request("https://"))

        release.is_supported = True
        release.save()
        after_supported = nextcloud_release_etag(Request("https://"))
        release.has_release = True
        release.save()

        self.assertNotEqual(before, after_supported)
        self.assertNotEqual(after_supported, nextcloud_release_etag(Request("https://")))

    def test_categories_etag(self):
        category = Category.objects.create(pk="test")
        etag = categories_etag(Request("https://"))
        self.assertEqual(str(category.last_modified), etag)

    def test_app_ratings_etag(self):
        user = User.objects.create(username="hi")
        app = App.objects.create(id="test", owner=user)
        rating = AppRating.objects.create(app=app, user=user)

        etag = app_ratings_etag(Request("https://"))
        self.assertEqual(str(rating.last_modified), etag)

    def test_app_etag_differs_per_language(self):
        user = User.objects.create(username="hi")
        App.objects.create(id="test", owner=user)

        with override("en"):
            en = app_etag(Request("https://"), "test")
        with override("de"):
            de = app_etag(Request("https://"), "test")
        self.assertNotEqual(en, de)


class AppsCachingTestBase(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = User.objects.create(username="hi")
        Group.objects.get_or_create(name=ISV_PUBLISHERS_GROUP)[0].user_set.add(self.user)
        self.t1 = timezone.now()
        self.app = App.objects.create(id="news", owner=self.user, last_release=self.t1)

    def _request(self, subscription_key=None):
        kwargs = {"HTTP_X_NC_SUBSCRIPTION_KEY": subscription_key} if subscription_key is not None else {}
        return self.factory.get("/apps.json", **kwargs)

    def _create_enterprise_app(self):
        t2 = self.t1 + datetime.timedelta(hours=1)
        return App.objects.create(id="ent", owner=self.user, is_enterprise_only=True, last_release=t2)

    def _patch_valid_key(self):
        return patch("nextcloudappstore.core.enterprise.validate_subscription_key", return_value=True)


class AppsAllCachingTest(AppsCachingTestBase):
    def test_etag_excludes_enterprise_only_apps_by_default(self):
        self._create_enterprise_app()

        default_etag = apps_all_etag(self._request())
        self.assertEqual(str(self.t1), default_etag)

    def test_etag_includes_enterprise_only_apps_with_valid_key(self):
        ent = self._create_enterprise_app()

        with self._patch_valid_key():
            enterprise_etag = apps_all_etag(self._request("valid"))
        self.assertTrue(enterprise_etag.startswith(str(ent.last_release) + "-"), enterprise_etag)

    def test_enterprise_app_change_does_not_bust_default_etag(self):
        default_before = apps_all_etag(self._request())
        with self._patch_valid_key():
            enterprise_before = apps_all_etag(self._request("valid"))

        self._create_enterprise_app()

        default_after = apps_all_etag(self._request())
        with self._patch_valid_key():
            enterprise_after = apps_all_etag(self._request("valid"))

        self.assertEqual(default_before, default_after)
        self.assertNotEqual(enterprise_before, enterprise_after)

    def test_non_enterprise_app_change_busts_both_etags(self):
        default_before = apps_all_etag(self._request())
        with self._patch_valid_key():
            enterprise_before = apps_all_etag(self._request("valid"))

        t2 = self.t1 + datetime.timedelta(hours=1)
        self.app.last_release = t2
        self.app.save()

        default_after = apps_all_etag(self._request())
        with self._patch_valid_key():
            enterprise_after = apps_all_etag(self._request("valid"))

        self.assertNotEqual(default_before, default_after)
        self.assertNotEqual(enterprise_before, enterprise_after)

    def test_last_modified_excludes_enterprise_only_apps_by_default(self):
        self._create_enterprise_app()

        self.assertEqual(self.t1, apps_all_last_modified(self._request()))

    def test_last_modified_includes_enterprise_only_apps_with_valid_key(self):
        ent = self._create_enterprise_app()

        with self._patch_valid_key():
            result = apps_all_last_modified(self._request("valid"))
        self.assertEqual(ent.last_release, result)

    def test_etag_with_a_valid_key_changes_when_the_isv_publishers_change(self):
        self._create_enterprise_app()
        partner = User.objects.create(username="partner")
        default_before = apps_all_etag(self._request())
        with self._patch_valid_key():
            before = apps_all_etag(self._request("valid"))
            Group.objects.get(name=ISV_PUBLISHERS_GROUP).user_set.add(partner)
            after_adding = apps_all_etag(self._request("valid"))
            Group.objects.get(name=ISV_PUBLISHERS_GROUP).user_set.remove(partner)
            after_removing = apps_all_etag(self._request("valid"))
            platform = apps_etag(self._request("valid"), "9.1.1")
        self.assertNotEqual(before, after_adding)
        self.assertEqual(before, after_removing)
        self.assertEqual(before, platform)
        self.assertEqual(default_before, apps_all_etag(self._request()))


class AppsPlatformCachingTest(AppsCachingTestBase):
    """apps_etag/apps_last_modified back the /platform/{version}/apps.json route."""

    def test_etag_excludes_enterprise_only_apps_by_default(self):
        self._create_enterprise_app()

        self.assertEqual(str(self.t1), apps_etag(self._request(), "9.1.1"))

    def test_etag_includes_enterprise_only_apps_with_valid_key(self):
        ent = self._create_enterprise_app()

        with self._patch_valid_key():
            result = apps_etag(self._request("valid"), "9.1.1")
        self.assertTrue(result.startswith(str(ent.last_release) + "-"), result)

    def test_enterprise_app_change_does_not_bust_default_etag(self):
        default_before = apps_etag(self._request(), "9.1.1")
        with self._patch_valid_key():
            enterprise_before = apps_etag(self._request("valid"), "9.1.1")

        self._create_enterprise_app()

        self.assertEqual(default_before, apps_etag(self._request(), "9.1.1"))
        with self._patch_valid_key():
            self.assertNotEqual(enterprise_before, apps_etag(self._request("valid"), "9.1.1"))

    def test_last_modified_excludes_enterprise_only_apps_by_default(self):
        self._create_enterprise_app()

        self.assertEqual(self.t1, apps_last_modified(self._request(), "9.1.1"))

    def test_last_modified_includes_enterprise_only_apps_with_valid_key(self):
        ent = self._create_enterprise_app()

        with self._patch_valid_key():
            result = apps_last_modified(self._request("valid"), "9.1.1")
        self.assertEqual(ent.last_release, result)
