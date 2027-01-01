"""
SPDX-FileCopyrightText: 2016 Nextcloud GmbH and Nextcloud contributors
SPDX-License-Identifier: AGPL-3.0-or-later
"""

import json
from urllib.parse import urlencode, urlparse

from allauth.account.utils import has_verified_email
from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import User
from django.core.exceptions import ObjectDoesNotExist
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.utils.functional import cached_property
from django.utils.translation import get_language, get_language_info
from django.views.decorators.http import etag
from django.views.generic.base import TemplateView
from django.views.generic.detail import DetailView
from django.views.generic.list import ListView
from rest_framework.generics import ListAPIView
from semantic_version import Version

from nextcloudappstore.core.caching import app_etag
from nextcloudappstore.core.facades import flatmap
from nextcloudappstore.core.forms import (
    AppRatingForm,
    AppRegisterForm,
    AppReleaseUploadForm,
    AppSubmitForm,
)
from nextcloudappstore.core.github import (
    GitHubClient,
    fetch_app_certificate,
    get_download_counts,
)
from nextcloudappstore.core.models import (
    App,
    AppRating,
    AppRelease,
    Category,
    Donation,
    Podcast,
)
from nextcloudappstore.core.serializers import AppRatingSerializer
from nextcloudappstore.core.validators import is_valid_app_id
from nextcloudappstore.core.versioning import pad_min_version

REPLY_MAX_LENGTH = 2000


@etag(app_etag)
def app_description(request, id):
    app = get_object_or_404(App, id=id)
    return HttpResponse(app.description, content_type="text/plain")


class AppRatingApi(ListAPIView):
    serializer_class = AppRatingSerializer

    def get_queryset(self):
        id = self.kwargs.get("id")
        lang = self.request.GET.get("lang", self.request.LANGUAGE_CODE)
        app = get_object_or_404(App, id=id)
        queryset = (
            AppRating.objects.language(lang).filter(app=app).select_related("user").prefetch_related("translations")
        )

        current_user = self.request.GET.get("current_user", "false")
        if current_user == "true":
            return queryset.filter(user=self.request.user)
        else:
            return queryset


class AppDetailView(DetailView):
    queryset = App.objects.prefetch_related(
        "releases",
        "screenshots",
        "videos",
        "co_maintainers",
        "translations",
    ).select_related("owner")
    template_name = "app/detail.html"
    slug_field = "id"
    slug_url_kwarg = "id"

    def render_to_response(self, context, **response_kwargs):
        response = super().render_to_response(context, **response_kwargs)
        hosts = sorted(
            {
                f"{parsed.scheme}://{parsed.netloc}"
                for video in self.object.videos.all()
                for parsed in (urlparse(video.url),)
                if parsed.scheme and parsed.netloc
            }
        )
        if hosts:
            response._csp_update = {"frame-src": hosts}
        return response

    def post(self, request, id):
        post_data = json.loads(request.body) if request.content_type == "application/json" else request.POST
        if "reply" in post_data:
            if request.user.is_authenticated and "comment_id" in post_data:
                self._save_reply(request.user, id, post_data["comment_id"], post_data["reply"])
        elif request.user.is_authenticated and ("decision" in post_data or "appeal" in post_data):
            app_rating, created = AppRating.objects.get_or_create(id=post_data["comment_id"], app=id)
            if not created:
                # ignore request that comes for non-existing comments
                if "decision" in post_data and request.user.is_superuser:
                    # admin made a decision
                    if bool(post_data["decision"]):
                        app_rating.delete()
                    else:
                        app_rating.appeal = False
                        app_rating.save()
                elif "appeal" in post_data and "comment_id" in post_data and app_rating.app.owner == request.user:
                    # author of App marked comment
                    app_rating.appeal = bool(post_data["appeal"])
                    app_rating.save()
        else:
            form = AppRatingForm(request.POST, id=id, user=request.user)
            # there is no way that a rating can be invalid by default
            if form.is_valid() and request.user.is_authenticated:
                form.save()
        return redirect("app-detail", id=id)

    @staticmethod
    def _save_reply(user, app_id, comment_id, reply) -> None:
        """
        Sets, replaces or (with an empty text) removes the app owner's reply
        to a rating. Only the owner of the rated app may reply.
        """
        rating = AppRating.objects.filter(id=comment_id, app__id=app_id).select_related("app").first()
        if rating is None or rating.app.owner != user:
            return
        text = str(reply).strip()
        if len(text) > REPLY_MAX_LENGTH:
            return
        now = timezone.now()
        # update() skips AppRating.save(), so the app score is not recomputed;
        # last_modified is bumped by hand to invalidate the ratings ETag
        AppRating.objects.filter(pk=rating.pk).update(
            reply=text,
            replied_at=now if text else None,
            last_modified=now,
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        context["DISCOURSE_URL"] = settings.DISCOURSE_URL.rstrip("/")
        context["rating_form"] = AppRatingForm(initial={"language_code": get_language()})

        ratings = AppRating.objects.filter(app=context["app"])
        rating_languages = flatmap(lambda r: r.get_available_languages(), ratings)

        # make sure current session language is in the list even if there are
        # no comments.
        rating_languages = list(rating_languages)
        if get_language() not in rating_languages:
            rating_languages.append(get_language())

        context["languages"] = set(sorted(rating_languages))
        context["fallbackLang"] = "en" if "en" in context["languages"] else ""
        context["user_has_rated_app"] = False
        if self.request.user.is_authenticated:
            try:
                app_rating = AppRating.objects.get(user=self.request.user, app=context["app"])

                # if parler falls back to a fallback language
                # it doesn't set the language as current language
                # and we can't select the correct language in the
                # frontend. So we try and find a languge that is
                # available
                language_code = app_rating.get_current_language()
                if not app_rating.has_translation(language_code):
                    for fallback in app_rating.get_fallback_languages():
                        if app_rating.has_translation(fallback):
                            app_rating.set_current_language(fallback)

                # when accessing an empty comment django-parler tries to
                # fall back to the default language. However for comments
                # the default (English) does not always exist. Unfortunately
                # it throws the same exception as non existing models,
                # so we need to access it beforehand
                try:
                    comment = app_rating.comment
                except AppRating.DoesNotExist:
                    comment = ""

                context["rating_form"] = AppRatingForm(
                    {
                        "rating": app_rating.rating,
                        "comment": comment,
                        "language_code": app_rating.get_current_language(),
                    }
                )
                context["user_has_rated_app"] = True
            except AppRating.DoesNotExist:
                pass

        context["donations"] = Donation.objects.filter(app=context["app"])
        context["categories"] = Category.objects.prefetch_related("translations").all()
        context["latest_releases_by_platform_v"] = self.object.latest_releases_by_platform_v()
        context["is_integration"] = self.object.is_integration
        context["is_outdated"] = self.object.is_outdated()

        return context


class AppReleasesView(DetailView):
    queryset = App.objects.prefetch_related(
        "translations",
        "releases__translations",
        "releases__phpextensiondependencies__php_extension",
        "releases__databasedependencies__database",
        "releases__shell_commands",
        "releases__licenses",
    )
    template_name = "app/releases.html"
    slug_field = "id"
    slug_url_kwarg = "id"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["categories"] = Category.objects.prefetch_related("translations").all()

        releases = self.object.releases_by_platform_v()
        unstables = self.object.unstable_releases_by_platform_v()
        platform_versions = self._sort_by_platform_v(
            v for v in set(releases) | set(unstables) if releases.get(v) or unstables.get(v)
        )

        selected_platform = self.request.GET.get("platform")
        if selected_platform not in platform_versions:
            selected_platform = next(iter(platform_versions), None)
        context["platform_versions"] = platform_versions
        context["selected_platform"] = selected_platform
        context["releases"] = releases.get(selected_platform, []) + unstables.get(selected_platform, [])
        return context

    def _sort_by_platform_v(self, platform_versions, reverse=True):
        """Sorts platform versions.

        :param platform_versions: An iterable of platform versions.
        :param reverse: Descending order if True, ascending otherwise.
        :return sorted list of platform versions.
        """

        return sorted(platform_versions, reverse=reverse, key=lambda v: Version(pad_min_version(v)))


class CategoryAppListView(ListView):
    model = App
    template_name = "app/list.html"
    allow_empty = True

    def get_queryset(self):
        order_by = self.request.GET.get("order_by", "relevance")
        ordering = self.request.GET.get("ordering", "desc")
        is_featured = self.request.GET.get("is_featured", False)
        maintainer = self.request.GET.get("maintainer", False)
        sort_columns = []

        if self.kwargs.get("is_featured_category", False):
            is_featured = "true"

        allowed_order_by = {"name", "last_release", "rating_overall", "rating_recent", "relevance"}
        if order_by in allowed_order_by:
            if order_by == "name":
                order_by = "translations__name"
            if ordering == "desc":
                sort_columns.append("-" + order_by)
            else:
                sort_columns.append(order_by)

        lang = get_language_info(get_language())["code"]
        category_id = self.kwargs["id"]

        if order_by == "relevance":
            queryset = App.objects.search_relevant(self.search_terms, lang)
        else:
            queryset = App.objects.search(self.search_terms, lang).order_by(*sort_columns)
        queryset = queryset.filter(Q(releases__gt=0) | (Q(is_integration=True) & Q(approved=True)))

        if maintainer:
            try:
                user = User.objects.get_by_natural_key(maintainer)
                queryset = queryset.filter(Q(owner=user) | Q(co_maintainers=user))
            except ObjectDoesNotExist:
                return queryset.none()
        if category_id:
            queryset = queryset.filter(categories__id=category_id)
        if is_featured == "true":
            queryset = queryset.filter(is_featured=True)
        return queryset.prefetch_related("screenshots", "translations")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["categories"] = Category.objects.prefetch_related("translations").all()
        category_id = self.kwargs["id"]
        context["is_featured_category"] = self.kwargs.get("is_featured_category", False)
        if category_id:
            context["current_category"] = get_object_or_404(Category, id=category_id)
        if self.search_terms:
            context["search_query"] = " ".join(self.search_terms)
        context["url_params"] = self.url_params
        podcast = Podcast.objects.filter(show=True).last()
        if podcast:
            podcast.excerpt = (podcast.excerpt[:230] + "...") if len(podcast.excerpt) > 230 else podcast.excerpt
        if podcast:
            context["podcast"] = podcast
        return context

    @cached_property
    def url_params(self):
        """URL encoded strings with the GET params of the last request.

        Intended for preserving GET params upon clicking a link by including
        one (and only one) of these strings in the "href" attribute.

        The parameters are divided into three groups: search, filters and
        ordering. In addition to these three, the returned dict also contains
        some combinations of them, as specified by the dict keys.

        No leading "?" or "&".

        :return dict with URL encoded strings.
        """

        search = self._url_params_str("search")
        filters = self._url_params_str("is_featured", "maintainer")
        ordering = self._url_params_str("order_by", "ordering")

        return {
            "search": search,
            "filters": filters,
            "ordering": ordering,
            "search_filters": self._join_url_params_strs(search, filters),
            "filters_ordering": self._join_url_params_strs(filters, ordering),
        }

    def _url_params_str(self, *params):
        args = map(lambda param: (param, self.request.GET.get(param, "")), params)
        present_args = filter(lambda a: a[1], args)
        return urlencode(dict(present_args))

    def _join_url_params_strs(self, *strings):
        return "&".join(filter(None, strings))

    @cached_property
    def search_terms(self):
        return self.request.GET.get("search", "").strip().split()


class AppUploadView(LoginRequiredMixin, TemplateView):
    template_name = "app/upload.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["form"] = AppReleaseUploadForm()
        return context


class AppRegisterView(LoginRequiredMixin, TemplateView):
    template_name = "app/register.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        app_id = self.request.GET.get("app_id", "").strip()
        initial: dict = {}
        certificate_load_error = False
        if is_valid_app_id(app_id):
            context["app_id"] = app_id
            certificate = fetch_app_certificate(settings.GITHUB_APP_CERTIFICATE_REPO, app_id)
            if certificate:
                initial["certificate"] = certificate
            else:
                certificate_load_error = True
        context["form"] = AppRegisterForm(initial=initial)
        context["certificate_load_error"] = certificate_load_error
        return context


class AppSubmitView(LoginRequiredMixin, TemplateView):
    template_name = "app/submit.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["form"] = AppSubmitForm()
        email = self.request.user.email
        context["email_verified"] = bool(email) and has_verified_email(self.request.user, email)
        return context


class AppDownloadStatsView(LoginRequiredMixin, DetailView):
    template_name = "app/downloads.html"
    slug_field = "id"
    slug_url_kwarg = "id"
    queryset = App.objects.prefetch_related("translations")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["categories"] = Category.objects.prefetch_related("translations").all()
        app = self.object
        if not app.can_update(self.request.user):
            from django.core.exceptions import PermissionDenied

            raise PermissionDenied()
        releases = list(AppRelease.objects.filter(app=app).order_by("-last_modified"))
        client = GitHubClient(settings.GITHUB_API_BASE_URL, settings.GITHUB_API_TOKEN)
        context["download_stats"] = get_download_counts(releases, client)
        return context
