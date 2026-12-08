/**
 * SPDX-FileCopyrightText: 2026 Nextcloud GmbH and Nextcloud contributors
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */

export class MissingAppIdError extends Error {
    constructor() {
        super('Could not determine app ID from the certificate');
        this.name = 'MissingAppIdError';
    }
}
