"""
SPDX-FileCopyrightText: 2026 Nextcloud GmbH and Nextcloud contributors
SPDX-License-Identifier: AGPL-3.0-or-later
"""

from base64 import urlsafe_b64encode

from django.conf import settings


def usercontent_proxy_url(url: str | None) -> str:
    """Rewrite a source image URL to the usercontent proxy form. Empty stays empty."""
    if not url:
        return ""
    base = settings.USERCONTENT_PROXY_URL
    if url.startswith(f"{base}/") or url == base:
        return url
    return f"{base}/{urlsafe_b64encode(url.encode()).decode()}"
