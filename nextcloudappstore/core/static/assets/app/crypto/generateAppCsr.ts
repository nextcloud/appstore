/**
 * SPDX-FileCopyrightText: 2026 Nextcloud GmbH and Nextcloud contributors
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */

import 'reflect-metadata';
import * as x509 from '@peculiar/x509';

// Matches ``id`` in ``api/v1/release/info.xsd`` (max length enforced separately).
const APP_ID_PATTERN = /^[a-z]+[a-z0-9_]*[a-z0-9]+$/;
export const APP_ID_MAX_LENGTH = 32;

export class InvalidAppIdError extends Error {
    constructor(appId: string) {
        super(
            `Invalid app ID "${appId}": must start with a lowercase letter, contain only lowercase letters, digits, and underscores, and not end with an underscore (max ${APP_ID_MAX_LENGTH})`,
        );
        this.name = 'InvalidAppIdError';
    }
}

export interface IAppKeyAndCsr {
    appId: string;
    csrPem: string;
    privateKeyPem: string;
}

function arrayBufferToBase64(buffer: ArrayBuffer): string {
    const bytes = new Uint8Array(buffer);
    let binary = '';
    for (const byte of bytes) {
        binary += String.fromCharCode(byte);
    }
    return btoa(binary);
}

function toPem(buffer: ArrayBuffer, label: string): string {
    const b64 = arrayBufferToBase64(buffer);
    const lines = b64.match(/.{1,64}/g) || [];
    return `-----BEGIN ${label}-----\n${lines.join('\n')}\n-----END ${label}-----\n`;
}

export function isValidAppId(appId: string): boolean {
    return APP_ID_PATTERN.test(appId) && appId.length <= APP_ID_MAX_LENGTH;
}

/**
 * Generates an RSA-4096 key and PKCS#10 CSR equivalent to:
 * openssl req -nodes -newkey rsa:4096 -keyout APP_ID.key -out APP_ID.csr -subj "/CN=APP_ID"
 */
export async function generateAppCsr(appId: string): Promise<IAppKeyAndCsr> {
    if (!isValidAppId(appId)) {
        throw new InvalidAppIdError(appId);
    }

    const alg: RsaHashedKeyGenParams = {
        hash: 'SHA-256',
        modulusLength: 4096,
        name: 'RSASSA-PKCS1-v1_5',
        publicExponent: new Uint8Array([1, 0, 1]),
    };

    const keys = await crypto.subtle.generateKey(alg, true, ['sign', 'verify']);
    const csr = await x509.Pkcs10CertificateRequestGenerator.create({
        keys,
        name: `CN=${appId}`,
        signingAlgorithm: alg,
    });

    const pkcs8 = await crypto.subtle.exportKey('pkcs8', keys.privateKey);
    return {
        appId,
        csrPem: csr.toString('pem'),
        privateKeyPem: toPem(pkcs8, 'PRIVATE KEY'),
    };
}
