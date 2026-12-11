"""
SPDX-FileCopyrightText: 2026 Nextcloud GmbH and Nextcloud contributors
SPDX-License-Identifier: AGPL-3.0-or-later
"""

from unittest.mock import patch

from allauth.account.models import EmailAddress
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse

from nextcloudappstore.api.v1.tests.api import ApiTest
from nextcloudappstore.core.github import AppCertificateExistsError
from nextcloudappstore.core.models import App


def _make_csr(cn: str) -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    csr = (
        x509.CertificateSigningRequestBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)]))
        .sign(key, hashes.SHA256())
    )
    return csr.public_bytes(serialization.Encoding.PEM).decode()


class AppSubmitTest(ApiTest):
    create_url = reverse("api:v1:app-submit")

    def setUp(self):
        super().setUp()
        cache.clear()
        EmailAddress.objects.create(user=self.user, email=self.user.email, primary=True, verified=True)
        self._csr = _make_csr("news")
        self._payload = {
            "app_id": "news",
            "repository": "https://github.com/example/news",
            "csr": self._csr,
        }

    @override_settings(
        GITHUB_API_TOKEN="test-token",
        GITHUB_APP_CERTIFICATE_REPO="nextcloud/app-certificate-requests",
    )
    @patch("nextcloudappstore.api.v1.views.create_app_certificate_request_pr")
    def test_submit_creates_pr(self, create_pr):
        create_pr.return_value = "https://github.com/nextcloud/app-certificate-requests/pull/1"
        self._login()
        response = self.api_client.post(self.create_url, data=self._payload, format="json")
        self.assertEqual(201, response.status_code)
        self.assertEqual(
            "https://github.com/nextcloud/app-certificate-requests/pull/1",
            response.json()["pullRequestUrl"],
        )
        create_pr.assert_called_once()
        args = create_pr.call_args
        self.assertEqual("nextcloud/app-certificate-requests", args.args[1])
        self.assertEqual("news", args.args[2])
        self.assertEqual(self._csr.strip(), args.args[3])
        self.assertEqual("https://github.com/example/news", args.args[4])
        self.assertEqual("test", args.args[5])
        self.assertEqual("test", args.args[6])
        self.assertEqual("test@test.com", args.args[7])

    @override_settings(GITHUB_API_TOKEN="test-token")
    @patch("nextcloudappstore.api.v1.views.create_app_certificate_request_pr")
    def test_submit_signs_off_with_full_name(self, create_pr):
        create_pr.return_value = "https://github.com/nextcloud/app-certificate-requests/pull/1"
        self.user.first_name = "Test"
        self.user.last_name = "User"
        self.user.save()
        self._login()
        response = self.api_client.post(self.create_url, data=self._payload, format="json")
        self.assertEqual(201, response.status_code)
        args = create_pr.call_args
        self.assertEqual("test", args.args[5])
        self.assertEqual("Test User", args.args[6])

    @override_settings(GITHUB_API_TOKEN="test-token")
    @patch("nextcloudappstore.api.v1.views.create_app_certificate_request_pr")
    def test_submit_rejects_existing_certificate(self, create_pr):
        create_pr.side_effect = AppCertificateExistsError("news")
        self._login()
        response = self.api_client.post(self.create_url, data=self._payload, format="json")
        self.assertEqual(400, response.status_code)

    @override_settings(GITHUB_API_TOKEN="test-token")
    @patch("nextcloudappstore.api.v1.views.create_app_certificate_request_pr")
    def test_submit_rejects_user_without_email(self, create_pr):
        self.user.email = ""
        self.user.save()
        self._login()
        response = self.api_client.post(self.create_url, data=self._payload, format="json")
        self.assertEqual(400, response.status_code)
        create_pr.assert_not_called()

    @override_settings(GITHUB_API_TOKEN="test-token")
    @patch("nextcloudappstore.api.v1.views.create_app_certificate_request_pr")
    def test_submit_rejects_unverified_email(self, create_pr):
        EmailAddress.objects.filter(user=self.user).update(verified=False)
        self._login()
        response = self.api_client.post(self.create_url, data=self._payload, format="json")
        self.assertEqual(400, response.status_code)
        create_pr.assert_not_called()

    @override_settings(GITHUB_API_TOKEN="test-token")
    @patch("nextcloudappstore.api.v1.views.create_app_certificate_request_pr")
    def test_submit_rejects_changed_unconfirmed_email(self, create_pr):
        EmailAddress.objects.create(user=self.user, email="new@test.com", primary=False, verified=False)
        self.user.email = "new@test.com"
        self.user.save()
        self._login()
        response = self.api_client.post(self.create_url, data=self._payload, format="json")
        self.assertEqual(400, response.status_code)
        create_pr.assert_not_called()

    @override_settings(GITHUB_API_TOKEN="test-token")
    @patch("nextcloudappstore.api.v1.views.create_app_certificate_request_pr")
    def test_submit_rejects_registered_app(self, create_pr):
        App.objects.create(id="news", owner=self.user)
        self._login()
        response = self.api_client.post(self.create_url, data=self._payload, format="json")
        self.assertEqual(400, response.status_code)
        create_pr.assert_not_called()

    @override_settings(GITHUB_API_TOKEN="test-token")
    @patch("nextcloudappstore.api.v1.views.create_app_certificate_request_pr")
    def test_submit_rejects_csr_cn_mismatch(self, create_pr):
        payload = dict(self._payload)
        payload["csr"] = _make_csr("other")
        self._login()
        response = self.api_client.post(self.create_url, data=payload, format="json")
        self.assertEqual(400, response.status_code)
        create_pr.assert_not_called()

    @override_settings(GITHUB_API_TOKEN="test-token")
    @patch("nextcloudappstore.api.v1.views.create_app_certificate_request_pr")
    def test_submit_rejects_long_app_id(self, create_pr):
        payload = {
            "app_id": "a" * 33,
            "repository": "https://github.com/example/news",
            "csr": _make_csr("a" * 33),
        }
        self._login()
        response = self.api_client.post(self.create_url, data=payload, format="json")
        self.assertEqual(400, response.status_code)
        create_pr.assert_not_called()

    @override_settings(GITHUB_API_TOKEN="test-token")
    @patch("nextcloudappstore.api.v1.views.create_app_certificate_request_pr")
    def test_submit_rejects_invalid_app_id(self, create_pr):
        for app_id in ("News", "news-app", "news_", "_news", "a"):
            with self.subTest(app_id=app_id):
                payload = {
                    "app_id": app_id,
                    "repository": "https://github.com/example/news",
                    "csr": _make_csr(app_id),
                }
                self._login()
                response = self.api_client.post(self.create_url, data=payload, format="json")
                self.assertEqual(400, response.status_code)
                create_pr.assert_not_called()

    @override_settings(GITHUB_API_TOKEN=None)
    def test_submit_unconfigured_is_server_error(self):
        self._login()
        response = self.api_client.post(self.create_url, data=self._payload, format="json")
        self.assertEqual(500, response.status_code)
