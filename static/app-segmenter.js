// =====================================================================
//  app-segmenter.js  |  رابط سبک بخش‌بندی و پیش‌پردازش (متصل به هسته Go)
// =====================================================================

Object.assign(EpubTranslatorApp.prototype, {

    async callGoEngine(endpoint, payload, timeoutMs = 1500) {
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), timeoutMs);
        try {
            const res = await fetch(`${this.goEngineUrl}/${endpoint}`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload),
                signal: controller.signal
            });
            clearTimeout(timer);
            if (!res.ok) return null;
            return await res.json();
        } catch (e) {
            clearTimeout(timer);
            return null;
        }
    },

    // [اصلاح‌شده]: معادل JS تابع RemoveTranslationBlockers هسته Go —
    // در زمان خاموش بودن Go، کلاس‌ها/صفات مسدودکننده ترجمه در مرورگر حذف می‌شوند
    stripTranslationBlockersFallback(htmlContent) {
        const parser = new DOMParser();
        const doc = parser.parseFromString(htmlContent, "text/html");
        const root = doc.body || doc.documentElement;
        if (!root) return htmlContent;

        const blockedClasses = ['skiptranslate', 'notranslate', 'goog-te-menu', 'goog-te-banner-frame', 'translated-ltr'];
        const blockedAttrs = ['translate', 'data-translate', 'data-i18n', 'data-google-container', 'data-lib-translated'];

        const cleanElement = (el) => {
            if (el.classList) {
                blockedClasses.forEach(cls => el.classList.remove(cls));
                if (typeof el.className === 'string' && el.className.trim() === '') {
                    el.removeAttribute('class');
                }
            }
            blockedAttrs.forEach(attr => {
                if (el.hasAttribute && el.hasAttribute(attr)) {
                    el.removeAttribute(attr);
                }
            });
        };

        cleanElement(root);
        root.querySelectorAll('*').forEach(cleanElement);

        return root.innerHTML;
    },

    async prepareChapterViaGo(rawHTML, chapterTitle, enableSplitting, maxLimit = 25000) {
        const goRes = await this.callGoEngine('prepare-chapter', {
            html: rawHTML,
            chapter_title: chapterTitle || "",
            enable_splitting: Boolean(enableSplitting),
            max_limit: maxLimit
        }, 2500);

        if (goRes && goRes.success && Array.isArray(goRes.segments)) {
            return { title: goRes.title || chapterTitle, segments: goRes.segments };
        }

        // فال‌بک سبک در صورت خاموش بودن هسته Go
        const parser = new DOMParser();
        const doc = parser.parseFromString(rawHTML, "text/html");
        let resolvedTitle = chapterTitle;
        if (!resolvedTitle) {
            const tEl = doc.querySelector('title');
            if (tEl && tEl.textContent.trim()) {
                const cT = tEl.textContent.trim();
                if (!['untitled', 'chapter'].includes(cT.toLowerCase())) resolvedTitle = cT;
            }
        }
        let bodyContent = doc.body ? doc.body.innerHTML : rawHTML;

        // [اصلاح‌شده]: حذف تگ‌های مزاحم مترجم در مسیر fallback
        bodyContent = this.stripTranslationBlockersFallback(bodyContent);

        if (resolvedTitle && !/<h[12][\s>]/i.test(bodyContent)) {
            bodyContent = `<h1 id="injected-toc-header" data-toc-header="true" class="injected-toc-header">${resolvedTitle}</h1>` + bodyContent;
        }
        const segments = (enableSplitting && bodyContent.length > maxLimit)
            ? this.splitChapterFallback(bodyContent, maxLimit)
            : [bodyContent];

        return { title: resolvedTitle, segments };
    },

    async splitAdaptiveViaGo(rawHTML, maxLimit) {
        const goRes = await this.callGoEngine('split-adaptive', {
            html: rawHTML,
            max_limit: maxLimit
        }, 2500);

        if (goRes && goRes.success && Array.isArray(goRes.segments)) {
            return goRes.segments;
        }
        return this.splitChapterFallback(rawHTML, maxLimit);
    },

    splitChapterFallback(htmlContent, maxLimit = 25000) {
        const parser = new DOMParser();
        const doc = parser.parseFromString(htmlContent, "text/html");
        const body = doc.body || doc.documentElement;
        const segments = [];
        let current = "";

        Array.from(body.childNodes).forEach(node => {
            const part = node.nodeType === Node.ELEMENT_NODE ? node.outerHTML : (node.textContent || "");
            if (!part.trim()) return;
            if (current.length + part.length > maxLimit && current.length > 0) {
                segments.push(current);
                current = part;
            } else {
                current += (current ? "\n" : "") + part;
            }
        });
        if (current) segments.push(current);
        return segments.length ? segments : [htmlContent];
    }
});