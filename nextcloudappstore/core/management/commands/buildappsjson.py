"""
SPDX-FileCopyrightText: 2026 Nextcloud GmbH and Nextcloud contributors
SPDX-License-Identifier: AGPL-3.0-or-later
"""

import fcntl
import gzip
import json
import os
import time
import zlib
from contextlib import ExitStack, contextmanager

from django.conf import settings
from django.core.management import BaseCommand, CommandError
from djangorestframework_camel_case.render import CamelCaseJSONRenderer

from nextcloudappstore.api.v1.serializers import AppSerializer
from nextcloudappstore.api.v1.views import (
    apps_json_queryset,
    apps_json_snapshot,
    selectable_release_ids,
)
from nextcloudappstore.core.enterprise import isv_publishers
from nextcloudappstore.core.files import directory_of, replace_file, temporary_prefix
from nextcloudappstore.core.models import Screenshot

# Each list keeps file times of its own parity. A web server that derives the ETag from file time and size then never
# gives both lists the same ETag, so a server whose key becomes valid or invalid gets the other list, not a 304.
TIERS = (("community", 0), ("enterprise", 1))

# A list with more than this share fewer apps or releases than the file it replaces is not written without --force.
MAX_SHRINK = 0.1

# Written next to the community list: the screenshots of every app, including enterprise-only ones, for the image
# proxy to download. The app pages show all of them, so the file makes nothing public that is not already.
SCREENSHOTS_FILE = "screenshots.json"


class Command(BaseCommand):
    help = (
        "Builds apps.json without and with enterprise-only apps from one snapshot of the database, and writes each "
        "list with a gzipped copy next to it for the web server to serve. A list that has not changed is not "
        f"rewritten. With --community it also writes {SCREENSHOTS_FILE}, the screenshots of all apps, next to it."
    )

    def add_arguments(self, parser):
        parser.add_argument("--community", metavar="FILE", help="Where to write the list without enterprise-only apps")
        parser.add_argument("--enterprise", metavar="FILE", help="Where to write the list with enterprise-only apps")
        parser.add_argument(
            "--force",
            action="store_true",
            # argparse formats help texts with %, so a literal % is written as %%.
            help=(
                f"Write the lists even if one is empty or has more than {MAX_SHRINK:.0%}% fewer apps or releases "
                "than the file it replaces"
            ),
        )

    def handle(self, *args, **options):
        paths = {tier: options[tier] for tier, _ in TIERS if options[tier]}
        if not paths:
            raise CommandError("Give --community, --enterprise or both")
        if "community" in paths:
            paths["screenshots"] = os.path.join(directory_of(paths["community"]), SCREENSHOTS_FILE)
        files = [file for path in paths.values() for file in (path, path + ".gz")]
        if len({os.path.realpath(file) for file in files}) < len(files):
            raise CommandError(f"--community, --enterprise and the {SCREENSHOTS_FILE} next to --community must differ")
        for path in paths.values():
            if os.path.isdir(path):
                raise CommandError(f"{path} is a directory")
            if not os.path.isdir(directory_of(path)):
                raise CommandError(f"The directory for {path} does not exist")

        self.verbosity = options["verbosity"]
        targets = {os.path.realpath(file) for file in files}
        with ExitStack() as locks:
            for directory in sorted({os.path.realpath(directory_of(path)) for path in paths.values()}):
                locks.enter_context(_lock(directory))
            for path in paths.values():
                directory, prefix = directory_of(path), temporary_prefix(path)
                for name in os.listdir(directory):
                    leftover = os.path.join(directory, name)
                    if name.startswith(prefix) and os.path.realpath(leftover) not in targets:
                        os.unlink(leftover)
            self._build(paths, options["force"])

    def _build(self, paths, force):
        with apps_json_snapshot():
            apps = list(apps_json_queryset(selectable_release_ids()))
            data = AppSerializer(apps, many=True).data
            publishers = set(isv_publishers().values_list("id", flat=True))
        enterprise_only = {app.id for app in apps if app.is_enterprise_only}
        # Enterprise-only apps of accounts that are not ISV publishers are in neither list.
        unpublished = {app.id for app in apps if app.is_enterprise_only and app.owner_id not in publishers}
        community = [item for item in data if item["id"] not in enterprise_only]
        enterprise = [item for item in data if item["id"] not in unpublished]
        lists = {
            "community": community,
            "enterprise": enterprise if settings.ENABLE_ENTERPRISE_ONLY_APPS else community,
        }

        if not force:
            for tier, path in paths.items():
                if tier in lists:
                    _check_size(tier, path, lists[tier], enterprise_only)

        renderer = CamelCaseJSONRenderer()
        for tier, parity in TIERS:
            if tier in paths:
                self._publish(tier, paths[tier], renderer.render(lists[tier]), _size(lists[tier]), parity)
        if "screenshots" in paths:
            screenshots = _screenshots()
            size = (len(screenshots), sum(len(app["screenshots"]) for app in screenshots))
            self._publish("screenshots", paths["screenshots"], renderer.render(screenshots), size, 0, "screenshots")

    def _publish(self, tier, path, body, size, parity, unit="releases"):
        listed = f"{tier}: {size[0]} apps with {size[1]} {unit}"
        mtime, gz_mtime = _mtime(path), _mtime(path + ".gz")
        if mtime is not None and mtime % 2 == parity and mtime == gz_mtime and _holds(path, body):
            if self.verbosity:
                self.stdout.write(f"{listed}, unchanged in {path}")
            return
        now = int(time.time())
        new_mtime = now - now % 2 + parity
        for previous in (mtime, gz_mtime):
            if previous is not None:
                # Later than the files it replaces, also if the clock went back, so the ETag is always new.
                new_mtime = max(new_mtime, previous + 1 + (parity - previous - 1) % 2)
        compressed = gzip.compress(body, compresslevel=9, mtime=new_mtime)
        replace_file(path + ".gz", compressed, new_mtime)
        replace_file(path, body, new_mtime)
        if self.verbosity:
            self.stdout.write(f"{listed}, {len(body)} bytes, {len(compressed)} gzipped, written to {path}")


def _screenshots():
    """The screenshots of all apps in the shape of apps.json, so a reader of apps.json can read them."""
    apps = {}
    for app_id, url, small_thumbnail in Screenshot.objects.order_by("app_id", "ordering", "id").values_list(
        "app_id", "url", "small_thumbnail"
    ):
        apps.setdefault(app_id, []).append({"url": url, "small_thumbnail": small_thumbnail})
    return [{"id": app_id, "screenshots": screenshots} for app_id, screenshots in apps.items()]


@contextmanager
def _lock(directory):
    """Locks the directory for one run. The community file is in the web root, so the lock is not a file."""
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise CommandError(f"Another run is writing to {directory}") from None
        yield
    finally:
        os.close(descriptor)


def _check_size(tier, path, apps, enterprise_only):
    previous = _previous_apps(path)
    if previous is not None:
        listed = {app["id"] for app in apps}
        # An app that became enterprise-only and left this list is not lost.
        previous = [app for app in previous if app["id"] not in enterprise_only or app["id"] in listed]
    if not apps:
        if previous == []:
            return
        raise CommandError(f"{tier}: no apps to list, so no list was written. Use --force to write it anyway")
    if previous is None:
        return
    new, old = _size(apps), _size(previous)
    if new[0] < old[0] * (1 - MAX_SHRINK) or new[1] < old[1] * (1 - MAX_SHRINK):
        raise CommandError(
            f"{tier}: {new[0]} apps with {new[1]} releases instead of {old[0]} with {old[1]} in {path}, so no list "
            "was written. Use --force to write it anyway"
        )


def _mtime(path):
    try:
        return int(os.stat(path).st_mtime)
    except FileNotFoundError:
        return None


def _read(path):
    with open(path, "rb") as file:
        return file.read()


def _holds(path, body):
    """Whether the file and its gzipped copy both hold the list."""
    try:
        return _read(path) == body and gzip.decompress(_read(path + ".gz")) == body
    except (OSError, EOFError, zlib.error):
        return False


def _size(apps):
    return len(apps), sum(len(app["releases"]) for app in apps)


def _previous_apps(path):
    """The apps in the file, or None if there is no file or it does not hold a list of apps."""
    try:
        apps = json.loads(_read(path))
        if isinstance(apps, list) and all(
            isinstance(app["releases"], list) and isinstance(app["id"], str) and app["id"] for app in apps
        ):
            return apps
    except (FileNotFoundError, ValueError, TypeError, KeyError):
        pass
    return None
