/**
 * SPDX-FileCopyrightText: 2026 Nextcloud GmbH and Nextcloud contributors
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */

import 'reflect-metadata';
import {PrivateKey, PrivateKeyInfo, Version} from '@peculiar/asn1-pkcs8';
import {rsaEncryption, RSAPrivateKey} from '@peculiar/asn1-rsa';
import {AsnConvert} from '@peculiar/asn1-schema';
import * as x509 from '@peculiar/x509';

export class InvalidPrivateKeyError extends Error {
    constructor(message: string = 'Not a valid RSA private key PEM') {
        super(message);
        this.name = 'InvalidPrivateKeyError';
    }
}

export class MissingAppIdError extends Error {
    constructor() {
        super('Could not determine app ID from the certificate');
        this.name = 'MissingAppIdError';
    }
}

const SIGN_ALG: RsaHashedImportParams = {
    hash: 'SHA-512',
    name: 'RSASSA-PKCS1-v1_5',
};

/** Wrap PKCS#1 RSAPrivateKey DER in a PKCS#8 PrivateKeyInfo for Web Crypto. */
function wrapPkcs1InPkcs8(pkcs1: Uint8Array): ArrayBuffer {
    try {
        AsnConvert.parse(pkcs1, RSAPrivateKey);
    } catch {
        throw new InvalidPrivateKeyError();
    }
    const info = new PrivateKeyInfo({
        privateKey: new PrivateKey(
            pkcs1.buffer.slice(pkcs1.byteOffset, pkcs1.byteOffset + pkcs1.byteLength),
        ),
        privateKeyAlgorithm: rsaEncryption,
        version: Version.v1,
    });
    return AsnConvert.serialize(info);
}

function privateKeyPemToPkcs8(pem: string): ArrayBuffer {
    let blocks: Array<{type: string; rawData: ArrayBuffer}>;
    try {
        blocks = x509.PemConverter.decodeWithHeaders(pem);
    } catch {
        throw new InvalidPrivateKeyError();
    }
    if (blocks.length === 0) {
        throw new InvalidPrivateKeyError();
    }
    const {type, rawData} = blocks[0];
    if (type === 'PRIVATE KEY') {
        return rawData;
    }
    if (type === 'RSA PRIVATE KEY') {
        return wrapPkcs1InPkcs8(new Uint8Array(rawData));
    }
    throw new InvalidPrivateKeyError();
}

/**
 * Read the CN from a PEM certificate. Matches server-side CertificateValidator.get_cn.
 */
export function getCertificateCn(certificatePem: string): string | null {
    try {
        const cert = new x509.X509Certificate(certificatePem.trim());
        const cns = cert.subjectName.getField('CN');
        return cns.length > 0 ? cns[0] : null;
    } catch {
        return null;
    }
}

/**
 * Sign the app ID with an RSA private key, equivalent to:
 * echo -n "APP_ID" | openssl dgst -sha512 -sign APP_ID.key | openssl base64
 *
 * DER key material is zeroed after import; the PEM string is owned by the caller.
 */
export async function signAppId(appId: string, privateKeyPem: string): Promise<string> {
    if (!appId) {
        throw new MissingAppIdError();
    }
    const pkcs8 = new Uint8Array(privateKeyPemToPkcs8(privateKeyPem));
    try {
        let key: CryptoKey;
        try {
            key = await crypto.subtle.importKey(
                'pkcs8',
                pkcs8,
                SIGN_ALG,
                false,
                ['sign'],
            );
        } catch {
            throw new InvalidPrivateKeyError();
        }
        const signature = await crypto.subtle.sign(
            SIGN_ALG.name,
            key,
            new TextEncoder().encode(appId),
        );
        const bytes = new Uint8Array(signature);
        let binary = '';
        for (const byte of bytes) {
            binary += String.fromCharCode(byte);
        }
        return btoa(binary);
    } finally {
        pkcs8.fill(0);
    }
}
