"""
SPDX-FileCopyrightText: 2026 Nextcloud GmbH and Nextcloud contributors
SPDX-License-Identifier: AGPL-3.0-or-later
"""

import json
import os
import re

import requests
from django.conf import settings
from django.core.management import BaseCommand, CommandError

from nextcloudappstore.core.files import directory_of, replace_file

FETCH_TIMEOUT = 30  # seconds

# A list with fewer than this share of the keys in the file it replaces is not written without --force.
MIN_SHARE = 0.5

# HMAC-SHA256 in lowercase hex, as subscription_key_digest makes it.
DIGEST = re.compile(r"[0-9a-f]{64}")


class Command(BaseCommand):
    help = (
        "Fetches the digests of the subscription keys with a running subscription and writes them to "
        "ENTERPRISE_SUBSCRIPTION_KEYS_FILE, where the subscription key check looks them up."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            # argparse formats help texts with %, so a literal % is written as %%.
            help=f"Write the keys even if there are none, or fewer than {MIN_SHARE:.0%}% of the keys in the file",
        )

    def handle(self, *args, **options):
        endpoint = settings.ENTERPRISE_SUBSCRIPTION_KEYS_ENDPOINT
        path = settings.ENTERPRISE_SUBSCRIPTION_KEYS_FILE
        if not (endpoint and path and settings.ENTERPRISE_KEY_VALIDATION_API_KEY):
            raise CommandError(
                "Set ENTERPRISE_SUBSCRIPTION_KEYS_ENDPOINT, ENTERPRISE_SUBSCRIPTION_KEYS_FILE and "
                "ENTERPRISE_KEY_VALIDATION_API_KEY"
            )
        if not os.path.isdir(directory_of(path)):
            raise CommandError(f"The directory for {path} does not exist")

        digests = sorted(_fetch_digests(endpoint))
        previous = _previous_digests(path)
        if not options["force"]:
            if not digests:
                raise CommandError("No subscription keys, so no file was written. Use --force to write it anyway")
            if previous and len(digests) < len(previous) * MIN_SHARE:
                raise CommandError(
                    f"{len(digests)} subscription keys instead of {len(previous)} in {path}, so no file was written. "
                    "Use --force to write it anyway"
                )

        if digests == previous:
            if options["verbosity"]:
                self.stdout.write(f"{len(digests)} subscription keys, unchanged in {path}")
            return
        replace_file(path, json.dumps(digests).encode())
        if options["verbosity"]:
            self.stdout.write(f"{len(digests)} subscription keys, written to {path}")


def _fetch_digests(endpoint):
    """The digests in the answer, which must be a list of digests and nothing else, so that a list of raw keys is
    never written."""
    try:
        response = requests.post(
            endpoint, json={"apiKey": settings.ENTERPRISE_KEY_VALIDATION_API_KEY}, timeout=FETCH_TIMEOUT
        )
        response.raise_for_status()
        digests = response.json()
        if not isinstance(digests, list) or not all(
            isinstance(digest, str) and DIGEST.fullmatch(digest) for digest in digests
        ):
            raise ValueError("the answer is not a list of subscription key digests")
    except (requests.RequestException, ValueError) as error:
        raise CommandError(f"Could not fetch the subscription keys: {error}") from None
    return set(digests)


def _previous_digests(path):
    """The digests in the file, or None if there is no file or it does not hold a list of them."""
    try:
        with open(path) as file:
            digests = json.load(file)
        if isinstance(digests, list) and all(isinstance(digest, str) for digest in digests):
            return digests
    except (FileNotFoundError, ValueError):
        pass
    return None
