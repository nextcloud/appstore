/**
 * SPDX-FileCopyrightText: 2017 Nextcloud GmbH and Nextcloud contributors
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */

import {apiRequest, HttpMethod} from '../../api/Request';
import {idOrThrow} from '../../dom/Facades';
import {AjaxForm} from '../../forms/AjaxForm';
import {FormField, HtmlForm} from '../../forms/HtmlForm';
import {Translator} from '../../l10n/Translator';
import {Maybe} from '../../Utils';

export interface IUploadedRelease {
    appId: string;
    version: string;
    nightly: boolean;
    replaced: boolean;
}

export class AppUploadForm extends AjaxForm<IUploadedRelease> {
    private readonly url: string;
    private readonly replacedMessage: HTMLElement;

    constructor(form: HtmlForm, translator: Translator) {
        super(form, new Map(), translator);
        this.url = form.form.action;
        this.replacedMessage = idOrThrow('release-replaced-msg', HTMLElement);
    }

    protected submit(form: HtmlForm): Promise<IUploadedRelease> {
        this.replacedMessage.hidden = true;
        this.replacedMessage.innerText = '';
        const values = form.fields;
        const download = new Maybe<FormField>(values.get('download'));
        const signature = new Maybe<FormField>(values.get('signature'));
        const nightly = new Maybe<FormField>(values.get('nightly'));
        const data = {
            data: {
                download: download
                    .map((field) => field.value.trim())
                    .orElse(''),
                nightly: nightly
                    .map((field) => {
                        return field instanceof HTMLInputElement &&
                            field.checked;
                    })
                    .orElse(false),
                signature: signature
                    .map((field) => field.value.trim())
                    .orElse(''),
            },
            method: HttpMethod.POST,
            url: this.url,
        };
        return apiRequest<IUploadedRelease>(data, this.findCsrfToken())
            .then((release) => {
                if (release.replaced) {
                    this.replacedMessage.innerText = this.translator
                        .get('msg-release-replaced')
                        .replace('{version}', release.version);
                    this.replacedMessage.hidden = false;
                }
                return release;
            });
    }

}
