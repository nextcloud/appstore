"""
SPDX-FileCopyrightText: 2016 Nextcloud GmbH and Nextcloud contributors
SPDX-License-Identifier: AGPL-3.0-or-later
"""

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from nextcloudappstore.core.models import App, AppRating, AppRelease, NextcloudRelease
from nextcloudappstore.core.rating import compute_rating


class RatingTest(TestCase):
    """
    Floating point comparisons are dangerous but it seems to work fine (tm)
    """

    def test_below_threshold_rating(self):
        result, num = compute_rating([1.0], 2)
        self.assertEqual(0.5, result)
        self.assertEqual(0, num)

    def test_simple_rating(self):
        result, num = compute_rating([1.0], 0)
        self.assertEqual(1.0, result)
        self.assertEqual(1, num)

    def test_no_ratings(self):
        result, num = compute_rating([], -1)
        self.assertEqual(0.5, result)
        self.assertEqual(0, num)

    def test_full_rating(self):
        result, num = compute_rating([1.0, 1.0, 0.5, 0.5], 1)
        self.assertEqual(0.75, result)
        self.assertEqual(4, num)

    def test_app_rating_save(self):
        user1 = self.create_user(1)
        user2 = self.create_user(2)
        user3 = self.create_user(3)
        user4 = self.create_user(4)
        app = App.objects.create(id="news", owner=user1)
        AppRating.objects.create(app=app, user=user1, rating=0.5)
        AppRating.objects.create(app=app, user=user2, rating=0.5)
        AppRating.objects.create(app=app, user=user3, rating=0.5)
        AppRating.objects.create(app=app, user=user4, rating=1.0)

        self.assertEqual(4, len(AppRating.objects.all()))
        self.assertEqual(0.5, App.objects.get(id=app.id).rating_overall)
        self.assertEqual(0, App.objects.get(id=app.id).rating_num_overall)
        self.assertEqual(0.5, App.objects.get(id=app.id).rating_recent)
        self.assertEqual(0, App.objects.get(id=app.id).rating_num_recent)

        user5 = self.create_user(5)
        AppRating.objects.create(app=app, user=user5, rating=1.0)

        self.assertEqual(5, len(AppRating.objects.all()))
        self.assertEqual(0.7, App.objects.get(id=app.id).rating_overall)
        self.assertEqual(5, App.objects.get(id=app.id).rating_num_overall)
        self.assertEqual(0.7, App.objects.get(id=app.id).rating_recent)
        self.assertEqual(5, App.objects.get(id=app.id).rating_num_recent)

    def test_unrated_app_displays_zero_stars_until_threshold(self):
        cache.clear()
        NextcloudRelease.objects.create(version="30.0.0")
        owner = self.create_user(10)
        app = App.objects.create(id="unrated_news", owner=owner)
        app.set_current_language("en")
        app.name = "Unrated News"
        app.summary = "Summary"
        app.save()
        AppRelease.objects.create(
            app=app,
            version="1.0.0",
            platform_version_spec=">=30.0.0",
            download="https://example.com/unrated_news-1.0.0.tar.gz",
        )

        # Unrated app (0 ratings) must render s0.svg instead of 3 blue stars (s6.svg)
        for url in (reverse("app-detail", kwargs={"id": app.id}), reverse("home")):
            response = self.client.get(url)
            self.assertEqual(200, response.status_code)
            self.assertContains(response, "/static/assets/img/rating/s0.svg")
            self.assertContains(response, 'alt="Not yet rated"')
            self.assertNotContains(response, "/static/assets/img/rating/s6.svg")

        # Below RATING_THRESHOLD (4 ratings) must still render s0.svg
        for idx in range(1, 5):
            AppRating.objects.create(app=app, user=self.create_user(100 + idx), rating=1.0)
        cache.clear()
        detail_below = self.client.get(reverse("app-detail", kwargs={"id": app.id}))
        self.assertContains(detail_below, "/static/assets/img/rating/s0.svg")
        self.assertNotContains(detail_below, "/static/assets/img/rating/s6.svg")

        # Reaching RATING_THRESHOLD (5 ratings) switches to computed star SVG
        AppRating.objects.create(app=app, user=self.create_user(105), rating=1.0)
        cache.clear()
        for url in (reverse("app-detail", kwargs={"id": app.id}), reverse("home")):
            response = self.client.get(url)
            self.assertEqual(200, response.status_code)
            self.assertContains(response, "/static/assets/img/rating/s10.svg")
            self.assertNotContains(response, "/static/assets/img/rating/s0.svg")

    def create_user(self, id):
        user_id = f"test{id}"
        return get_user_model().objects.create_user(username=user_id, password=user_id, email=f"{user_id}@test.com")
