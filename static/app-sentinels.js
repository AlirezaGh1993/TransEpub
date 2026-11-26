// =====================================================================
//  app-sentinels.js  |  سنتینل‌ها و ممیزی بلادرنگ (متصل به هسته Go)
// =====================================================================

Object.assign(EpubTranslatorApp.prototype, {

    injectSentinels() {
        this.editor.querySelectorAll('.sentinel-node').forEach(s => s.remove());

        const dStart = document.createElement('div');
        dStart.id = "detector-start";
        dStart.className = "sentinel-node notranslate-block";
        dStart.textContent = this.detectorTexts.start;
        this.editor.insertBefore(dStart, this.editor.firstChild);

        const dEnd = document.createElement('div');
        dEnd.id = "detector-end";
        dEnd.className = "sentinel-node notranslate-block";
        dEnd.textContent = this.detectorTexts.end;
        this.editor.appendChild(dEnd);

        const totalConfigured = parseInt(this.sentinelCount) || 2;
        const intermediateCount = Math.max(0, Math.min(4, totalConfigured - 2));

        if (intermediateCount > 0) {
            const textBlocks = Array.from(this.editor.querySelectorAll('p, li, blockquote, h1, h2, h3, h4, h5, h6'))
                .filter(el => !el.classList.contains('sentinel-node') && el.textContent.trim().length > 15);

            if (textBlocks.length >= intermediateCount) {
                const step = Math.floor(textBlocks.length / (intermediateCount + 1));
                for (let i = 1; i <= intermediateCount; i++) {
                    const targetElement = textBlocks[Math.min(textBlocks.length - 1, i * step)];
                    if (targetElement && targetElement.parentNode) {
                        const dMid = document.createElement('div');
                        dMid.id = `detector-mid-${i}`;
                        dMid.className = "sentinel-node notranslate-block";
                        dMid.setAttribute('data-sentinel-index', i);
                        dMid.textContent = `Translate-Check-Mid-${i}`;
                        targetElement.parentNode.insertBefore(dMid, targetElement);
                    }
                }
            }
        }
    },

    async auditTranslationCompleteness() {
        const detStart = document.getElementById('detector-start');
        const detEnd = document.getElementById('detector-end');
        const midEls = Array.from(this.editor.querySelectorAll('[id^="detector-mid-"]'));
        const headerEl = this.editor.querySelector('#injected-toc-header');

        const textBlocks = Array.from(this.editor.querySelectorAll('p, li, blockquote, h1, h2, h3, h4, h5, h6'))
            .filter(el => !el.classList.contains('sentinel-node') && el.id !== 'detector-start' && el.id !== 'detector-end' && el.textContent.trim().length > 10);

        // ارسال پکیج سبک به هسته Go برای تحلیل نانوثانیه‌ای
        const payload = {
            start_text: detStart ? detStart.textContent : "",
            end_text: detEnd ? detEnd.textContent : "",
            expected_start: this.detectorTexts.start,
            expected_end: this.detectorTexts.end,
            mid_texts: midEls.map(m => m.textContent || ""),
            header_text: headerEl ? headerEl.textContent : "",
            full_text: this.editor.textContent || "",
            nudge_attempts: this.nudgeAttempts || 0,
            blocks: textBlocks.map((el, idx) => ({
                index: idx,
                tag: el.tagName.toLowerCase(),
                text: el.textContent || ""
            }))
        };

        const goAudit = await this.callGoEngine('audit-live', payload, 1200);
        if (goAudit !== null) {
            const nodes = [];
            if (goAudit.nudge_header && headerEl) nodes.push(headerEl);
            if (Array.isArray(goAudit.untranslated_indices)) {
                goAudit.untranslated_indices.forEach(idx => {
                    if (textBlocks[idx]) nodes.push(textBlocks[idx]);
                });
            }
            return {
                isComplete: Boolean(goAudit.is_complete),
                reason: goAudit.reason || "",
                untranslatedNodes: nodes
            };
        }

        // فال‌بک سبک در صورت قطع بودن Go
        if (!detStart || !/[\u0600-\u06FF]/.test(detStart.textContent)) {
            return { isComplete: false, reason: 'سنتینل آغازین هنوز ترجمه نشده است', untranslatedNodes: [] };
        }
        if (!detEnd || !/[\u0600-\u06FF]/.test(detEnd.textContent)) {
            return { isComplete: false, reason: 'سنتینل پایانی هنوز ترجمه نشده است', untranslatedNodes: [] };
        }
        return { isComplete: true, untranslatedNodes: [] };
    },

    async cleanEditorHtmlForSave(rawEditorHtml) {
        const goRes = await this.callGoEngine('clean-for-save', { html: rawEditorHtml }, 2000);
        if (goRes && goRes.success) {
            return {
                cleanedHtml: goRes.cleaned_html,
                extractedTitle: goRes.extracted_title || ""
            };
        }

        // فال‌بک محلی
        const tempDiv = document.createElement('div');
        tempDiv.innerHTML = rawEditorHtml;
        tempDiv.querySelectorAll('a[data-original-href]').forEach(link => {
            link.setAttribute('href', link.getAttribute('data-original-href'));
            link.removeAttribute('data-original-href');
        });
        tempDiv.querySelectorAll('.sentinel-node').forEach(s => s.remove());
        const hEl = tempDiv.querySelector('#injected-toc-header, [data-toc-header], h1, h2, h3');
        const extracted = hEl ? hEl.textContent.trim().replace(/^[\s📄]+/, '').substring(0, 200) : "";
        return { cleanedHtml: tempDiv.innerHTML, extractedTitle: extracted };
    },

    nudgeUntranslatedElements(untranslatedNodes) {
        if (!untranslatedNodes || untranslatedNodes.length === 0) return;
        const firstNode = untranslatedNodes[0];
        try {
            if (firstNode && firstNode.scrollIntoView) {
                firstNode.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'center' });
            }
        } catch (e) {}
        untranslatedNodes.slice(0, 3).forEach(node => {
            node.setAttribute('data-gt-nudge', Date.now().toString());
        });
    }
});