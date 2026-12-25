/**
 * SPDX-FileCopyrightText: 2026 Nextcloud GmbH and Nextcloud contributors
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */

import {queryOrThrow, testDom} from '../../dom/Facades';
import {bindGalleryLightbox, Lightbox} from './Lightbox';

const dialogHtml = `
    <dialog class="lightbox">
        <button type="button" class="lightbox-close">x</button>
        <button type="button" class="lightbox-prev">&lt;</button>
        <img class="lightbox-image" alt="">
        <button type="button" class="lightbox-next">&gt;</button>
        <p class="lightbox-counter"></p>
    </dialog>`;

function galleryHtml(screenshots: string[]): string {
    const slides = screenshots
        .map((url) => `<div class="item"><a class="lightbox-trigger" href="${url}"><img src="${url}"></a></div>`)
        .join('');
    return `<div>
        <div class="gallery">
            <div class="item"><iframe title="video"></iframe></div>
            ${slides}
        </div>
        ${dialogHtml}
    </div>`;
}

function image(name: string): string {
    return 'data:image/svg+xml,' + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" id="${name}"/>`);
}

const urls = [image('a'), image('b'), image('c')];

function withGallery(screenshots: string[],
                     callback: (lightbox: Lightbox, dialog: HTMLDialogElement, links: HTMLAnchorElement[]) => void) {
    testDom('body', HTMLBodyElement, galleryHtml(screenshots), (root) => {
        const gallery = queryOrThrow('.gallery', HTMLDivElement, root);
        const dialog = queryOrThrow('dialog', HTMLDialogElement, root);
        const links = Array.from(gallery.querySelectorAll('a')) as HTMLAnchorElement[];
        const lightbox = bindGalleryLightbox(gallery, dialog);
        expect(lightbox).not.toBeNull();
        try {
            callback(lightbox as Lightbox, dialog, links);
        } finally {
            (lightbox as Lightbox).close();
        }
    });
}

function shownImage(dialog: HTMLDialogElement): string {
    return queryOrThrow('.lightbox-image', HTMLImageElement, dialog).getAttribute('src') || '';
}

function counter(dialog: HTMLDialogElement): string {
    return queryOrThrow('.lightbox-counter', HTMLElement, dialog).textContent || '';
}

function press(dialog: HTMLDialogElement, key: string): void {
    dialog.dispatchEvent(new KeyboardEvent('keydown', {key, bubbles: true, cancelable: true}));
}

describe('Screenshot lightbox', () => {

    it('opens on the clicked screenshot, counting screenshots only', () => {
        withGallery(urls, (lightbox, dialog, links) => {
            links[1].click();
            expect(dialog.open).toBe(true);
            expect(lightbox.index).toBe(1);
            expect(shownImage(dialog)).toBe(links[1].href);
            expect(counter(dialog)).toBe('2 / 3');
        });
    });

    it('wraps around when stepping past either end', () => {
        withGallery(urls, (lightbox, dialog, links) => {
            links[2].click();
            queryOrThrow('.lightbox-next', HTMLButtonElement, dialog).click();
            expect(lightbox.index).toBe(0);
            expect(counter(dialog)).toBe('1 / 3');
            queryOrThrow('.lightbox-prev', HTMLButtonElement, dialog).click();
            expect(lightbox.index).toBe(2);
            expect(shownImage(dialog)).toBe(links[2].href);
        });
    });

    it('navigates with the arrow keys', () => {
        withGallery(urls, (lightbox, dialog, links) => {
            links[0].click();
            press(dialog, 'ArrowRight');
            press(dialog, 'ArrowRight');
            expect(lightbox.index).toBe(2);
            press(dialog, 'ArrowLeft');
            expect(lightbox.index).toBe(1);
            expect(counter(dialog)).toBe('2 / 3');
        });
    });

    it('closes on the close button and returns focus to the screenshot', () => {
        // tslint:disable-next-line:variable-name
        withGallery(urls, (_lightbox, dialog, links) => {
            links[1].click();
            queryOrThrow('.lightbox-close', HTMLButtonElement, dialog).click();
            expect(dialog.open).toBe(false);
            expect(document.activeElement).toBe(links[1]);
        });
    });

    it('closes on a click on the backdrop but not on the image', () => {
        // tslint:disable-next-line:variable-name
        withGallery(urls, (_lightbox, dialog, links) => {
            links[0].click();
            queryOrThrow('.lightbox-image', HTMLImageElement, dialog).click();
            expect(dialog.open).toBe(true);
            dialog.click();
            expect(dialog.open).toBe(false);
        });
    });

    it('hides the navigation for a single screenshot', () => {
        withGallery([image('only')], (lightbox, dialog, links) => {
            links[0].click();
            expect(dialog.classList.contains('lightbox-single')).toBe(true);
            press(dialog, 'ArrowRight');
            expect(lightbox.index).toBe(0);
            expect(counter(dialog)).toBe('1 / 1');
        });
    });

    it('is not bound to a gallery with videos only', () => {
        testDom('body', HTMLBodyElement, galleryHtml([]), (root) => {
            const gallery = queryOrThrow('.gallery', HTMLDivElement, root);
            const dialog = queryOrThrow('dialog', HTMLDialogElement, root);
            expect(bindGalleryLightbox(gallery, dialog)).toBeNull();
        });
    });

});
