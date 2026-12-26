"""
SPDX-FileCopyrightText: 2026 Nextcloud GmbH and Nextcloud contributors
SPDX-License-Identifier: AGPL-3.0-or-later
"""

import json
import re

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils.cache import has_vary_header

from nextcloudappstore.core.models import App, AppRating

ACTIONS_TEMPLATE = re.compile(r'<template id="rating-comment-actions">(.*?)</template>', re.DOTALL)
RATING_FORM = re.compile(r'id="app-ratings">(.*?)</form>', re.DOTALL)
TOKEN = re.compile(r'name="csrfmiddlewaretoken" value="([^"]+)"')


class AppDetailCsrfTest(TestCase):
    """
    Anonymous visitors must get an app page that a caching reverse proxy can store.
    Such a proxy usually does not store a response that sets a cookie, and rendering
    a CSRF token sets the CSRF cookie, so the page renders no token for them.
    Signed-in users keep the token, and every comment action and the rating form
    stay protected.
    """

    def setUp(self):
        self.owner = self.create_user("owner")
        self.co_maintainer = self.create_user("comaintainer")
        self.rater = self.create_user("rater")
        self.admin = self.create_user("admin", is_superuser=True, is_staff=True)
        self.app = App.objects.create(id="news", owner=self.owner)
        self.app.co_maintainers.add(self.co_maintainer)
        self.rating = AppRating.objects.create(app=self.app, user=self.rater, rating=0.0)
        self.rating.set_current_language("en")
        self.rating.comment = "Crashes on upload"
        self.rating.save()
        self.client = Client(enforce_csrf_checks=True)

    def create_user(self, name, **kwargs):
        return get_user_model().objects.create_user(username=name, password=name, email=f"{name}@example.com", **kwargs)

    def url(self, app=None):
        return reverse("app-detail", kwargs={"id": (app or self.app).id})

    def open_page(self, user, app=None):
        self.client.force_login(user)
        response = self.client.get(self.url(app))
        self.assertEqual(200, response.status_code)
        self.assertIn("csrftoken", response.cookies)
        return response

    def token_in(self, section, response):
        match = section.search(response.content.decode())
        self.assertIsNotNone(match)
        token = TOKEN.search(match.group(1))
        self.assertIsNotNone(token)
        return token.group(1)

    def post_json(self, data, token=None, app=None):
        headers = {"X-CSRFToken": token} if token else {}
        return self.client.post(self.url(app), data=json.dumps(data), content_type="application/json", headers=headers)

    def assert_action_needs_token(self, user, data, applied, app=None):
        """
        Sends a comment action the way the page does: refused without a token,
        applied with the token of the comment actions template
        """
        token = self.token_in(ACTIONS_TEMPLATE, self.open_page(user, app))
        self.assertEqual(403, self.post_json(data, app=app).status_code)
        self.assertFalse(applied())
        self.assertEqual(302, self.post_json(data, token, app).status_code)
        self.assertTrue(applied())

    def reload(self):
        return AppRating.objects.get(pk=self.rating.pk)

    def set_appeal(self):
        AppRating.objects.filter(pk=self.rating.pk).update(appeal=True)

    def test_anonymous_page_sets_no_cookie(self):
        response = self.client.get(self.url())
        self.assertEqual(200, response.status_code)
        self.assertEqual({}, dict(response.cookies))
        self.assertNotContains(response, "csrfmiddlewaretoken")
        self.assertNotContains(response, "comment-actions-button")
        self.assertTrue(has_vary_header(response, "Cookie"))

    def test_anonymous_page_does_not_renew_csrf_cookie(self):
        self.client.get(reverse("account_login"))
        self.assertIn("csrftoken", self.client.cookies)
        response = self.client.get(self.url())
        self.assertNotIn("csrftoken", response.cookies)

    def test_signed_in_pages_carry_a_token(self):
        for user in (self.rater, self.co_maintainer, self.owner, self.admin):
            with self.subTest(user=user.username):
                response = self.open_page(user)
                self.token_in(ACTIONS_TEMPLATE, response)
                self.assertTrue(has_vary_header(response, "Cookie"))

    def test_owner_appeal_needs_token(self):
        self.assert_action_needs_token(
            self.owner, {"appeal": 1, "comment_id": self.rating.id}, lambda: self.reload().appeal
        )

    def test_owner_appeal_cancel_needs_token(self):
        self.set_appeal()
        self.assert_action_needs_token(
            self.owner, {"appeal": 0, "comment_id": self.rating.id}, lambda: not self.reload().appeal
        )

    def test_owner_reply_needs_token(self):
        self.assert_action_needs_token(
            self.owner, {"reply": "Fixed in 2.1", "comment_id": self.rating.id}, lambda: self.reload().reply != ""
        )

    def test_owner_reply_removal_needs_token(self):
        AppRating.objects.filter(pk=self.rating.pk).update(reply="Fixed in 2.1")
        self.assert_action_needs_token(
            self.owner, {"reply": "", "comment_id": self.rating.id}, lambda: self.reload().reply == ""
        )

    def test_admin_appeal_cancel_needs_token(self):
        self.set_appeal()
        self.assert_action_needs_token(
            self.admin, {"decision": 0, "comment_id": self.rating.id}, lambda: not self.reload().appeal
        )

    def test_admin_delete_needs_token(self):
        self.set_appeal()
        self.assert_action_needs_token(
            self.admin,
            {"decision": 1, "comment_id": self.rating.id},
            lambda: not AppRating.objects.filter(pk=self.rating.pk).exists(),
        )

    def test_admin_owner_actions_need_token(self):
        app = App.objects.create(id="calendar", owner=self.admin)
        self.rating = AppRating.objects.create(app=app, user=self.rater, rating=1.0)
        self.assert_action_needs_token(
            self.admin, {"appeal": 1, "comment_id": self.rating.id}, lambda: self.reload().appeal, app
        )
        self.assert_action_needs_token(
            self.admin, {"reply": "Thanks", "comment_id": self.rating.id}, lambda: self.reload().reply != "", app
        )

    def test_rating_form_needs_token(self):
        for user in (self.create_user("newrater"), self.co_maintainer, self.admin):
            with self.subTest(user=user.username):
                token = self.token_in(RATING_FORM, self.open_page(user))
                data = {"rating": "1.0", "language_code": "en", "comment": "Works well"}
                self.assertEqual(403, self.client.post(self.url(), data).status_code)
                self.assertFalse(AppRating.objects.filter(app=self.app, user=user).exists())
                response = self.client.post(self.url(), {**data, "csrfmiddlewaretoken": token})
                self.assertEqual(302, response.status_code)
                rating = AppRating.objects.get(app=self.app, user=user)
                rating.set_current_language("en")
                self.assertEqual("Works well", rating.comment)
