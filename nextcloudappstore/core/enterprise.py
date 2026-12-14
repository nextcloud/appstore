"""
SPDX-FileCopyrightText: 2026 Nextcloud GmbH and Nextcloud contributors
SPDX-License-Identifier: AGPL-3.0-or-later
"""

import hashlib
import hmac
import json
import logging
import os

import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models import Q, QuerySet

logger = logging.getLogger(__name__)

VALIDATION_TIMEOUT = 10  # seconds

# Only enterprise-only apps of accounts in this group reach servers with a subscription. Enterprise-only apps of
# other accounts reach no server. Admins add the accounts of ISV partners in the Django admin.
ISV_PUBLISHERS_GROUP = "ISV publishers"


def is_enterprise_feature_enabled() -> bool:
    return bool(
        getattr(settings, "ENABLE_ENTERPRISE_ONLY_APPS", False)
        and getattr(settings, "ENTERPRISE_KEY_VALIDATION_ENDPOINT", "")
        and getattr(settings, "ENTERPRISE_KEY_VALIDATION_API_KEY", "")
    )


def validate_subscription_key(subscription_key: str) -> bool:
    if not is_enterprise_feature_enabled() or not subscription_key:
        return False
    try:
        response = requests.post(
            settings.ENTERPRISE_KEY_VALIDATION_ENDPOINT,
            json={"apiKey": settings.ENTERPRISE_KEY_VALIDATION_API_KEY, "subscriptionKey": subscription_key},
            timeout=VALIDATION_TIMEOUT,
        )
        response.raise_for_status()
        return bool(response.json().get("valid", False))
    except (requests.RequestException, ValueError):
        logger.warning("Failed to validate enterprise subscription key", exc_info=True)
        return False


def enterprise_enabled(request) -> bool:
    if not hasattr(request, "_enterprise_enabled"):
        subscription_key = request.headers.get("X-NC-Subscription-Key", "")
        request._enterprise_enabled = validate_subscription_key(subscription_key)
    return request._enterprise_enabled


def isv_publishers() -> QuerySet:
    """The accounts whose enterprise-only apps servers with a subscription get."""
    return get_user_model().objects.filter(groups__name=ISV_PUBLISHERS_GROUP)


def filter_enterprise(queryset: QuerySet, request) -> QuerySet:
    """Filter out enterprise-only apps, except those of ISV publishers if a valid subscription key is provided."""
    if enterprise_enabled(request):
        return queryset.filter(Q(is_enterprise_only=False) | Q(owner__in=isv_publishers()))
    return queryset.filter(is_enterprise_only=False)


def subscription_key_digest(subscription_key: str) -> str:
    """The digest of a subscription key as the key service lists it, so no raw key is stored or sent."""
    secret = settings.ENTERPRISE_KEY_VALIDATION_API_KEY.encode()
    return hmac.new(secret, subscription_key.encode(), hashlib.sha256).hexdigest()


# The digests from the last read of ENTERPRISE_SUBSCRIPTION_KEYS_FILE, with the inode and time of the file read.
_synced_keys: tuple[tuple[int, int] | None, frozenset] = (None, frozenset())


def has_synced_subscription_key(subscription_key: str) -> bool:
    """Whether the key is in the file that syncsubscriptionkeys writes. If the file cannot be read, the digests read
    last stay in use."""
    global _synced_keys
    path = settings.ENTERPRISE_SUBSCRIPTION_KEYS_FILE
    if not path:
        return False
    try:
        stat = os.stat(path)
        version = (stat.st_ino, stat.st_mtime_ns)
        if version != _synced_keys[0]:
            with open(path) as file:
                digests = json.load(file)
            if not isinstance(digests, list):
                raise ValueError("not a list")
            _synced_keys = (version, frozenset(digests))
    except (OSError, ValueError, TypeError) as error:
        logger.warning("Failed to read the synced subscription keys from %s: %s", path, error)
    return subscription_key_digest(subscription_key) in _synced_keys[1]
