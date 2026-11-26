// =====================================================================
//  app-automation.js  |  موتور اتوماسیون (ضد نشت رم و همگام‌سازی کامل)
// =====================================================================

Object.assign(EpubTranslatorApp.prototype, {

    initRetryQueue() {
        if (!this.skippedIndices) {
            this.skippedIndices = new Set();
        }
        this.isRetryPass = false;
        this.retryQueueList = [];
        this.clearRetryStateStorage();
    },

    releaseEditorMemory() {
        this.stopObservation();
        if (this.editor) {
            this.editor.innerHTML = "";
        }
        this.currentChapterContent = "";
    },

    revertEditorToOriginal() {
        if (!this.currentChapterContent) return;
        this.stopObservation();
        this.editor.innerHTML = this.currentChapterContent;
        this.injectSentinels();
        this.adjustFontSizeToFit();
    },

    async loadChapter(index, fromSegmentIndex = 0, reuseSegments = false) {
        if (!this.projectMeta || index < 0 || index >= this.projectMeta.spine.length) return;

        const token = (this._loadToken = (this._loadToken || 0) + 1);
        this.isChapterLoading = true;
        this.releaseEditorMemory();

        this.projectMeta.current_index = index;
        const spineArr = this.projectMeta.spine;
        const activeChapter = spineArr[index];

        Array.from(this.chapterList.children).forEach((child, i) => {
            if (i === index) child.classList.add('active');
            else child.classList.remove('active');
        });

        const activeItem = this.chapterList.children[index];
        if (activeItem && activeItem.scrollIntoView) {
            activeItem.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'smooth' });
        }

        try {
            if (fromSegmentIndex === 0 && !reuseSegments) {
                this.smartSplitTriggered = false;
                this.detectedChapterTitle = "";

                const res = await this.fetchWithRetry(`/api/project/file/${activeChapter.extract_path}`);
                if (token !== this._loadToken) return;

                if (res.status === 404) {
                    this.editor.innerHTML = "<p class='placeholder-text' style='color:#e53e3e;'>فایل فیزیکی این فصل در بدنه EPUB پیدا نشد.</p>";
                    this.isChapterLoading = false;
                    return;
                }
                const htmlText = await res.text();
                if (token !== this._loadToken) return;

                const enableSplitting = this.splitToggle.checked;
                const prepared = await this.prepareChapterViaGo(htmlText, activeChapter.title || "", enableSplitting, 25000);
                if (token !== this._loadToken) return;

                if (prepared.title && prepared.title !== activeChapter.title) {
                    activeChapter.title = prepared.title;
                    this.projectMeta.spine[index].title = prepared.title;
                    this.renderChaptersList();
                }

                this.chapterSegments = prepared.segments;
                this.currentSegmentIndex = 0;
                this.translatedSegments = [];
            } else {
                this.currentSegmentIndex = fromSegmentIndex;
            }

            this.prevBtn.disabled = (index === 0 && this.currentSegmentIndex === 0);
            this.nextBtn.disabled = (index === spineArr.length - 1 && this.currentSegmentIndex === this.chapterSegments.length - 1);

            const savedTranslation = this.translatedSegments[this.currentSegmentIndex];
            const activeSegmentHTML = (savedTranslation !== undefined && savedTranslation !== null && savedTranslation !== "")
                ? savedTranslation
                : this.chapterSegments[this.currentSegmentIndex];

            this.editor.innerHTML = activeSegmentHTML;
            this.currentChapterContent = activeSegmentHTML;

            const modeLabel = this.isRetryPass ? " [تلاش مجدد]" : "";
            if (this.chapterSegments.length > 1) {
                this.currentChapterTitle.textContent = `فصل ${index + 1}${modeLabel} (بخش ${this.currentSegmentIndex + 1} از ${this.chapterSegments.length}): ${activeChapter.extract_path}`;
            } else {
                this.currentChapterTitle.textContent = `فصل ${index + 1}${modeLabel}: ${activeChapter.extract_path}`;
            }

            this.injectSentinels();

            // [کلیدی]: انتظار همگام تا چیدمان نهایی مرورگر کامل شود
            await this.delay(150);
            if (token !== this._loadToken) return;

            this.adjustFontSizeToFit();
            if (await this.handlePostResizeOverflow()) return;
            if (token !== this._loadToken) return;

            this.isChapterLoading = false;

            if (this.autoTranslateActive) {
                if (window.googleTranslator) {
                    window.googleTranslator.translateToPersian();
                }
                this.startObservationOfDetector();
            }
        } catch (e) {
            if (token === this._loadToken) {
                this.editor.innerHTML = "<p class='placeholder-text' style='color:#e53e3e;'>خطا در لود اطلاعات فصل جاری رخ داد.</p>";
                this.isChapterLoading = false;
            }
        }
    },

    triggerDynamicResize() {
        if (this.resizePending) return;
        this.resizePending = true;
        requestAnimationFrame(() => {
            this.adjustFontSizeToFit();
            this.resizePending = false;
        });
    },

    adjustFontSizeToFit() {
        const editor = this.editor;
        if (!editor || editor.clientWidth === 0 || editor.clientHeight === 0) return;
        let fontSize = 24;
        editor.style.fontSize = `${fontSize}px`;
        const minFontSize = 5;
        const bufferMultiplier = 1 - (this.bufferPercentage / 100);
        const virtualTargetWidth = editor.clientWidth * bufferMultiplier;
        while (
            (editor.scrollWidth > virtualTargetWidth || editor.scrollHeight > editor.clientHeight) &&
            fontSize > minFontSize
        ) {
            fontSize -= 0.5;
            editor.style.fontSize = `${fontSize}px`;
        }
    },

    async handlePostResizeOverflow() {
        const editor = this.editor;
        if (!editor || editor.clientWidth === 0 || editor.clientHeight === 0) return false;

        const overflows = editor.scrollWidth > editor.clientWidth + 5 ||
                          editor.scrollHeight > editor.clientHeight + 5;
        if (!overflows) return false;
        if (this.chapterSegments.length > 1) return false;
        if (this.smartSplitTriggered) return false;

        this.smartSplitTriggered = true;

        if (!this.splitToggle.checked) {
            this.splitToggle.checked = true;
            this.saveGlobalSettings();
            this.badgeText.textContent = `⚠ سرریز متن از ستون‌ها — تقسیم‌بندی تطبیقی در Go فعال شد...`;
        }

        const fullContent = this.chapterSegments[0] || "";
        const adaptiveLimit = Math.min(25000, Math.max(8000, Math.floor(fullContent.length / 2)));
        const segments = await this.splitAdaptiveViaGo(fullContent, adaptiveLimit);
        if (segments.length <= 1) return false;

        this.chapterSegments = segments;
        this.currentSegmentIndex = 0;
        this.translatedSegments = [];

        await this.loadChapter(this.projectMeta.current_index, 0, true);
        return true;
    },

    startObservationOfDetector() {
        this.stopObservation();
        if (this.isChapterLoading) return;
        const editorNode = this.editor;
        if (!editorNode) {
            this.triggerCooldown();
            return;
        }

        this.nudgeAttempts = 0;
        this.isAuditing = false;

        const runEvaluation = async () => {
            if (this.isCooldownActive || this.isAuditing) return false;
            this.isAuditing = true;
            try {
                const audit = await this.auditTranslationCompleteness();
                if (this.isCooldownActive) return true;
                if (audit.isComplete) {
                    this.triggerCooldown();
                    return true;
                } else {
                    if (audit.untranslatedNodes && audit.untranslatedNodes.length > 0) {
                        this.nudgeAttempts = (this.nudgeAttempts || 0) + 1;
                        this.badgeText.textContent = `⏳ در حال تکمیل ترجمه (${audit.reason} - بررسی ${this.nudgeAttempts})...`;
                        this.nudgeUntranslatedElements(audit.untranslatedNodes);
                    }
                    return false;
                }
            } finally {
                this.isAuditing = false;
            }
        };

        runEvaluation();

        this.mutationObserver = new MutationObserver(() => {
            this.triggerDynamicResize();
            runEvaluation();
        });

        this.mutationObserver.observe(editorNode, {
            characterData: true,
            childList: true,
            subtree: true
        });

        this.heartbeatTimer = setInterval(() => {
            runEvaluation();
        }, 1000);

        if (this.autoTranslateActive) {
            this.startWatchdog();
        }
    },

    stopObservation() {
        if (this.mutationObserver) {
            this.mutationObserver.disconnect();
            this.mutationObserver = null;
        }
        if (this.heartbeatTimer) {
            clearInterval(this.heartbeatTimer);
            this.heartbeatTimer = null;
        }
        if (this.stabilityTimer) {
            clearTimeout(this.stabilityTimer);
            this.stabilityTimer = null;
        }
        if (this.watchdogTimer) {
            clearTimeout(this.watchdogTimer);
            this.watchdogTimer = null;
        }
        this.isCooldownActive = false;
        this.isAuditing = false;
    },

    startWatchdog() {
        if (this.watchdogTimer) clearTimeout(this.watchdogTimer);
        this.watchdogTimer = setTimeout(() => this.onWatchdogTimeout(), 35000);
    },

    async onWatchdogTimeout() {
        if (!navigator.onLine) {
            this.badgeText.textContent = "⚠ اینترنت قطع است — پایش ترجمه تا برقراری اتصال ادامه دارد...";
            this.startWatchdog();
            return;
        }

        const fullEditorText = this.editor.textContent || '';
        const totalPersian = (fullEditorText.match(/[\u0600-\u06FF]/g) || []).length;
        const detStart = document.getElementById('detector-start');
        const detEnd = document.getElementById('detector-end');
        const sentinelsTranslated = detStart && detEnd && /[\u0600-\u06FF]/.test(detStart.textContent) && /[\u0600-\u06FF]/.test(detEnd.textContent);

        if (sentinelsTranslated && totalPersian > 30) {
            this.badgeText.textContent = "✓ تأییدیه اضطراری: ترجمه فصل محرز است — در حال ذخیره‌سازی...";
            await this.saveActiveChapterAndProceed();
            return;
        }

        if (window.googleTranslator && this.watchdogRetries < 2) {
            this.watchdogRetries++;
            this.badgeText.textContent = `🔄 راه‌اندازی مجدد مترجم گوگل (${this.watchdogRetries} از ۲)...`;
            await window.googleTranslator.restartCycle();
            this.startWatchdog();
            return;
        }

        const currentIdx = this.projectMeta.current_index;
        if (!this.isRetryPass) {
            this.skippedIndices.add(currentIdx);
            this.badgeText.textContent = `⚠ فصل ${currentIdx + 1} رد شد و به صف تلاش مجدد پایان کتاب افزوده شد...`;
        } else {
            this.badgeText.textContent = `⚠ فصل ${currentIdx + 1} در دور دوم نیز ناموفق بود — عبور به فصل بعدی...`;
        }
        await this.advanceToNextChapterOrRetry();
    },

    triggerCooldown() {
        if (this.isCooldownActive) return;
        this.isCooldownActive = true;
        this.stopObservation();

        const duration = parseInt(this.delaySelect.value) || 3000;
        this.badgeText.textContent = "✓ ترجمه تأیید شد — در حال ثبت پایداری و ذخیره‌سازی...";

        this.stabilityTimer = setTimeout(async () => {
            this.isCooldownActive = false;
            const finalAudit = await this.auditTranslationCompleteness();
            if (!finalAudit.isComplete) {
                this.badgeText.textContent = `⚠ ${finalAudit.reason} — ادامه پایش ترجمه...`;
                this.startObservationOfDetector();
                return;
            }
            await this.saveActiveChapterAndProceed();
        }, duration);
    },

    async saveActiveChapterAndProceed() {
        const spineArr = this.projectMeta.spine;
        const currentIdx = this.projectMeta.current_index;
        const activeChapter = spineArr[currentIdx];

        const cleanedResult = await this.cleanEditorHtmlForSave(this.editor.innerHTML);
        this.translatedSegments[this.currentSegmentIndex] = cleanedResult.cleanedHtml;

        if (this.currentSegmentIndex === 0 && cleanedResult.extractedTitle && cleanedResult.extractedTitle !== activeChapter.title) {
            this.detectedChapterTitle = cleanedResult.extractedTitle;
            activeChapter.title = cleanedResult.extractedTitle;
            this.projectMeta.spine[currentIdx].title = cleanedResult.extractedTitle;
            this.renderChaptersList();
        }

        if (this.currentSegmentIndex < this.chapterSegments.length - 1) {
            this.badgeText.textContent = `بخش ${this.currentSegmentIndex + 1} از ${this.chapterSegments.length} ترجمه شد. بارگذاری بخش بعد...`;
            await this.loadChapter(currentIdx, this.currentSegmentIndex + 1);
            return;
        }

        const fullTranslatedBody = this.translatedSegments.join('\n');
        this.chapterSegments = [];
        this.translatedSegments = [];

        let finalTitle = this.detectedChapterTitle || activeChapter.title;

        const payload = {
            filepath: activeChapter.extract_path,
            content: fullTranslatedBody,
            title: finalTitle,
            index: currentIdx
        };

        try {
            this.badgeText.textContent = "در حال اعتبارسنجی و ذخیره‌سازی فایل روی سرور...";
            this.watchdogRetries = 0;
            const res = await this.fetchWithRetry('/api/project/chapter', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify(payload)
            });
            const data = await res.json();
            if (data.success) {
                if (!this.projectMeta.translated_chapters) {
                    this.projectMeta.translated_chapters = {};
                }
                this.projectMeta.translated_chapters[activeChapter.extract_path] = true;
                this.projectMeta.spine[currentIdx].title = finalTitle;
                this.renderChaptersList();

                this.skippedIndices.delete(currentIdx);

                if (this.autoTranslateActive) {
                    await this.advanceToNextChapterOrRetry();
                } else {
                    this.badgeText.textContent = "تغییرات ذخیره شد.";
                }
            } else {
                if (!this.isRetryPass) {
                    this.skippedIndices.add(currentIdx);
                    this.badgeText.textContent = `⚠ فصل ${currentIdx + 1} ذخیره نشد؛ به صف تلاش مجدد افزوده شد.`;
                }
                await this.advanceToNextChapterOrRetry();
            }
        } catch (e) {
            console.error(e);
            await this.advanceToNextChapterOrRetry();
        }
    },

    async navigateOrReloadToClearRam(nextIdx) {
        this.chaptersInSession = (this.chaptersInSession || 0) + 1;
        if (this.chaptersInSession >= 25) {
            this.badgeText.textContent = "🧹 در حال تخلیه خودکار رم مرورگر و ادامه ترجمه...";
            this.saveRetryStateToStorage();
            try {
                await fetch('/api/project/cursor', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ index: nextIdx })
                });
            } catch (e) {}
            this.releaseEditorMemory();
            window.location.reload();
            return;
        }
        await this.loadChapter(nextIdx, 0);
    },

    async advanceToNextChapterOrRetry() {
        const spineArr = this.projectMeta.spine;
        const currentIdx = this.projectMeta.current_index;

        if (!this.isRetryPass) {
            if (currentIdx < spineArr.length - 1) {
                this.badgeText.textContent = "فصل ذخیره شد. بارگذاری فصل بعدی...";
                await this.navigateOrReloadToClearRam(currentIdx + 1);
                return;
            }

            if (this.skippedIndices.size > 0) {
                this.isRetryPass = true;
                this.retryQueueList = Array.from(this.skippedIndices);
                this.badgeText.textContent = `🔄 پایان دور اول — شروع دور دوم برای ${this.retryQueueList.length} فصل ترجمه‌نشده...`;
                const nextRetryIdx = this.retryQueueList.shift();
                await this.navigateOrReloadToClearRam(nextRetryIdx);
                return;
            }
        } else {
            if (this.retryQueueList.length > 0) {
                const nextRetryIdx = this.retryQueueList.shift();
                this.badgeText.textContent = `🔄 در حال تلاش مجدد برای فصل ${nextRetryIdx + 1} (${this.retryQueueList.length} فصل باقی‌مانده)...`;
                await this.navigateOrReloadToClearRam(nextRetryIdx);
                return;
            }
        }

        this.isRetryPass = false;
        this.skippedIndices.clear();
        this.clearRetryStateStorage();
        this.stopAutoTranslation();
        this.badgeText.textContent = "تمامی فصول (شامل دور بازبینی فصول ردشده) پردازش شدند. در حال ایجاد خروجی...";

        if (!this.emitBookFinished()) {
            alert("فرآیند ترجمه کتاب به پایان رسید و آماده دریافت خروجی است.");
        }
    },

    toggleAutoTranslation(keepRetryQueue = false) {
        if (this.autoTranslateActive) {
            this.stopAutoTranslation();
        } else {
            if (!keepRetryQueue) {
                this.initRetryQueue();
            }
            this.autoTranslateActive = true;
            this.watchdogRetries = 0;
            localStorage.setItem(this.autoResumeKey, '1');
            this.autoBtn.textContent = "🛑 توقف فرآیند خودکار";
            this.autoBtn.style.backgroundColor = "#e53e3e";
            this.translationBadge.className = "status-badge active";
            this.badgeText.textContent = "در حال ترجمه خودکار با مترجم مستقل گوگل...";

            this.setStayAwake(true);

            if (window.googleTranslator) {
                window.googleTranslator.translateToPersian();
            }
            this.startObservationOfDetector();
        }
    },

    stopAutoTranslation() {
        this.autoTranslateActive = false;
        localStorage.removeItem(this.autoResumeKey);
        this.autoBtn.textContent = "🚀 شروع فرآیند ترجمه خودکار";
        this.autoBtn.style.backgroundColor = "";
        this.translationBadge.className = "status-badge success";
        this.badgeText.textContent = "فرآیند خودکار متوقف شد.";
        this.stopObservation();
        this.setStayAwake(false);
    }
});