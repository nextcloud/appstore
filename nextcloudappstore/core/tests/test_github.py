"""
SPDX-FileCopyrightText: 2018 Nextcloud GmbH and Nextcloud contributors
SPDX-License-Identifier: AGPL-3.0-or-later
"""

import json
from typing import Any
from unittest.mock import MagicMock, patch

import requests
from django.test import TestCase

from nextcloudappstore.core.facades import read_relative_file
from nextcloudappstore.core.github import (
    AppCertificateExistsError,
    GitHubClient,
    create_app_certificate_request_pr,
    fetch_app_certificate,
    get_download_counts,
    get_supported_releases,
    parse_github_release_url,
    sync_releases,
    unique_certificate_request_branch,
)
from nextcloudappstore.core.models import NextcloudRelease


class GitHubTest(TestCase):
    def test_parse_tags(self):
        client = MagicMock(spec=GitHubClient)
        client.get_tags.side_effect = self._get_tags
        releases = get_supported_releases(client, "11.0.0")
        expected = [
            "11.0.0",
            "11.0.1",
            "11.0.2",
            "11.0.3",
            "11.0.4",
            "11.0.5",
            "11.0.6",
            "11.0.7",
            "12.0.0",
            "12.0.1",
            "12.0.2",
            "12.0.3",
            "12.0.4",
            "12.0.5",
        ]
        self.assertEqual(expected, sorted(list(releases)))

    def test_import_releases(self):
        client = MagicMock(spec=GitHubClient)
        client.get_tags.side_effect = self._get_tags
        releases = get_supported_releases(client, "11.0.0")

        self._create_release("10.0.0", False, True, True)
        self._create_release("10.0.1", True, True, True)
        self._create_release("11.0.0", False, False, True)
        self._create_release("11.0.1", True, False, True)

        sync_releases(releases)

        self.assertEqual(16, NextcloudRelease.objects.count())
        self.assertEqual(False, self.get_rel("10.0.0").is_supported)
        self.assertEqual(True, self.get_rel("10.0.0").has_release)
        self.assertEqual(False, self.get_rel("10.0.0").is_current)
        self.assertEqual(False, self.get_rel("10.0.1").is_supported)
        self.assertEqual(True, self.get_rel("10.0.1").has_release)
        self.assertEqual(False, self.get_rel("10.0.1").is_current)
        self.assertEqual(True, self.get_rel("11.0.0").is_supported)
        self.assertEqual(True, self.get_rel("11.0.0").has_release)
        self.assertEqual(False, self.get_rel("11.0.0").is_current)
        self.assertEqual(True, self.get_rel("11.0.1").is_supported)
        self.assertEqual(True, self.get_rel("11.0.1").has_release)
        self.assertEqual(False, self.get_rel("11.0.1").is_current)
        self.assertEqual(True, self.get_rel("12.0.4").is_supported)
        self.assertEqual(True, self.get_rel("12.0.4").has_release)
        self.assertEqual(False, self.get_rel("12.0.4").is_current)
        self.assertEqual(True, self.get_rel("12.0.5").is_supported)
        self.assertEqual(True, self.get_rel("12.0.5").has_release)
        self.assertEqual(True, self.get_rel("12.0.5").is_current)

    def get_rel(self, version: str) -> NextcloudRelease:
        return NextcloudRelease.objects.get(version=version)

    def _create_release(
        self, version: str, is_current: bool, has_release: bool, is_supported: bool
    ) -> NextcloudRelease:
        return NextcloudRelease.objects.create(
            version=version, is_current=is_current, has_release=has_release, is_supported=is_supported
        )

    def _get_tags(self, page: int, size: int = 100) -> dict[Any, Any]:
        return json.loads(self._read(f"tags_page_{page}.json"))

    def _read(self, path: str) -> str:
        return read_relative_file(__file__, f"data/{path}")


class ParseGitHubReleaseUrlTest(TestCase):
    def test_standard_url(self):
        url = "https://github.com/nextcloud-releases/spreed/releases/download/v29.0.0/spreed.tar.gz"
        self.assertEqual(
            ("nextcloud-releases", "spreed", "v29.0.0", "spreed.tar.gz"),
            parse_github_release_url(url),
        )

    def test_http_url(self):
        url = "http://github.com/owner/repo/releases/download/v1.0/app.tar.gz"
        self.assertEqual(("owner", "repo", "v1.0", "app.tar.gz"), parse_github_release_url(url))

    def test_non_github_url_returns_none(self):
        self.assertIsNone(parse_github_release_url("https://example.com/app.tar.gz"))

    def test_github_non_release_url_returns_none(self):
        self.assertIsNone(parse_github_release_url("https://github.com/owner/repo/files/123/app.tar.gz"))

    def test_raw_githubusercontent_returns_none(self):
        self.assertIsNone(
            parse_github_release_url("https://raw.githubusercontent.com/owner/repo/refs/tags/v1.0/build/app.tar.gz")
        )


class GetDownloadCountsTest(TestCase):
    def _make_release(self, version, download, is_nightly=False):
        r = MagicMock()
        r.version = version
        r.download = download
        r.is_nightly = is_nightly
        return r

    def test_counts_from_github(self):
        release = self._make_release(
            "29.0.0", "https://github.com/nextcloud-releases/spreed/releases/download/v29.0.0/spreed.tar.gz"
        )
        client = MagicMock(spec=GitHubClient)
        client.get_releases.return_value = [
            {"tag_name": "v29.0.0", "assets": [{"name": "spreed.tar.gz", "download_count": 13832}]}
        ]
        result = get_download_counts([release], client)
        self.assertEqual(1, len(result))
        self.assertEqual(13832, result[0]["download_count"])
        self.assertEqual("29.0.0", result[0]["version"])

    def test_non_github_url_yields_none(self):
        release = self._make_release("1.0.0", "https://example.com/app.tar.gz")
        client = MagicMock(spec=GitHubClient)
        result = get_download_counts([release], client)
        self.assertIsNone(result[0]["download_count"])
        client.get_releases.assert_not_called()

    def test_api_error_yields_none(self):
        import requests as req

        release = self._make_release("1.0.0", "https://github.com/owner/repo/releases/download/v1.0.0/app.tar.gz")
        client = MagicMock(spec=GitHubClient)
        client.get_releases.side_effect = req.RequestException("error")
        result = get_download_counts([release], client)
        self.assertIsNone(result[0]["download_count"])

    def test_deduplicates_api_calls_per_repo(self):
        releases = [
            self._make_release("2.0.0", "https://github.com/owner/repo/releases/download/v2.0.0/app.tar.gz"),
            self._make_release("1.0.0", "https://github.com/owner/repo/releases/download/v1.0.0/app.tar.gz"),
        ]
        client = MagicMock(spec=GitHubClient)
        client.get_releases.return_value = [
            {"tag_name": "v2.0.0", "assets": [{"name": "app.tar.gz", "download_count": 200}]},
            {"tag_name": "v1.0.0", "assets": [{"name": "app.tar.gz", "download_count": 100}]},
        ]
        result = get_download_counts(releases, client)
        # Only one API call for the same owner/repo
        client.get_releases.assert_called_once_with("owner", "repo")
        self.assertEqual(200, result[0]["download_count"])
        self.assertEqual(100, result[1]["download_count"])


class CreateCertificateRequestPrTest(TestCase):
    def test_creates_branch_file_and_pr(self):
        client = MagicMock(spec=GitHubClient)
        client.get_repository.return_value = {"default_branch": "master"}
        client.get_ref_sha.return_value = "abc123"
        client.get_content_sha.return_value = None
        client.branch_exists.return_value = False
        client.create_pull_request.return_value = {
            "html_url": "https://github.com/nextcloud/app-certificate-requests/pull/42"
        }

        csr = "-----BEGIN CERTIFICATE REQUEST-----\nX\n-----END CERTIFICATE REQUEST-----"
        url = create_app_certificate_request_pr(
            client,
            "nextcloud/app-certificate-requests",
            "news",
            csr,
            "https://github.com/example/news",
            "alice",
            "Alice Smith",
            "dco@nextcloud.com",
        )

        self.assertEqual("https://github.com/nextcloud/app-certificate-requests/pull/42", url)
        self.assertEqual("appstore-news", client.create_branch.call_args.args[2])
        self.assertEqual("news/news.csr", client.create_file.call_args.args[2])
        message = client.create_file.call_args.args[4]
        self.assertIn("Signed-off-by: Alice Smith <dco@nextcloud.com>", message)
        self.assertEqual(
            {"name": "Alice Smith", "email": "dco@nextcloud.com"},
            client.create_file.call_args.kwargs["author"],
        )
        self.assertEqual(
            {"name": "Alice Smith", "email": "dco@nextcloud.com"},
            client.create_file.call_args.kwargs["committer"],
        )
        client.create_branch.assert_called_once()
        client.delete_branch.assert_not_called()
        pr_body = client.create_pull_request.call_args.kwargs["body"]
        self.assertIn("App repository: https://github.com/example/news", pr_body)
        self.assertIn("## AI (if applicable)", pr_body)
        self.assertIn("Nextcloud AI Contribution Policy", pr_body)
        self.assertIn("Submitted via the Nextcloud App Store by alice", pr_body)

    def test_deletes_branch_when_pr_fails_with_4xx(self):
        client = MagicMock(spec=GitHubClient)
        client.get_repository.return_value = {"default_branch": "master"}
        client.get_ref_sha.return_value = "abc123"
        client.get_content_sha.return_value = None
        client.branch_exists.return_value = False
        response = requests.Response()
        response.status_code = 422
        client.create_pull_request.side_effect = requests.HTTPError(response=response)

        with self.assertRaises(requests.HTTPError):
            create_app_certificate_request_pr(
                client,
                "nextcloud/app-certificate-requests",
                "news",
                "-----BEGIN CERTIFICATE REQUEST-----\nX\n-----END CERTIFICATE REQUEST-----",
                "https://github.com/example/news",
                "alice",
                "Alice Smith",
                "dco@nextcloud.com",
            )

        client.delete_branch.assert_called_once_with("nextcloud", "app-certificate-requests", "appstore-news")

    def test_keeps_branch_when_pr_fails_with_timeout(self):
        client = MagicMock(spec=GitHubClient)
        client.get_repository.return_value = {"default_branch": "master"}
        client.get_ref_sha.return_value = "abc123"
        client.get_content_sha.return_value = None
        client.branch_exists.return_value = False
        client.create_pull_request.side_effect = requests.Timeout("timed out")

        with self.assertRaises(requests.Timeout):
            create_app_certificate_request_pr(
                client,
                "nextcloud/app-certificate-requests",
                "news",
                "-----BEGIN CERTIFICATE REQUEST-----\nX\n-----END CERTIFICATE REQUEST-----",
                "https://github.com/example/news",
                "alice",
                "Alice Smith",
                "dco@nextcloud.com",
            )

        client.delete_branch.assert_not_called()

    def test_keeps_branch_when_pr_fails_with_5xx(self):
        client = MagicMock(spec=GitHubClient)
        client.get_repository.return_value = {"default_branch": "master"}
        client.get_ref_sha.return_value = "abc123"
        client.get_content_sha.return_value = None
        client.branch_exists.return_value = False
        response = requests.Response()
        response.status_code = 502
        client.create_pull_request.side_effect = requests.HTTPError(response=response)

        with self.assertRaises(requests.HTTPError):
            create_app_certificate_request_pr(
                client,
                "nextcloud/app-certificate-requests",
                "news",
                "-----BEGIN CERTIFICATE REQUEST-----\nX\n-----END CERTIFICATE REQUEST-----",
                "https://github.com/example/news",
                "alice",
                "Alice Smith",
                "dco@nextcloud.com",
            )

        client.delete_branch.assert_not_called()

    def test_rejects_existing_csr_or_crt(self):
        client = MagicMock(spec=GitHubClient)
        client.get_repository.return_value = {"default_branch": "master"}
        client.get_content_sha.side_effect = ["csr-sha", None]

        with self.assertRaises(AppCertificateExistsError):
            create_app_certificate_request_pr(
                client,
                "nextcloud/app-certificate-requests",
                "news",
                "-----BEGIN CERTIFICATE REQUEST-----\nX\n-----END CERTIFICATE REQUEST-----",
                "https://github.com/example/news",
                "alice",
                "Alice Smith",
                "dco@nextcloud.com",
            )

        client.create_branch.assert_not_called()
        client.create_file.assert_not_called()

    def test_unique_branch_appends_numeric_suffix(self):
        client = MagicMock(spec=GitHubClient)
        client.branch_exists.side_effect = lambda owner, repo, branch: branch in {
            "appstore-news",
            "appstore-news-1",
        }

        self.assertEqual(
            "appstore-news-2",
            unique_certificate_request_branch(client, "nextcloud", "app-certificate-requests", "news"),
        )


class FetchAppCertificateTest(TestCase):
    @patch("nextcloudappstore.core.github.requests.get")
    def test_returns_pem_certificate(self, get):
        pem = "-----BEGIN CERTIFICATE-----\nABC\n-----END CERTIFICATE-----"
        response = MagicMock()
        response.status_code = 200
        response.text = pem + "\n"
        get.return_value = response

        self.assertEqual(pem, fetch_app_certificate("nextcloud/app-certificate-requests", "news"))
        get.assert_called_once_with(
            "https://raw.githubusercontent.com/nextcloud/app-certificate-requests/HEAD/news/news.crt",
            timeout=21,
        )

    @patch("nextcloudappstore.core.github.requests.get")
    def test_returns_none_on_404(self, get):
        response = MagicMock()
        response.status_code = 404
        get.return_value = response
        self.assertIsNone(fetch_app_certificate("nextcloud/app-certificate-requests", "missing"))

    @patch("nextcloudappstore.core.github.requests.get")
    def test_returns_none_on_non_certificate_body(self, get):
        response = MagicMock()
        response.status_code = 200
        response.text = "not a cert"
        get.return_value = response
        self.assertIsNone(fetch_app_certificate("nextcloud/app-certificate-requests", "news"))

    @patch("nextcloudappstore.core.github.requests.get")
    def test_returns_none_on_network_error(self, get):
        get.side_effect = requests.RequestException("boom")
        self.assertIsNone(fetch_app_certificate("nextcloud/app-certificate-requests", "news"))
