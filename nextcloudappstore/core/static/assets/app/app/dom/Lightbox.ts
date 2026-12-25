/**
 * SPDX-FileCopyrightText: 2026 Nextcloud GmbH and Nextcloud contributors
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */

import {queryAll, queryOrThrow} from '../../dom/Facades';

const SWIPE_THRESHOLD_PX = 50;

/**
 * Modal viewer that shows one screenshot at a time, scaled to fit the
 * viewport, and steps through all screenshots of the gallery.
 */
export class Lightbox {
    private current = 0;
    private trigger: HTMLElement | null = null;
    private touchStartX = 0;
    private touchStartY = 0;
    private readonly image: HTMLImageElement;
    private readonly counter: HTMLElement;

    constructor(private readonly dialog: HTMLDialogElement,
                private readonly urls: string[]) {
        this.image = queryOrThrow('.lightbox-image', HTMLImageElement, dialog);
        this.counter = queryOrThrow('.lightbox-counter', HTMLElement, dialog);
        dialog.classList.toggle('lightbox-single', urls.length < 2);

        queryOrThrow('.lightbox-close', HTMLButtonElement, dialog)
            .addEventListener('click', () => this.close());
        queryOrThrow('.lightbox-prev', HTMLButtonElement, dialog)
            .addEventListener('click', () => this.previous());
        queryOrThrow('.lightbox-next', HTMLButtonElement, dialog)
            .addEventListener('click', () => this.next());

        // the dialog itself is the backdrop area around the image and controls
        dialog.addEventListener('click', (event: MouseEvent) => {
            if (event.target === dialog) {
                this.close();
            }
        });
        dialog.addEventListener('keydown', (event: KeyboardEvent) => {
            if (event.key === 'ArrowLeft') {
                event.preventDefault();
                this.previous();
            } else if (event.key === 'ArrowRight') {
                event.preventDefault();
                this.next();
            }
        });
        // the browser closes the dialog by itself on Escape
        dialog.addEventListener('close', () => this.restoreFocus());
        dialog.addEventListener('touchstart', (event: TouchEvent) => {
            this.touchStartX = event.changedTouches[0].clientX;
            this.touchStartY = event.changedTouches[0].clientY;
        }, {passive: true});
        dialog.addEventListener('touchend', (event: TouchEvent) => {
            const dx = event.changedTouches[0].clientX - this.touchStartX;
            const dy = event.changedTouches[0].clientY - this.touchStartY;
            if (Math.abs(dx) >= SWIPE_THRESHOLD_PX && Math.abs(dx) > Math.abs(dy)) {
                if (dx < 0) {
                    this.next();
                } else {
                    this.previous();
                }
            }
        }, {passive: true});
    }

    get index(): number {
        return this.current;
    }

    /**
     * @param index position of the screenshot to show first
     * @param trigger element that receives the focus again once the
     * lightbox is closed
     */
    public open(index: number, trigger: HTMLElement | null = null): void {
        this.trigger = trigger;
        this.show(index);
        if (!this.dialog.open) {
            this.dialog.showModal();
        }
    }

    public close(): void {
        if (this.dialog.open) {
            this.dialog.close();
        }
        this.restoreFocus();
    }

    public next(): void {
        this.show(this.current + 1);
    }

    public previous(): void {
        this.show(this.current - 1);
    }

    private restoreFocus(): void {
        if (this.trigger) {
            this.trigger.focus();
            this.trigger = null;
        }
    }

    private show(index: number): void {
        const count = this.urls.length;
        this.current = ((index % count) + count) % count;
        this.image.src = this.urls[this.current];
        this.counter.textContent = `${this.current + 1} / ${count}`;
    }
}

/**
 * Opens the lightbox when a screenshot link inside the gallery is clicked.
 * Video slides have no such link and keep their inline player.
 * @returns the lightbox, or null if the gallery contains no screenshots
 */
export function bindGalleryLightbox(gallery: Element,
                                    dialog: HTMLDialogElement): Lightbox | null {
    const links = queryAll('a.lightbox-trigger', gallery) as HTMLAnchorElement[];
    if (links.length === 0) {
        return null;
    }
    const lightbox = new Lightbox(dialog, links.map((link) => link.href));
    links.forEach((link, index) => {
        link.addEventListener('click', (event: MouseEvent) => {
            event.preventDefault();
            lightbox.open(index, link);
        });
    });
    return lightbox;
}
