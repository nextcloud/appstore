/**
 * SPDX-FileCopyrightText: 2026 Nextcloud GmbH and Nextcloud contributors
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */

import 'reflect-metadata';
import {PrivateKeyInfo} from '@peculiar/asn1-pkcs8';
import {AsnConvert} from '@peculiar/asn1-schema';
import * as x509 from '@peculiar/x509';
import {
    getCertificateCn,
    InvalidPrivateKeyError,
    signAppId,
} from './signAppId';

function toPem(buffer: ArrayBuffer, label: string): string {
    const bytes = new Uint8Array(buffer);
    let binary = '';
    for (const byte of bytes) {
        binary += String.fromCharCode(byte);
    }
    const b64 = btoa(binary);
    const lines = b64.match(/.{1,64}/g) || [];
    return `-----BEGIN ${label}-----\n${lines.join('\n')}\n-----END ${label}-----\n`;
}

/** Extract the RSAPrivateKey OCTET STRING from a PKCS#8 PrivateKeyInfo PEM. */
function pkcs8ToPkcs1Pem(pkcs8Pem: string): string {
    const [block] = x509.PemConverter.decodeWithHeaders(pkcs8Pem);
    const info = AsnConvert.parse(block.rawData, PrivateKeyInfo);
    const {buffer, byteLength, byteOffset} = info.privateKey;
    return toPem(buffer.slice(byteOffset, byteOffset + byteLength), 'RSA PRIVATE KEY');
}

describe('signAppId', () => {
    it('rejects non-PEM input', async () => {
        try {
            await signAppId('news', 'not-a-key');
            fail('expected InvalidPrivateKeyError');
        } catch (e) {
            expect(e instanceof InvalidPrivateKeyError).toBe(true);
        }
    });

    it('signs the app id with a PKCS#8 private key', async () => {
        const keys = await crypto.subtle.generateKey(
            {
                hash: 'SHA-512',
                modulusLength: 2048,
                name: 'RSASSA-PKCS1-v1_5',
                publicExponent: new Uint8Array([1, 0, 1]),
            },
            true,
            ['sign', 'verify'],
        );
        const pkcs8 = await crypto.subtle.exportKey('pkcs8', keys.privateKey);
        const pem = toPem(pkcs8, 'PRIVATE KEY');
        const appId = 'news';
        const signatureB64 = await signAppId(appId, pem);
        const signature = Uint8Array.from(atob(signatureB64), (c) => c.charCodeAt(0));
        const ok = await crypto.subtle.verify(
            'RSASSA-PKCS1-v1_5',
            keys.publicKey,
            signature,
            new TextEncoder().encode(appId),
        );
        expect(ok).toBe(true);
    }, 30000);

    it('accepts PKCS#1 RSA PRIVATE KEY PEM', async () => {
        const keys = await crypto.subtle.generateKey(
            {
                hash: 'SHA-512',
                modulusLength: 2048,
                name: 'RSASSA-PKCS1-v1_5',
                publicExponent: new Uint8Array([1, 0, 1]),
            },
            true,
            ['sign', 'verify'],
        );
        const pkcs8 = await crypto.subtle.exportKey('pkcs8', keys.privateKey);
        const pkcs1Pem = pkcs8ToPkcs1Pem(toPem(pkcs8, 'PRIVATE KEY'));
        const appId = 'folders';
        const signatureB64 = await signAppId(appId, pkcs1Pem);
        const signature = Uint8Array.from(atob(signatureB64), (c) => c.charCodeAt(0));
        const ok = await crypto.subtle.verify(
            'RSASSA-PKCS1-v1_5',
            keys.publicKey,
            signature,
            new TextEncoder().encode(appId),
        );
        expect(ok).toBe(true);
    }, 30000);
});

describe('getCertificateCn', () => {
    it('returns null for invalid PEM', () => {
        expect(getCertificateCn('nope')).toBeNull();
    });

    it('reads CN from a self-signed certificate', async () => {
        const alg: RsaHashedKeyGenParams = {
            hash: 'SHA-256',
            modulusLength: 2048,
            name: 'RSASSA-PKCS1-v1_5',
            publicExponent: new Uint8Array([1, 0, 1]),
        };
        const keys = await crypto.subtle.generateKey(alg, false, ['sign', 'verify']);
        const cert = await x509.X509CertificateGenerator.createSelfSigned({
            keys,
            name: 'CN=testdummy',
            notAfter: new Date(Date.now() + 3600_000),
            notBefore: new Date(),
            signingAlgorithm: alg,
        });
        expect(getCertificateCn(cert.toString('pem'))).toBe('testdummy');
    }, 30000);
});
