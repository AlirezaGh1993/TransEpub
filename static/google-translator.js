// =====================================================================
//  google-translator.js  |  ماژول اختصاصی مترجم مستقل گوگل (ضد تداخل ریلود)
// =====================================================================

class GoogleIndependentTranslator {
    constructor() {
        this.targetLang = 'fa';
        this.currentMode = 'original';
        this.isInitialized = false;
        this.isCycling = false;
        this.bannerInterval = null;
        this.bodyObserver = null;
        this._triggerTimer = null;

        // [کلیدی]: در لحظه لود یا ریلود صفحه، کوکی پاک می‌شود تا گوگل صفحه خالی را
        // قبل از آماده شدن کامل اپلیکیشن و فصول ترجمه نکند
        this.clearCookies();
        this.injectAntiBannerStyle();
        this.injectGoogleScript();
        this.enforceBannerSuppression();
        this.bindUI();
    }

    setPersianCookies() {
        const domain = window.location.hostname;
        const cookieVal = `/auto/${this.targetLang}`;
        document.cookie = `googtrans=${cookieVal}; path=/;`;
        if (domain && domain !== 'localhost' && domain !== '127.0.0.1') {
            document.cookie = `googtrans=${cookieVal}; domain=${domain}; path=/;`;
        }
    }

    clearCookies() {
        const domain = window.location.hostname;
        document.cookie = "googtrans=; expires=Thu, 01 Jan 1970 00:00:00 UTC; path=/;";
        if (domain && domain !== 'localhost' && domain !== '127.0.0.1') {
            document.cookie = `googtrans=; expires=Thu, 01 Jan 1970 00:00:00 UTC; domain=${domain}; path=/;`;
        }
    }

    injectAntiBannerStyle() {
        let style = document.getElementById('anti-google-banner-style');
        if (!style) {
            style = document.createElement('style');
            style.id = 'anti-google-banner-style';
            style.textContent = `
                .goog-te-banner-frame,
                iframe.goog-te-banner-frame,
                iframe.skiptranslate,
                body > .skiptranslate,
                #goog-gt-tt,
                .goog-te-balloon-frame {
                    display: none !important;
                    visibility: hidden !important;
                    opacity: 0 !important;
                    height: 0px !important;
                    min-height: 0px !important;
                    max-height: 0px !important;
                    width: 0px !important;
                    border: none !important;
                    margin: 0 !important;
                    padding: 0 !important;
                    position: absolute !important;
                    top: -9999px !important;
                    left: -9999px !important;
                    pointer-events: none !important;
                    z-index: -99999 !important;
                }
                html, body {
                    top: 0px !important;
                    position: static !important;
                    margin-top: 0px !important;
                    padding-top: 0px !important;
                }
                .goog-text-highlight {
                    background: none !important;
                    box-shadow: none !important;
                }
            `;
            document.head.appendChild(style);
        } else if (document.head.lastElementChild !== style) {
            document.head.appendChild(style);
        }
    }

    injectGoogleScript() {
        if (document.getElementById('google-translate-script')) return;

        window.googleTranslateElementInit = () => {
            try {
                new window.google.translate.TranslateElement({
                    pageLanguage: 'auto',
                    includedLanguages: 'fa',
                    autoDisplay: false,
                    multilanguagePage: true
                }, 'google_translate_element');
                this.isInitialized = true;
            } catch (e) {
                console.error("Google Translate Element Init Error:", e);
            }
        };

        const s = document.createElement('script');
        s.id = 'google-translate-script';
        s.src = 'https://translate.google.com/translate_a/element.js?cb=googleTranslateElementInit';
        s.async = true;
        document.head.appendChild(s);
    }

    hideGoogleBanner() {
        this.injectAntiBannerStyle();

        ['html', 'body'].forEach(selector => {
            const el = document.querySelector(selector);
            if (el) {
                if (el.style.top && el.style.top !== '0px') el.style.setProperty('top', '0px', 'important');
                if (el.style.position && el.style.position !== 'static') el.style.setProperty('position', 'static', 'important');
                if (el.style.marginTop && el.style.marginTop !== '0px') el.style.setProperty('margin-top', '0px', 'important');
            }
        });

        const frameSelectors = [
            '.goog-te-banner-frame',
            'iframe.goog-te-banner-frame',
            'iframe.skiptranslate',
            '.goog-te-balloon-frame',
            '#goog-gt-tt'
        ];

        document.querySelectorAll(frameSelectors.join(', ')).forEach(frame => {
            if (frame.style.display !== 'none') {
                frame.style.setProperty('display', 'none', 'important');
                frame.style.setProperty('visibility', 'hidden', 'important');
                frame.style.setProperty('height', '0px', 'important');
            }
        });

        document.querySelectorAll('body > .skiptranslate').forEach(div => {
            if (div.id !== 'google_translate_element' && !div.contains(document.getElementById('google_translate_element'))) {
                if (div.style.display !== 'none') {
                    div.style.setProperty('display', 'none', 'important');
                    div.style.setProperty('height', '0px', 'important');
                }
            }
        });
    }

    enforceBannerSuppression() {
        if (this.bannerInterval) clearInterval(this.bannerInterval);
        this.bannerInterval = setInterval(() => this.hideGoogleBanner(), 2000);

        if (window.MutationObserver) {
            if (this.bodyObserver) this.bodyObserver.disconnect();
            this.bodyObserver = new MutationObserver(() => {
                if (document.body && (document.body.style.top !== '0px' && document.body.style.top !== '')) {
                    this.hideGoogleBanner();
                }
            });
            const attach = () => {
                this.bodyObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['style'] });
                if (document.body) {
                    this.bodyObserver.observe(document.body, { attributes: true, attributeFilter: ['style'] });
                }
            };
            if (document.readyState === 'loading') {
                document.addEventListener('DOMContentLoaded', attach);
            } else {
                attach();
            }
        }
    }

    bindUI() {
        const setup = () => {
            const btnOriginal = document.getElementById('gt-btn-original');
            const btnTranslate = document.getElementById('gt-btn-translate');
            const btnRestart = document.getElementById('gt-btn-restart');
            if (btnOriginal && btnTranslate) {
                btnOriginal.addEventListener('click', () => this.showOriginal());
                btnTranslate.addEventListener('click', () => this.translateToPersian());
                if (btnRestart) btnRestart.addEventListener('click', () => this.restartCycle());
                this.updateUIButtons();
                return true;
            }
            return false;
        };
        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', () => setup());
        } else {
            if (!setup()) setTimeout(setup, 500);
        }
    }

    updateUIButtons() {
        const btnOriginal = document.getElementById('gt-btn-original');
        const btnTranslate = document.getElementById('gt-btn-translate');
        if (!btnOriginal || !btnTranslate) return;

        if (this.currentMode === 'original') {
            btnOriginal.style.backgroundColor = '#4a5568';
            btnOriginal.style.color = '#fff';
            btnTranslate.style.backgroundColor = '';
            btnTranslate.style.color = '';
        } else {
            btnTranslate.style.backgroundColor = '#2b6cb0';
            btnTranslate.style.color = '#fff';
            btnOriginal.style.backgroundColor = '';
            btnOriginal.style.color = '';
        }
    }

    showOriginal() {
        this.currentMode = 'original';
        if (this._triggerTimer) {
            clearInterval(this._triggerTimer);
            this._triggerTimer = null;
        }
        this.clearCookies();
        try {
            const iframe = document.querySelector('iframe.goog-te-banner-frame, iframe.skiptranslate');
            if (iframe && iframe.contentDocument) {
                const restoreBtn = iframe.contentDocument.querySelector('button[id*="restore"], #\\:1\\.restore');
                if (restoreBtn) restoreBtn.click();
            }
        } catch (e) {}

        const select = document.querySelector('.goog-te-combo');
        if (select) {
            select.value = '';
            select.dispatchEvent(new Event('change', { bubbles: true }));
        }

        if (window.app && typeof window.app.revertEditorToOriginal === 'function') {
            window.app.revertEditorToOriginal();
        }
        this.updateUIButtons();
        this.hideGoogleBanner();
        const badge = document.getElementById('badge-text');
        if (badge) badge.textContent = "📄 حالت نمایش متن اصلی فعال شد.";
    }

    translateToPersian() {
        this.currentMode = 'translate';
        this.setPersianCookies();

        if (this._triggerTimer) {
            clearInterval(this._triggerTimer);
            this._triggerTimer = null;
        }

        const trigger = () => {
            const select = document.querySelector('.goog-te-combo');
            // اطمینان از اینکه ویجت گوگل کاملاً ساخته شده و گزینه 'fa' در آن بارگذاری شده است
            if (select && select.options && Array.from(select.options).some(opt => opt.value === this.targetLang)) {
                if (select.value === this.targetLang) {
                    select.value = '';
                    select.dispatchEvent(new Event('change', { bubbles: true }));
                }
                select.value = this.targetLang;
                select.dispatchEvent(new Event('change', { bubbles: true }));
                return true;
            }
            return false;
        };

        if (!trigger()) {
            let tries = 0;
            this._triggerTimer = setInterval(() => {
                tries++;
                if (trigger() || tries > 40) {
                    clearInterval(this._triggerTimer);
                    this._triggerTimer = null;
                }
            }, 250);
        }

        this.updateUIButtons();
        this.hideGoogleBanner();
        const badge = document.getElementById('badge-text');
        if (badge) badge.textContent = "🌐 در حال ترجمه به زبان فارسی...";
    }

    async restartCycle() {
        if (this.isCycling) return;
        this.isCycling = true;

        try {
            const badge = document.getElementById('badge-text');
            if (badge) badge.textContent = "🔄 بازگشت به متن اصلی و شروع مجدد...";
            this.showOriginal();
            await new Promise(resolve => setTimeout(resolve, 500));
            this.translateToPersian();
            if (window.app && window.app.autoTranslateActive) {
                window.app.startObservationOfDetector();
            }
        } finally {
            setTimeout(() => {
                this.isCycling = false;
                this.hideGoogleBanner();
            }, 1200);
        }
    }
}

window.googleTranslator = new GoogleIndependentTranslator();