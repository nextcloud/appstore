/**
 * SPDX-FileCopyrightText: 2017 Nextcloud GmbH and Nextcloud contributors
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */

import {
    getCertificateCn,
    InvalidPrivateKeyError,
    signAppId,
} from '../../crypto/signAppId';
import {idOrThrow, ready} from '../../dom/Facades';
import {scanForm} from '../../forms/HtmlForm';
import {CertValidator} from '../../forms/validators/CertValidator';
import {IValidator} from '../../forms/validators/IValidator';
import {scanTranslations, Translator} from '../../l10n/Translator';
import {AppRegisterForm} from '../forms/AppRegisterForm';

ready.then(() => {
    const formElement = idOrThrow('app-register-form', HTMLFormElement);
    const formMeta = scanForm(formElement);
    const validators = new Map<string, IValidator[]>();
    validators.set('certificate', [new CertValidator()]);
    const translations = scanTranslations(formElement);
    const translator = new Translator(translations);
    const form = new AppRegisterForm(formMeta, validators, translator);
    form.bindListeners();

    const certificateInput = idOrThrow('id_certificate', HTMLTextAreaElement);
    const signatureInput = idOrThrow('id_signature', HTMLTextAreaElement);
    const button = idOrThrow('sign-with-key', HTMLButtonElement);
    const errorMsg = idOrThrow('sign-error', HTMLElement);
    const successMsg = idOrThrow('sign-success', HTMLElement);

    function hideMessages(): void {
        errorMsg.hidden = true;
        successMsg.hidden = true;
        errorMsg.textContent = '';
        successMsg.textContent = '';
    }

    function showError(message: string): void {
        successMsg.hidden = true;
        errorMsg.textContent = message;
        errorMsg.hidden = false;
    }

    function showSuccess(message: string): void {
        errorMsg.hidden = true;
        successMsg.textContent = message;
        successMsg.hidden = false;
    }

    async function signWithFile(file: File): Promise<void> {
        hideMessages();
        const appId = getCertificateCn(certificateInput.value);
        if (!appId) {
            showError(translator.get('msg-empty-app-id'));
            return;
        }

        button.disabled = true;
        button.classList.add('btn-loading');
        try {
            const signature = await signAppId(appId, await file.text());
            signatureInput.value = signature;
            signatureInput.dispatchEvent(new Event('change', {bubbles: true}));
            showSuccess(translator.get('msg-sign-success'));
        } catch (e) {
            if (e instanceof InvalidPrivateKeyError) {
                showError(translator.get('msg-invalid-private-key'));
            } else {
                showError(translator.get('msg-sign-failed'));
            }
        } finally {
            button.disabled = false;
            button.classList.remove('btn-loading');
        }
    }

    button.addEventListener('click', () => {
        hideMessages();
        if (!certificateInput.value.trim()) {
            showError(translator.get('msg-empty-certificate'));
            return;
        }
        if (!getCertificateCn(certificateInput.value)) {
            showError(translator.get('msg-empty-app-id'));
            return;
        }

        const fileInput = document.createElement('input');
        fileInput.type = 'file';
        fileInput.accept = '.key,.pem,text/plain';
        fileInput.addEventListener('change', () => {
            const file = fileInput.files && fileInput.files[0];
            fileInput.value = '';
            if (file) {
                void signWithFile(file);
            }
        });
        fileInput.click();
    });
});
