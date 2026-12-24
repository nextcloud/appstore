"""
SPDX-FileCopyrightText: 2016 Nextcloud GmbH and Nextcloud contributors
SPDX-License-Identifier: AGPL-3.0-or-later
"""

import time
from collections import OrderedDict
from datetime import datetime
from sys import maxsize

from django.test import TestCase

from nextcloudappstore.core.versioning import (
    AppSemVer,
    group_by_main_version,
    is_max_version_above_latest,
    pad_max_inc_version,
    pad_max_version,
    pad_min_version,
    php_version_compare,
    raw_version,
    to_raw_spec,
    to_spec,
)


class VersioningTest(TestCase):
    def test_pad_maximum(self):
        self.assertEqual("*", pad_max_version(""))
        self.assertEqual("10.0.0", pad_max_version("9"))
        self.assertEqual("9.1.0", pad_max_version("9.0"))
        self.assertEqual("9.0.1", pad_max_version("9.0.0"))
        with self.assertRaises(ValueError):
            pad_max_version("9.0.0.0")

    def test_pad_minimum(self):
        self.assertEqual("*", pad_min_version(""))
        self.assertEqual("9.0.0", pad_min_version("9"))
        self.assertEqual("9.0.0", pad_min_version("9.0"))
        self.assertEqual("9.0.0", pad_min_version("9.0.0"))

    def test_pad_inc_maximum(self):
        self.assertEqual("*", pad_max_inc_version(""))
        self.assertEqual(f"9.{maxsize}.{maxsize}", pad_max_inc_version("9"))
        self.assertEqual(f"9.0.{maxsize}", pad_max_inc_version("9.0"))
        self.assertEqual("9.0.0", pad_max_inc_version("9.0.0"))

    def test_to_spec(self):
        self.assertEqual("*", to_spec("*", "*"))
        self.assertEqual(">=9.0.0,<11.0.0", to_spec("9.0.0", "11.0.0"))
        self.assertEqual(">=9.0.0", to_spec("9.0.0", "*"))
        self.assertEqual("<11.0.0", to_spec("*", "11.0.0"))

    def test_raw(self):
        self.assertEqual("*", raw_version(""))
        self.assertEqual("9", raw_version("9"))

    def test_to_raw_spec(self):
        self.assertEqual("*", to_raw_spec("*", "*"))
        self.assertEqual(">=9,<=11", to_raw_spec("9", "11"))
        self.assertEqual(">=9", to_raw_spec("9", "*"))
        self.assertEqual("<=11", to_raw_spec("*", "11"))

    def test_semver(self):
        self.assertLess(AppSemVer("1.0.0"), AppSemVer("1.0.1"))

    def test_semver_nightly(self):
        self.assertLess(AppSemVer("1.0.0"), AppSemVer("1.0.0", True))

    def test_semver_nightly_other(self):
        self.assertGreater(AppSemVer("1.0.0", True), AppSemVer("1.0.0"))

    def test_semver_two_nightlies(self):
        d1 = datetime.now()
        time.sleep(0.01)
        d2 = datetime.now()
        self.assertLess(AppSemVer("1.0.0", True, d1), AppSemVer("1.0.0", True, d2))

    def test_semver_max(self):
        v1 = AppSemVer("1.0.0", True, datetime.now())
        v2 = AppSemVer("1.0.0", True, datetime.now())
        v3 = AppSemVer("0.9.9", True, datetime.now())
        v4 = AppSemVer("1.0.0")
        versions = [v1, v3, v2, v4]
        self.assertEqual(v2, max(versions))

    def test_group_by_version(self):
        example = OrderedDict()
        example["1.0.1"] = [2]
        example["1.0.0"] = [3]
        example["2.0.0"] = [1]
        result = group_by_main_version(example)
        self.assertDictEqual({"1": [2, 3], "2": [1]}, result)

    def test_php_version_compare(self):
        # Expected values are PHP's version_compare() results, the same before and after PHP 8.4.22 and 8.5.7.
        for version1, version2, expected in (
            ("1.0.0", "1.0.0", 0),
            ("1.10.0", "1.9.0", 1),
            ("1.0", "1.0.0", -1),
            ("1.0.0-beta", "1.0.0", -1),
            ("1.0.0-rc.1", "1.0.0-beta.2", 1),
            ("2.0.0-beta.10", "2.0.0-beta.9", 1),
            ("1.0.0-alpha", "1.0.0-dev", 1),
            ("1.0.0-a", "1.0.0-alpha", 0),
            ("1.0.0-RC1", "1.0.0-rc1", 0),
            ("1.0.0-Beta", "1.0.0-beta", -1),
            ("1.0.0-x", "1.0.0-dev", -1),
            ("1.0.0pl1", "1.0.0", 1),
            ("1.0.0-1", "1.0.0", 1),
            ("1.0.0+build", "1.0.0", -1),
            ("", "1", -1),
        ):
            with self.subTest(version1=version1, version2=version2):
                self.assertEqual(expected, php_version_compare(version1, version2))
                self.assertEqual(-expected, php_version_compare(version2, version1))

    def test_php_version_compare_trailing_dot(self):
        # Results of PHP 8.4.22, 8.5.7 and later. Earlier versions return -1 for each.
        for version1, version2, expected in (
            ("1.", "1", 0),
            ("1.0.0-", "1.0.0", 0),
            ("2.0.0-", "2.0.0-alpha.6", 1),
        ):
            with self.subTest(version1=version1, version2=version2):
                self.assertEqual(expected, php_version_compare(version1, version2))

    def test_is_max_version_above_latest(self):
        self.assertTrue(is_max_version_above_latest(">=28.0.0,<100.0.0", "30.0.0"))
        self.assertTrue(is_max_version_above_latest(">=28.0.0,<33.0.0", "30.0.0"))
        self.assertFalse(is_max_version_above_latest(">=28.0.0,<32.0.0", "30.0.0"))
        self.assertFalse(is_max_version_above_latest(">=28.0.0,<31.0.0", "30.0.0"))
        self.assertFalse(is_max_version_above_latest(">=28.0.0", "30.0.0"))
        self.assertFalse(is_max_version_above_latest("", "30.0.0"))
        self.assertFalse(is_max_version_above_latest("invalid-spec", "30.0.0"))
