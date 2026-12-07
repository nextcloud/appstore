"""
SPDX-FileCopyrightText: 2016 Nextcloud GmbH and Nextcloud contributors
SPDX-License-Identifier: AGPL-3.0-or-later
"""

import re
from urllib.parse import unquote, urlparse

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.utils.translation import gettext_lazy as _  # type: ignore

# Matches ``id`` in ``api/v1/release/info.xsd`` (max length 32 is enforced separately).
APP_ID_REGEX = r"[a-z]+[a-z0-9_]*[a-z0-9]+"
APP_ID_PATTERN = re.compile(rf"^{APP_ID_REGEX}$")
APP_ID_MAX_LENGTH = 32


def is_valid_app_id(app_id: str) -> bool:
    return len(app_id) <= APP_ID_MAX_LENGTH and APP_ID_PATTERN.fullmatch(app_id) is not None


class HttpsUrlValidator(URLValidator):
    message = _("Enter a valid HTTPS URL")

    def __init__(self):
        super().__init__(schemes=["https"])

    def __call__(self, value):
        # 1. Let Django's built-in URL checks run
        super().__call__(value)

        decoded_url = unquote(value)
        parsed_url = urlparse(decoded_url)

        # 2. Check for control characters:
        # Null(\x00), Tab(\x09), Newline(\x0A), Carriage Return(\x0D), Escape(\x1B),DEL (\x7F)
        if re.search(r"[\x00-\x1F\x7F]", decoded_url):
            raise ValidationError(_("URL contains invalid (control) characters."))

        # 3. Early enforcing of a .tar.gz extension
        if not parsed_url.path.endswith(".tar.gz"):
            raise ValidationError(_("URL must end with .tar.gz"))
