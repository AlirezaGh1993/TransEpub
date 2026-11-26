// =====================================================================
//  app-core.js  |  هسته مرکزی اپلیکیشن (همگام‌سازی قطعی پس از ریلود)
// =====================================================================

class EpubTranslatorApp {

    constructor() {
        this.goEngineUrl = 'http://127.0.0.1:5455';
        this.projectMeta = null;
        this.currentChapterContent = "";
        this.library = [];
        this.selectedLibRowIndex = null;

        this.mutationObserver = null;
        this.autoTranslateActive = false;
        this.stabilityTimer = null;
        this.watchdogTimer = null;
        this.detectorTexts = {
            start: "Translate-Check-Start",
            end: "Translate-Check-End"
        };
        this.resizePending = false;
        this.isChapterLoading = false;
        this.bufferPercentage = 30;
        this.sentinelCount = 2;
        this.chapterSegments = [];
        this.currentSegmentIndex = 0;
        this.translatedSegments = [];

        this.eventHooks = { bookFinished: [], networkChange: [] };
        this.networkOnline = navigator.onLine;
        this.watchdogRetries = 0;
        this.dragCounter = 0;
        this.autoResumeKey = 'epub_auto_translate_active';
        this.retryStateKey = 'epub_retry_state_v1';

        // [اصلاح‌شده]: مقداردهی اولیه قطعی وضعیت صف تلاش مجدد —
        // از این پس هیچ مسیر اجرایی (از جمله ادامه خودکار پس از ریلود) روی undefined کار نمی‌کند
        this.skippedIndices = new Set();
        this.isRetryPass = false;
        this.retryQueueList = [];

        this.smartSplitTimer = null;
        this.smartSplitTriggered = false;
        this.smartSplitDelay = 12000;
        this.wakeLockSentinel = null;
        this.chaptersInSession = 0;
        this._loadToken = 0;

        this.initDOMElements();
        this.initEventListeners();
        this.initNetworkWatch();
        this.loadProjectStatus();
        this.loadLibrary();
        this.loadEditorFont();
    }

    saveRetryStateToStorage() {
        try {
            localStorage.setItem(this.retryStateKey, JSON.stringify({
                skipped: Array.from(this.skippedIndices || []),
                isRetryPass: Boolean(this.isRetryPass),
                retryQueueList: this.retryQueueList || []
            }));
        } catch (e) {}
    }

    restoreRetryStateFromStorage() {
        // [اصلاح‌شده]: همیشه وضعیت معتبر برمی‌گردد؛ حتی در نبود داده ذخیره‌شده
        this.skippedIndices = new Set();
        this.isRetryPass = false;
        this.retryQueueList = [];
        try {
            const raw = localStorage.getItem(this.retryStateKey);
            if (!raw) return false;
            const parsed = JSON.parse(raw);
            this.skippedIndices = new Set(parsed.skipped || []);
            this.isRetryPass = Boolean(parsed.isRetryPass);
            this.retryQueueList = parsed.retryQueueList || [];
            return true;
        } catch (e) {
            return false;
        }
    }

    clearRetryStateStorage() {
        try {
            localStorage.removeItem(this.retryStateKey);
        } catch (e) {}
    }

    async setStayAwake(enable) {
        try {
            if (enable) {
                if ('wakeLock' in navigator && !this.wakeLockSentinel) {
                    this.wakeLockSentinel = await navigator.wakeLock.request('screen');
                }
            } else {
                if (this.wakeLockSentinel) {
                    await this.wakeLockSentinel.release();
                    this.wakeLockSentinel = null;
                }
            }
        } catch (e) {}

        try {
            await fetch('/api/system/stay-awake', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({ enabled: enable })
            });
        } catch (e) {}
    }

    initDOMElements() {
        this.dropZone = document.getElementById('drop-zone');
        this.loaderOverlay = document.getElementById('loader-overlay');
        this.loaderText = document.getElementById('loader-text');
        this.progressFill = document.getElementById('progress-fill');
        this.libraryModal = document.getElementById('library-modal');
        this.openLibBtn = document.getElementById('open-lib-btn');
        this.closeLibBtn = document.getElementById('close-lib-btn');
        this.libOldInput = document.getElementById('lib-old-input');
        this.libNewInput = document.getElementById('lib-new-input');
        this.libAddBtn = document.getElementById('lib-add-btn');
        this.libraryRows = document.getElementById('library-rows');
        this.libUpBtn = document.getElementById('lib-up-btn');
        this.libDownBtn = document.getElementById('lib-down-btn');
        this.epubInput = document.getElementById('epub-input');
        this.fontInput = document.getElementById('font-input');
        this.clearProjBtn = document.getElementById('clear-proj-btn');
        this.exportBtn = document.getElementById('export-btn');
        this.autoBtn = document.getElementById('auto-btn');
        this.exportDraftBtn = document.getElementById('export-draft-btn');
        this.draftInput = document.getElementById('draft-input');
        this.delaySelect = document.getElementById('delay-select');
        this.bufferSelect = document.getElementById('buffer-select');
        this.splitToggle = document.getElementById('split-toggle');
        this.exportPathInput = document.getElementById('export-path-input');
        this.sentinelSelect = document.getElementById('sentinel-select');
        this.colorToggle = document.getElementById('color-toggle');
        this.colorQuotes = document.getElementById('color-quotes');
        this.colorItalics = document.getElementById('color-italics');
        this.colorBold = document.getElementById('color-bold');
        this.chapterList = document.getElementById('chapter-list');
        this.currentChapterTitle = document.getElementById('current-chapter-title');
        this.prevBtn = document.getElementById('prev-btn');
        this.nextBtn = document.getElementById('next-btn');
        this.editor = document.getElementById('editor');
        this.editorWrapper = document.getElementById('editor-wrapper');
        this.translationBadge = document.getElementById('translation-badge');
        this.badgeText = document.getElementById('badge-text');

        const uiBlocks = [this.dropZone, this.loaderOverlay, this.libraryModal, this.translationBadge];
        document.querySelectorAll('.main-header, .sidebar, .editor-header, .manual-nav, .segment-nav')
            .forEach(el => uiBlocks.push(el));
        uiBlocks.forEach(el => {
            if (el) {
                el.classList.add('notranslate');
                el.setAttribute('translate', 'no');
            }
        });
    }

    initEventListeners() {
        this.epubInput.addEventListener('change', (e) => this.handleEpubUpload(e.target.files[0]));
        this.fontInput.addEventListener('change', (e) => this.handleFontUpload(e.target.files[0]));
        this.clearProjBtn.addEventListener('click', () => this.clearProject());
        this.exportBtn.addEventListener('click', () => this.exportEpub());
        this.exportDraftBtn.addEventListener('click', () => this.exportDraftZip());
        this.draftInput.addEventListener('change', (e) => this.handleDraftUpload(e.target.files[0]));
        this.prevBtn.addEventListener('click', () => this.navigateChapter(-1));
        this.nextBtn.addEventListener('click', () => this.navigateChapter(1));
        this.openLibBtn.addEventListener('click', () => this.showLibraryModal());
        this.closeLibBtn.addEventListener('click', () => this.hideLibraryModal());
        this.libAddBtn.addEventListener('click', () => this.addLibraryEntry());
        this.libUpBtn.addEventListener('click', () => this.moveLibraryRow(-1));
        this.libDownBtn.addEventListener('click', () => this.moveLibraryRow(1));

        window.addEventListener('dragenter', (e) => {
            e.preventDefault();
            if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files')) {
                this.dragCounter++;
                this.dropZone.style.display = 'flex';
            }
        });
        window.addEventListener('dragleave', (e) => {
            if (this.dragCounter > 0) {
                this.dragCounter--;
                if (this.dragCounter === 0) {
                    this.dropZone.style.display = 'none';
                }
            }
        });
        window.addEventListener('dragover', (e) => e.preventDefault());
        window.addEventListener('drop', (e) => {
            e.preventDefault();
            this.dragCounter = 0;
            this.dropZone.style.display = 'none';
            if (e.dataTransfer.files.length > 0) {
                const file = e.dataTransfer.files[0];
                const ext = file.name.split('.').pop().toLowerCase();
                if (ext === 'epub') this.handleEpubUpload(file);
                else if (['ttf', 'woff', 'woff2'].includes(ext)) this.handleFontUpload(file);
                else if (ext === 'zip') this.handleDraftUpload(file);
                else alert('فرمت فایل پشتیبانی نمی‌شود.');
            }
        });

        this.autoBtn.addEventListener('click', () => this.toggleAutoTranslation(false));
        this.delaySelect.addEventListener('change', () => this.saveGlobalSettings());
        this.splitToggle.addEventListener('change', () => this.saveGlobalSettings());
        this.exportPathInput.addEventListener('change', () => this.saveGlobalSettings());
        this.sentinelSelect.addEventListener('change', () => {
            this.sentinelCount = parseInt(this.sentinelSelect.value) || 2;
            this.saveGlobalSettings();
        });
        this.colorToggle.addEventListener('change', () => this.saveGlobalSettings());
        this.colorQuotes.addEventListener('change', () => this.saveGlobalSettings());
        this.colorItalics.addEventListener('change', () => this.saveGlobalSettings());
        this.colorBold.addEventListener('change', () => this.saveGlobalSettings());
        this.bufferSelect.addEventListener('change', () => {
            this.bufferPercentage = parseInt(this.bufferSelect.value) || 30;
            this.saveGlobalSettings();
            if (this.projectMeta) this.triggerDynamicResize();
        });
        window.addEventListener('resize', () => {
            if (this.projectMeta) this.triggerDynamicResize();
        });
        window.addEventListener('beforeunload', () => this.setStayAwake(false));
    }

    showLoader(text) {
        this.loaderText.textContent = text;
        this.loaderOverlay.style.display = 'flex';
        this.progressFill.style.width = '0%';
    }

    setLoaderProgress(percent) {
        this.progressFill.style.width = `${percent}%`;
    }

    hideLoader() {
        this.loaderOverlay.style.display = 'none';
    }

    initNetworkWatch() {
        window.addEventListener('offline', () => {
            this.networkOnline = false;
            this.translationBadge.className = "status-badge";
            this.badgeText.textContent = "⚠ اینترنت قطع شد — عملیات تا برقراری اتصال متوقف می‌ماند.";
            this.emitNetworkChange(false);
        });
        window.addEventListener('online', () => {
            this.networkOnline = true;
            this.badgeText.textContent = "🔄 اتصال برقرار شد — ازسرگیری فرآیند...";
            this.emitNetworkChange(true);
            if (this.autoTranslateActive && !this.mutationObserver && !this.isChapterLoading) {
                this.startObservationOfDetector();
            }
        });
    }

    onNetworkChange(fn) {
        this.eventHooks.networkChange.push(fn);
    }

    emitNetworkChange(online) {
        for (const fn of this.eventHooks.networkChange) {
            try { fn(online); } catch (e) {}
        }
    }

    delay(ms) {
        return new Promise(resolve => setTimeout(resolve, ms));
    }

    waitForNetwork() {
        return new Promise(resolve => {
            if (navigator.onLine) return resolve();
            const onBack = () => {
                window.removeEventListener('online', onBack);
                resolve();
            };
            window.addEventListener('online', onBack);
        });
    }

    async fetchWithRetry(url, options = {}, maxRetries = 6) {
        let lastError = null;
        for (let attempt = 0; attempt <= maxRetries; attempt++) {
            if (!navigator.onLine) {
                this.badgeText.textContent = "⚠ در انتظار برقراری اتصال اینترنت...";
                await this.waitForNetwork();
                this.badgeText.textContent = "🔄 اتصال برقرار شد — ادامه عملیات...";
            }
            try {
                const res = await fetch(url, options);
                if (res.status >= 500 && attempt < maxRetries) {
                    lastError = new Error(`خطای سرور ${res.status}`);
                    await this.delay(Math.min(1000 * Math.pow(2, attempt), 15000));
                    continue;
                }
                return res;
            } catch (e) {
                lastError = e;
                if (attempt < maxRetries) {
                    const wait = Math.min(1000 * Math.pow(2, attempt), 15000);
                    this.badgeText.textContent = `خطای اتصال — تلاش ${attempt + 1} از ${maxRetries}...`;
                    await this.delay(wait);
                }
            }
        }
        throw lastError;
    }

    async loadProjectStatus() {
        await this.loadGlobalSettings();
        try {
            const res = await fetch('/api/project');
            const data = await res.json();
            if (data.active) {
                this.projectMeta = data;
                this.renderChaptersList();
                this.updateUIStatus(true, "پروژه فعال بازیابی شد");
                this.exportBtn.disabled = false;
                this.autoBtn.disabled = false;

                const idx = this.projectMeta.current_index || 0;
                // [کلیدی]: انتظار قطعی برای لود کامل فصل، تزریق سنتینل‌ها و تنظیم اندازه فونت
                await this.loadChapter(idx);

                if (localStorage.getItem(this.autoResumeKey) === '1' && !this.autoTranslateActive) {
                    // [کلیدی]: انتظار برای همگام‌سازی صف‌های گروهی قبل از شروع خودکار ترجمه
                    if (window.batchManager && window.batchManager.readyPromise) {
                        await window.batchManager.readyPromise;
                    }
                    if (window.folderBatchManager && window.folderBatchManager.readyPromise) {
                        await window.folderBatchManager.readyPromise;
                    }
                    // یک مکث کوتاه برای اطمینان از نشستن اسکریپت گوگل در ریلود
                    await this.delay(350);

                    this.restoreRetryStateFromStorage();
                    this.badgeText.textContent = "فرآیند خودکار پس از پاکسازی رم به‌صورت خودکار ادامه یافت.";
                    this.toggleAutoTranslation(true);
                }
            } else {
                this.clearRetryStateStorage();
                this.updateUIStatus(false, "آماده بارگذاری");
            }
        } catch (e) {
            console.error("خطا در بارگذاری وضعیت پروژه:", e);
        }
    }

    updateUIStatus(active, text) {
        if (active) {
            this.translationBadge.className = "status-badge success";
            this.badgeText.textContent = text;
        } else {
            this.translationBadge.className = "status-badge";
            this.badgeText.textContent = text;
            this.currentChapterTitle.textContent = "مسیر فصل فعال: انتخاب نشده";
            this.editor.innerHTML = `<p class="placeholder-text">لطفاً ابتدا فایل EPUB یا فونت مورد نظر خود را بارگذاری نمایید.</p>`;
            this.chapterList.innerHTML = `<p class="placeholder-text">کتابی لود نشده است</p>`;
            this.autoBtn.disabled = true;
            this.exportBtn.disabled = true;
            this.prevBtn.disabled = true;
            this.nextBtn.disabled = true;
        }
    }

    async clearProject() {
        if (!confirm("آیا از حذف اطلاعات پروژه فعلی اطمینان دارید؟")) return;
        this.stopAutoTranslation();
        this.clearRetryStateStorage();
        try {
            await fetch('/api/project/clear', { method: 'POST' });
            this.projectMeta = null;
            this.updateUIStatus(false, "پاک شده");
        } catch (e) {
            alert("خطا در برقراری ارتباط");
        }
    }

    renderChaptersList() {
        if (!this.projectMeta || !this.projectMeta.spine) return;
        const activeIndex = this.projectMeta.current_index || 0;
        const frag = document.createDocumentFragment();

        this.projectMeta.spine.forEach((chap, index) => {
            const item = document.createElement('div');
            item.className = `chapter-item ${index === activeIndex ? 'active' : ''}`;
            const isTrans = this.projectMeta.translated_chapters && this.projectMeta.translated_chapters[chap.extract_path];
            if (isTrans) item.classList.add('translated');
            const baseTitle = (chap.title ? chap.title : `بخش پیش‌فرض ${index + 1}`).replace(/^📄\s*/, '');
            const titleText = chap.has_image ? `📄${baseTitle}` : baseTitle;
            item.innerHTML = `
                <span>${titleText}</span>
                <span class="chapter-badge">${isTrans ? 'ترجمه شده' : 'اصلی'}</span>
            `;
            item.addEventListener('click', () => {
                if (this.autoTranslateActive) this.stopAutoTranslation();
                this.loadChapter(index);
            });
            frag.appendChild(item);
        });

        this.chapterList.innerHTML = "";
        this.chapterList.appendChild(frag);

        const activeItem = this.chapterList.querySelector('.chapter-item.active');
        if (activeItem && activeItem.scrollIntoView) {
            activeItem.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'smooth' });
        }
    }

    async navigateChapter(direction) {
        if (this.chapterSegments.length > 1) {
            const targetSegmentIdx = this.currentSegmentIndex + direction;
            if (targetSegmentIdx >= 0 && targetSegmentIdx < this.chapterSegments.length) {
                await this.loadChapter(this.projectMeta.current_index, targetSegmentIdx);
                return;
            }
        }
        const nextIdx = (this.projectMeta ? this.projectMeta.current_index : 0) + direction;
        await this.loadChapter(nextIdx, 0);
    }

    onBookFinished(fn) {
        this.eventHooks.bookFinished.push(fn);
    }

    emitBookFinished() {
        let handled = false;
        for (const fn of this.eventHooks.bookFinished) {
            try {
                if (fn() === true) handled = true;
            } catch (e) {}
        }
        return handled;
    }
}