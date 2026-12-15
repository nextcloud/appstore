"""
SPDX-FileCopyrightText: 2016 Nextcloud GmbH and Nextcloud contributors
SPDX-License-Identifier: AGPL-3.0-or-later
"""

import datetime
import hashlib
import os
from typing import Any

from django.conf import settings  # type: ignore
from django.db.models import Max, QuerySet
from django.utils.translation import get_language

from nextcloudappstore.core.enterprise import (
    enterprise_enabled,
    filter_enterprise,
    isv_publishers,
)
from nextcloudappstore.core.models import (
    App,
    AppRating,
    AppRatingDeleteLog,
    AppReleaseDeleteLog,
    Category,
    NextcloudRelease,
)


def create_etag(pairs: list[tuple[QuerySet, str]]) -> str:
    """
    Turn a list of queryset and timestamp pairs into an etag. The latest
    timestamp will be chosen as the etag
    :param pairs: a list of queryset and attribute which holds a timestamp
    :return: an etag
    """
    result = map(lambda p: p[0].aggregate(m=Max(p[1]))["m"], pairs)
    result = filter(lambda r: r is not None, result)
    return str(max(result, default=""))


def get_last_modified(pairs: list[tuple[QuerySet, str]]) -> datetime.datetime | None:
    result = map(lambda p: p[0].aggregate(m=Max(p[1]))["m"], pairs)
    result = filter(lambda r: r is not None, result)
    return max(result, default=None)


def isv_publishers_etag(request: Any) -> str:
    """
    Joining or leaving the ISV publishers changes which apps a server with a valid key gets, but no release date, so
    the ETag of such a server also depends on them.
    """
    if not enterprise_enabled(request):
        return ""
    publishers = ",".join(str(user_id) for user_id in isv_publishers().order_by("id").values_list("id", flat=True))
    return "-" + hashlib.sha256(publishers.encode()).hexdigest()[:16]


def apps_etag(request: Any, version: str) -> str:
    return create_etag(
        [
            (filter_enterprise(App.objects.all(), request), "last_release"),
            (AppReleaseDeleteLog.objects.all(), "last_modified"),
        ]
    ) + isv_publishers_etag(request)


def apps_last_modified(request: Any, version: str) -> datetime.datetime | None:
    return get_last_modified(
        [
            (filter_enterprise(App.objects.all(), request), "last_release"),
            (AppReleaseDeleteLog.objects.all(), "last_modified"),
        ]
    )


def apps_all_etag(request: Any) -> str:
    return create_etag(
        [
            (filter_enterprise(App.objects.all(), request), "last_release"),
            (AppReleaseDeleteLog.objects.all(), "last_modified"),
        ]
    ) + isv_publishers_etag(request)


def apps_all_last_modified(request: Any) -> datetime.datetime | None:
    return get_last_modified(
        [
            (filter_enterprise(App.objects.all(), request), "last_release"),
            (AppReleaseDeleteLog.objects.all(), "last_modified"),
        ]
    )


def app_etag(request: Any, id: str) -> str:
    # The description is served in the active language, so the etag has to differ per language
    return f"{App.objects.get(id=id).last_modified}-{get_language()}"


def app_rating_etag(request: Any, id: str) -> str:
    return create_etag(
        [
            (AppRating.objects.filter(app__id=id), "last_modified"),
            (AppRatingDeleteLog.objects.all(), "last_modified"),
        ]
    )


def categories_etag(request: Any) -> str:
    return create_etag([(Category.objects.all(), "last_modified")])


def categories_last_modified(request: Any) -> datetime.datetime | None:
    return get_last_modified([(Category.objects.all(), "last_modified")])


def app_ratings_etag(request: Any) -> str:
    return create_etag([(AppRating.objects.all(), "last_modified")])


def nextcloud_release_etag(request: Any) -> str:
    """Covers every serialized field, so a changed flag on an existing release also changes the ETag."""
    releases = NextcloudRelease.objects.order_by("version").values_list("version", "has_release", "is_supported")
    return hashlib.sha256(repr(list(releases)).encode()).hexdigest()


def discover_last_modified(request: Any) -> datetime.datetime | None:
    try:
        mtime = os.path.getmtime(settings.DISCOVER_PATH)
        return datetime.datetime.fromtimestamp(mtime)
    except OSError:
        return None
