"""
SPDX-FileCopyrightText: 2026 Nextcloud GmbH and Nextcloud contributors
SPDX-License-Identifier: AGPL-3.0-or-later
"""

from base64 import urlsafe_b64decode, urlsafe_b64encode

from django.conf import settings


def usercontent_proxy_url(url: str | None) -> str:
    """Rewrite a source image URL to the usercontent proxy form. Empty stays empty."""
    if not url:
        return ""
    base = settings.USERCONTENT_PROXY_URL
    if url.startswith(f"{base}/") or url == base:
        return url
    return f"{base}/{urlsafe_b64encode(url.encode()).decode()}"


def usercontent_source_url(url: str | None) -> str:
    """The source URL of a usercontent proxy URL. Any other URL comes back unchanged."""
    if not url:
        return ""
    prefix = f"{settings.USERCONTENT_PROXY_URL}/"
    if not url.startswith(prefix):
        return url
    try:
        source = urlsafe_b64decode(url[len(prefix) :]).decode()
    except ValueError:
        return url
    # The decoder skips characters it does not know, so only a URL that encodes back to the same value is a proxy URL.
    return source if usercontent_proxy_url(source) == url else url
