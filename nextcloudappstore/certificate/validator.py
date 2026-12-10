"""
SPDX-FileCopyrightText: 2017 Nextcloud GmbH and Nextcloud contributors
SPDX-License-Identifier: AGPL-3.0-or-later
"""

import logging
from base64 import b64decode

import pem
from cryptography import x509 as crypto_x509
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from django.conf import settings  # type: ignore
from OpenSSL.crypto import (
    FILETYPE_PEM,
    X509,
    X509Store,
    X509StoreContext,
    X509StoreFlags,
    load_certificate,
)
from rest_framework.exceptions import ValidationError

logger = logging.getLogger(__name__)


def has_same_public_key(first: str, second: str) -> bool:
    """
    Whether two PEM certificates contain the same public key. Returns False
    if either one cannot be parsed.
    """
    try:
        keys = [
            crypto_x509.load_pem_x509_certificate(cert.replace("\r", "").strip().encode())
            .public_key()
            .public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
            for cert in (first, second)
        ]
    except (ValueError, UnsupportedAlgorithm):
        return False
    return keys[0] == keys[1]


def normalize_certificate(certificate: str) -> str:
    """
    The first certificate of a PEM text, re-encoded on its own, so that nothing
    else pasted with it (e.g. a private key) is stored. Raises ValueError if it
    cannot be parsed.
    """
    cert = crypto_x509.load_pem_x509_certificate(certificate.replace("\r", "").strip().encode())
    return cert.public_bytes(serialization.Encoding.PEM).decode().strip()


def certificate_info(certificate: str) -> dict:
    """
    Expiry date, serial number and SHA-256 fingerprint of the public key of a
    PEM certificate, for display. Raises ValueError if it cannot be parsed.
    """
    cert = crypto_x509.load_pem_x509_certificate(certificate.replace("\r", "").strip().encode())
    try:
        public_key = cert.public_key()
    except UnsupportedAlgorithm as e:
        raise ValueError(str(e)) from e
    key = public_key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    digest = hashes.Hash(hashes.SHA256())
    digest.update(key)
    return {
        "expires": cert.not_valid_after_utc,
        "serial": format(cert.serial_number, "X"),
        "key_fingerprint": digest.finalize().hex(":"),
    }


class CertificateConfiguration:
    def __init__(self) -> None:
        self.digest = settings.CERTIFICATE_DIGEST


class InvalidSignatureException(ValidationError):
    pass


class InvalidCertificateException(ValidationError):
    pass


class CertificateAppIdMismatchException(ValidationError):
    pass


class CertificateValidator:
    """
    Certificate validator that supports RSA certificates with SHA512 signatures.
    Uses cryptography package instead of deprecated pyopenssl functions.
    """

    def __init__(self, config: CertificateConfiguration) -> None:
        self.config = config

    def validate_signature(self, certificate: str, signature: str, data: bytes) -> None:
        """
        Tests if a value is a valid certificate using SHA512
        :param certificate: the certificate to use as string
        :param signature: the signature base64 encoded string to test
        :param data: the binary file content that was signed
        :raises: InvalidSignatureException if the signature is invalid
        :return: None
        """
        cert = self._to_cert(certificate)
        err_msg = "Signature is invalid"

        try:
            # Convert OpenSSL certificate to cryptography certificate
            crypto_cert = crypto_x509.load_pem_x509_certificate(
                cert.to_cryptography().public_bytes(serialization.Encoding.PEM)
            )

            # Type check to ensure we have an RSA public key
            public_key = crypto_cert.public_key()
            if not isinstance(public_key, RSAPublicKey):
                raise InvalidSignatureException(f"{err_msg}: Only RSA keys are supported")

            # Only SHA512 is supported for RSA keys
            public_key.verify(b64decode(signature.encode()), data, padding.PKCS1v15(), hashes.SHA512())
        except Exception as e:
            raise InvalidSignatureException(f"{err_msg}: {str(e)}")

    def validate_certificate(self, certificate: str, chain: str, crl: str | None = None) -> None:
        """
        Tests if a certificate has been signed by the chain, is not revoked
        and has not yet been expired.
        :param certificate: the certificate to test as string
        :param chain: the certificate chain file content as string
        :param crl: the certificate revocation list file content as string
        :raises: InvalidCertificateException if the certificate is invalid
        :return: None
        """
        # root and intermediary certificate need to be split
        cas = pem.parse(chain.encode())
        store = X509Store()
        for ca in cas:
            store.add_cert(self._to_cert(str(ca)))

        cert = self._to_cert(certificate)

        if crl:
            # Use cryptography to load CRL instead of deprecated OpenSSL load_crl
            crypto_crl = crypto_x509.load_pem_x509_crl(crl.encode())
            store.set_flags(X509StoreFlags.CRL_CHECK)
            store.add_crl(crypto_crl)  # cryptography CRL is compatible with OpenSSL store

        ctx = X509StoreContext(store, cert)
        err_msg = "Certificate is invalid"

        try:
            ctx.verify_certificate()
        except Exception as e:
            raise InvalidCertificateException(f"{err_msg}: {str(e)}")

    def get_cn(self, certificate: str) -> str:
        """
        Extracts the CN from a certificate and removes the leading
        slash, e.g. /news should return news
        :param certificate: certificate
        :return: the certificate's subject without the leading slash
        """
        cert = self._to_cert(certificate)
        return cert.get_subject().CN

    @staticmethod
    def get_csr_cn(csr: str) -> str:
        """
        Extracts the CN from a PEM certificate signing request.
        :param csr: PEM-encoded CSR
        :return: the CSR's common name
        :raises InvalidCertificateException: if the CSR is invalid or has no CN
        """
        try:
            request = crypto_x509.load_pem_x509_csr(csr.encode())
        except Exception as e:
            raise InvalidCertificateException(f"Invalid certificate signing request: {str(e)}")
        attrs = request.subject.get_attributes_for_oid(crypto_x509.NameOID.COMMON_NAME)
        if not attrs:
            raise InvalidCertificateException("CSR has no common name")
        value = attrs[0].value
        return value.decode() if isinstance(value, bytes) else value

    def validate_app_id(self, certificate: str, app_id: str) -> None:
        """
        Validates if the CN matches the app id
        :param certificate: app certificate
        :param app_id: the app id
        :raises CertificateAppIdMismatchException: if the app id and cert CN do
        not match
        :return: None
        """
        cn = self.get_cn(certificate)
        if cn != app_id:
            msg = f"App id {app_id} does not match cert CN {cn}"
            raise CertificateAppIdMismatchException(msg)

    def _to_cert(self, certificate: str) -> X509:
        try:
            return load_certificate(FILETYPE_PEM, certificate.encode())
        except Exception as e:
            msg = "{}: {}".format("Invalid certificate", str(e))
            raise InvalidCertificateException(msg)
