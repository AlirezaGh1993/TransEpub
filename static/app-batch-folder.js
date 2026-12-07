// =====================================================================
//  app-batch-folder.js  |  ترجمه گروهی با آدرس فولدر (بهینه و ضد نشت رم)
// =====================================================================

class FolderBatchManager {

    constructor(app) {
        this.app = app;
        this.queue = { mode: 'idle', current_id: null, items: [] };
        this.autoRestart = true;
        this.panelOpen = false;
        this._lastQueueSig = '';

        this.injectStyles();
        this.buildUI();
        this.bindEvents();

        this.app.onBookFinished(() => this.handleBookFinished());

        this.app.onNetworkChange((online) => {
            const summary = this.panel.querySelector('#bf-summary');
            if (!online && summary && this.queue.mode === 'running') {
                summary.innerHTML = '⚠ <b>اینترنت قطع شد</b> — صف فولدر پس از برقراری اتصال ادامه می‌یابد.';
            } else {
                this.renderQueue();
            }
        });

        this.readyPromise = this.refreshQueue(true);
        setInterval(() => this.refreshQueue(), 5000);
    }

    injectStyles() {
        const style = document.createElement('style');
        style.textContent = `
            #folder-batch-panel {
                position: fixed; bottom: 16px; left: 16px;
                width: 390px; max-height: 78vh;
                background: #fff; border: 1px solid #cbd5e0; border-radius: 10px;
                box-shadow: 0 12px 32px rgba(0,0,0,.18);
                z-index: 10002; display: flex; flex-direction: column;
                overflow: hidden; font-size: 12px;
            }
            #folder-batch-panel.flash { box-shadow: 0 0 0 3px #38a169, 0 12px 32px rgba(0,0,0,.18); }
            .bf-header { background: #2f855a; color: #fff; padding: 10px 14px;
                display: flex; justify-content: space-between; align-items: center; }
            .bf-title { font-weight: bold; font-size: 13px; }
            .bf-close { background: none; border: none; color: #fff; font-size: 18px;
                cursor: pointer; transition: transform .15s; }
            .bf-close:hover { transform: scale(1.25); }
            .bf-path-row { display: flex; gap: 6px; padding: 10px 10px 4px; }
            .bf-path-row input { flex: 1; padding: 7px 10px; border: 1px solid #cbd5e0;
                border-radius: 6px; font-size: 11px; font-family: Consolas, monospace; }
            .bf-path-row input:focus { outline: none; border-color: #2f855a; }
            .bf-note { padding: 4px 12px 8px; font-size: 10px; color: #718096;
                border-bottom: 1px solid #e2e8f0; line-height: 1.7; }
            .bf-controls { display: flex; flex-wrap: wrap; gap: 6px; padding: 10px;
                border-bottom: 1px solid #e2e8f0; }
            .bf-btn { padding: 5px 9px !important; font-size: 11px !important; }
            .bf-auto { display: block; padding: 7px 12px; font-size: 11px; color: #4a5568;
                border-bottom: 1px solid #e2e8f0; cursor: pointer; user-select: none; }
            .bf-auto:hover { background: #f7fafc; }
            .bf-list { flex: 1; overflow-y: auto; padding: 8px 10px;
                display: flex; flex-direction: column; gap: 6px; }
            .bf-empty { text-align: center; color: #a0aec0; padding: 18px 0; }
            .bf-item { border: 1px solid #e2e8f0; border-right: 4px solid #a0aec0;
                border-radius: 6px; padding: 8px 10px; background: #fff;
                transition: box-shadow .15s; animation: bfSlideIn .25s ease; }
            @keyframes bfSlideIn { from { opacity: 0; transform: translateY(-6px); }
                to { opacity: 1; transform: none; } }
            .bf-item:hover { box-shadow: 0 2px 8px rgba(0,0,0,.08); }
            .bf-item.current { background: #fffaf0; border-right-color: #dd6b20; }
            .bf-item.st-done { border-right-color: #38a169; }
            .bf-item.st-error { border-right-color: #e53e3e; background: #fff5f5; }
            .bf-item.st-skipped { border-right-color: #d69e2e; background: #fffff0; }
            .bf-item.st-processing { border-right-color: #3182ce; }
            .bf-item-row { display: flex; align-items: center; gap: 8px; }
            .bf-idx { background: #edf2f7; border-radius: 50%; width: 20px; height: 20px;
                display: inline-flex; align-items: center; justify-content: center;
                font-weight: bold; flex-shrink: 0; font-size: 10px; }
            .bf-name { flex: 1; overflow: hidden; text-overflow: ellipsis;
                white-space: nowrap; font-weight: bold; }
            .bf-src { font-size: 9px; color: #a0aec0; margin-top: 4px;
                overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
            .bf-status { font-size: 10px; padding: 2px 8px; border-radius: 10px;
                background: #edf2f7; white-space: nowrap; }
            .st-done .bf-status { background: #c6f6d5; color: #22543d; }
            .st-error .bf-status { background: #fed7d7; color: #822727; }
            .st-skipped .bf-status { background: #fefcbf; color: #744210; }
            .st-processing .bf-status { background: #bee3f8; color: #2a4365; }
            .bf-progress { height: 6px; background: #e2e8f0; border-radius: 3px;
                margin-top: 7px; overflow: hidden; }
            .bf-progress-fill { height: 100%; border-radius: 3px;
                background: linear-gradient(90deg, #3182ce, #38a169); transition: width .4s; }
            .bf-progress-txt { font-size: 10px; color: #718096; margin-top: 3px; }
            .bf-err { font-size: 10px; color: #c53030; margin-top: 5px; word-break: break-word; }
            .bf-out { font-size: 10px; color: #2f855a; margin-top: 5px; word-break: break-all; }
            .bf-item-actions { display: flex; gap: 6px; margin-top: 6px; }
            .bf-act { font-size: 10px; padding: 3px 8px; border-radius: 4px;
                border: 1px solid #cbd5e0; background: #f7fafc; cursor: pointer;
                transition: background .15s; }
            .bf-act:hover { background: #e2e8f0; }
            .bf-report { padding: 6px 12px; font-size: 10px; color: #4a5568;
                background: #f0fff4; border-top: 1px dashed #9ae6b4; line-height: 1.8; }
            .bf-summary { padding: 8px 12px; border-top: 1px solid #e2e8f0;
                background: #f7fafc; font-size: 11px; color: #4a5568; }
            .folder-batch-count { background: #2f855a; color: #fff; border-radius: 10px;
                padding: 1px 7px; font-size: 10px; margin-right: 4px; }
        `;
        document.head.appendChild(style);
    }

    buildUI() {
        this.toolbarBtn = document.createElement('button');
        this.toolbarBtn.className = 'btn btn-success';
        this.toolbarBtn.innerHTML = '📁 ترجمه گروهی با فولدر <span id="folder-batch-count" class="folder-batch-count" style="display:none;">0</span>';
        this.toolbarBtn.classList.add('notranslate');
        this.toolbarBtn.setAttribute('translate', 'no');
        const toolbar = document.querySelector('.toolbar-actions');
        (toolbar || document.body).appendChild(this.toolbarBtn);

        this.panel = document.createElement('div');
        this.panel.id = 'folder-batch-panel';
        this.panel.style.display = 'none';
        this.panel.innerHTML = `
            <div class="bf-header">
                <span class="bf-title">📁 ترجمه گروهی با آدرس فولدر</span>
                <button class="bf-close" id="bf-close" title="بستن">×</button>
            </div>
            <div class="bf-path-row">
                <input type="text" id="bf-path" placeholder="آدرس کامل فولدر — مثال: D:\\Books\\Novels" dir="ltr">
                <button class="btn btn-primary bf-btn" id="bf-scan">🔍 اسکن و افزودن</button>
            </div>
            <div class="bf-note">
                • فولدر و همه ساب‌فولدرها به‌صورت بازگشتی جستجو می‌شوند.<br>
                • فایل‌هایی که نسخه ترجمه‌شده دارند (مثلاً <b dir="ltr">book.epub</b> + <b dir="ltr">book_fa.epub</b>) خودکار رد می‌شوند.<br>
                • خروجی هر کتاب <b>در پوشه خود فایل اصلی</b> ذخیره شده و تصاویر غیرکاور فایل اصلی حذف می‌شوند.
            </div>
            <div class="bf-controls">
                <button class="btn btn-success bf-btn" id="bf-start">▶ شروع صف</button>
                <button class="btn btn-secondary bf-btn" id="bf-stop">⏸ توقف</button>
                <button class="btn btn-secondary bf-btn" id="bf-skip">⏭ پرش از فعلی</button>
                <button class="btn btn-secondary bf-btn" id="bf-clear">🧹 پاک‌کردن خاتمه‌یافته‌ها</button>
            </div>
            <label class="bf-auto">
                <input type="checkbox" id="bf-autorestart" checked>
                شروع خودکار ترجمه کتاب بعدی پس از پایان هر کتاب
            </label>
            <div class="bf-list" id="bf-list"></div>
            <div class="bf-report" id="bf-report" style="display:none;"></div>
            <div class="bf-summary" id="bf-summary"></div>
        `;
        this.panel.classList.add('notranslate');
        this.panel.setAttribute('translate', 'no');
        document.body.appendChild(this.panel);
    }

    bindEvents() {
        this.toolbarBtn.addEventListener('click', () => this.togglePanel());
        this.panel.querySelector('#bf-close').addEventListener('click', () => this.togglePanel(false));
        this.panel.querySelector('#bf-scan').addEventListener('click', () => this.scanAndAdd());
        this.panel.querySelector('#bf-path').addEventListener('keydown', (e) => {
            if (e.key === 'Enter') this.scanAndAdd();
        });
        this.panel.querySelector('#bf-start').addEventListener('click', () => this.startFolderBatch());
        this.panel.querySelector('#bf-stop').addEventListener('click', () => this.stopFolderBatch());
        this.panel.querySelector('#bf-skip').addEventListener('click', () => this.skipCurrent());
        this.panel.querySelector('#bf-clear').addEventListener('click', () => this.clearFinished());
        this.panel.querySelector('#bf-autorestart').addEventListener('change', (e) => {
            this.autoRestart = e.target.checked;
        });

        this.panel.querySelector('#bf-list').addEventListener('click', (e) => {
            const btn = e.target.closest('button[data-act]');
            if (!btn) return;
            const id = btn.getAttribute('data-id');
            if (btn.getAttribute('data-act') === 'remove') this.removeItem(id);
            if (btn.getAttribute('data-act') === 'retry') this.retryItem(id);
        });
    }

    togglePanel(force) {
        this.panelOpen = (force !== undefined) ? force : !this.panelOpen;
        this.panel.style.display = this.panelOpen ? 'flex' : 'none';
        if (this.panelOpen) this.refreshQueue(true);
    }

    async refreshQueue(forceRender = false) {
        try {
            const res = await fetch('/api/batch-folder/queue');
            const fresh = await res.json();
            const freshSig = JSON.stringify(fresh);
            if (!forceRender && this._lastQueueSig === freshSig) {
                return;
            }
            this._lastQueueSig = freshSig;
            this.queue = fresh;
            this.renderQueue();
            this.renderReport();
            this.updateToolbarCount();
        } catch (e) {}
    }

    updateToolbarCount() {
        const badge = document.getElementById('folder-batch-count');
        if (!badge) return;
        const pending = (this.queue.items || []).filter(i => i.status === 'pending').length;
        badge.textContent = pending;
        badge.style.display = pending > 0 ? 'inline-block' : 'none';
    }

    renderReport() {
        const el = this.panel.querySelector('#bf-report');
        const r = this.queue.last_report;
        if (!r) {
            el.style.display = 'none';
            return;
        }
        el.style.display = 'block';
        el.innerHTML = `
            📂 فولدر: <b dir="ltr">${r.folder}</b><br>
            ✅ به صف اضافه شد: <b>${r.added}</b>
            &nbsp;|&nbsp; 🚫 جفت ترجمه‌شده (اسکیپ): <b>${r.already_translated}</b>
        `;
    }

    renderQueue() {
        const list = this.panel.querySelector('#bf-list');
        const summary = this.panel.querySelector('#bf-summary');
        const items = this.queue.items || [];

        if (!items.length) {
            list.innerHTML = '<p class="bf-empty">صف فولدر خالی است — آدرس فولدر را وارد و «اسکن و افزودن» را بزنید.</p>';
            summary.textContent = '';
            this.updateControlStates();
            return;
        }

        const statusMap = {
            pending:    ['در انتظار', 'st-pending'],
            processing: ['در حال ترجمه', 'st-processing'],
            done:       ['انجام شد', 'st-done'],
            skipped:    ['اسکیپ شد', 'st-skipped'],
            error:      ['خطا', 'st-error']
        };

        list.innerHTML = items.map((it, i) => {
            const [label, cls] = statusMap[it.status] || ['نامشخص', ''];
            const isCurrent = it.id === this.queue.current_id && it.status === 'processing';
            let extra = '';
            if (isCurrent && it.chapters_total) {
                const done = it.chapters_done || 0;
                const pct = Math.round((done / it.chapters_total) * 100);
                extra = `
                    <div class="bf-progress"><div class="bf-progress-fill" style="width:${pct}%"></div></div>
                    <div class="bf-progress-txt">${done} از ${it.chapters_total} فصل ترجمه شده (${pct}٪)</div>`;
            }
            if (it.error) extra += `<div class="bf-err">⚠ ${it.error}</div>`;
            if (it.output_path) extra += `<div class="bf-out">💾 ${it.output_path}</div>`;

            let actions = '';
            if (it.status === 'pending') {
                actions = `<button class="bf-act" data-act="remove" data-id="${it.id}">✕ حذف</button>`;
            } else if (['done', 'skipped', 'error'].includes(it.status)) {
                actions = `
                    <button class="bf-act" data-act="retry" data-id="${it.id}">↻ بازگشت به صف</button>
                    <button class="bf-act" data-act="remove" data-id="${it.id}">✕ حذف</button>`;
            }

            return `
                <div class="bf-item ${cls} ${isCurrent ? 'current' : ''}">
                    <div class="bf-item-row">
                        <span class="bf-idx">${i + 1}</span>
                        <span class="bf-name" title="${it.source_path || ''}">${it.filename}</span>
                        <span class="bf-status">${label}</span>
                    </div>
                    <div class="bf-src" dir="ltr">📂 ${it.source_path || ''}</div>
                    ${extra}
                    ${actions ? `<div class="bf-item-actions">${actions}</div>` : ''}
                </div>`;
        }).join('');

        const counts = items.reduce((acc, it) => {
            acc[it.status] = (acc[it.status] || 0) + 1;
            return acc;
        }, {});
        summary.innerHTML = `جمعاً ${items.length} کتاب` +
            (counts.pending ? ` | در انتظار: ${counts.pending}` : '') +
            (counts.processing ? ` | در حال ترجمه: ${counts.processing}` : '') +
            (counts.done ? ` | انجام‌شده: ${counts.done}` : '') +
            (counts.skipped ? ` | اسکیپ: ${counts.skipped}` : '') +
            (counts.error ? ` | خطا: ${counts.error}` : '');

        this.updateControlStates();
    }

    updateControlStates() {
        const running = this.queue.mode === 'running';
        const hasPending = (this.queue.items || []).some(i => i.status === 'pending');
        const hasResumable = this.queue.current_id &&
            (this.queue.items || []).some(i => i.id === this.queue.current_id && i.status === 'processing');
        this.panel.querySelector('#bf-start').disabled = running || (!hasPending && !hasResumable);
        this.panel.querySelector('#bf-stop').disabled = !running;
        this.panel.querySelector('#bf-skip').disabled = !running;
    }

    async scanAndAdd() {
        const folderPath = this.panel.querySelector('#bf-path').value.trim();
        if (!folderPath) {
            alert('لطفاً ابتدا آدرس کامل فولدر را وارد کنید.');
            return;
        }
        this.app.showLoader('در حال جستجوی بازگشتی فولدر و ساب‌فولدرها...');
        try {
            const res = await this.app.fetchWithRetry('/api/batch-folder/add', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({ folder_path: folderPath })
            });
            const data = await res.json();
            if (data.error) {
                alert(data.error);
                return;
            }
            this.queue = data.queue;
            this._lastQueueSig = JSON.stringify(this.queue);
            this.renderQueue();
            this.renderReport();
            this.updateToolbarCount();
            if (data.added === 0) {
                alert('فایل جدیدی اضافه نشد — همه فایل‌های فولدر یا ترجمه‌شده‌اند یا از قبل در صف هستند.');
            } else {
                this.panel.classList.add('flash');
                setTimeout(() => this.panel.classList.remove('flash'), 900);
            }
        } catch (e) {
            alert('خطا در اسکن فولدر.');
        } finally {
            this.app.hideLoader();
        }
    }

    async startFolderBatch() {
        const isResume = this.queue.current_id &&
            this.queue.items.some(i => i.id === this.queue.current_id && i.status === 'processing');
        if (!isResume) {
            const hasPending = this.queue.items.some(i => i.status === 'pending');
            if (!hasPending) {
                alert('هیچ فایل در انتظاری در صف فولدر نیست.');
                return;
            }
            if (this.app.projectMeta &&
                !confirm('پروژه فعال فعلی با اولین فایل صف فولدر جایگزین می‌شود. ادامه می‌دهید؟')) {
                return;
            }
        }
        if ('Notification' in window && Notification.permission === 'default') {
            Notification.requestPermission();
        }
        this.app.showLoader('در حال بارگذاری فایل از صف فولدر...');
        try {
            await fetch('/api/batch/stop', { method: 'POST' });
            if (window.batchManager) {
                window.batchManager.queue.mode = 'idle';
                window.batchManager.renderQueue();
            }
        } catch (e) {}
        try {
            const res = await this.app.fetchWithRetry('/api/batch-folder/start', { method: 'POST' });
            const data = await res.json();
            if (data.error) {
                alert(data.error);
                return;
            }
            this.queue = data.queue;
            this._lastQueueSig = JSON.stringify(this.queue);
            this.renderQueue();
            if (data.resumed) {
                if (this.autoRestart && !this.app.autoTranslateActive) {
                    this.app.toggleAutoTranslation();
                }
                this.app.badgeText.textContent = 'صف ترجمه فولدر ازسرگیری شد.';
            } else {
                await this.loadNextMeta(data.meta);
            }
        } catch (e) {
            alert('خطا در شروع صف فولدر.');
        } finally {
            this.app.hideLoader();
        }
    }

    async stopFolderBatch() {
        try {
            const res = await fetch('/api/batch-folder/stop', { method: 'POST' });
            const data = await res.json();
            this.queue = data.queue;
            this._lastQueueSig = JSON.stringify(this.queue);
            this.renderQueue();
            this.app.badgeText.textContent = 'صف فولدر متوقف شد — کتاب فعلی برای ادامه دستی باقی ماند.';
        } catch (e) {
            alert('خطا در توقف صف فولدر.');
        }
    }

    async skipCurrent() {
        if (!this.queue.current_id) {
            alert('هیچ فایلی در حال پردازش نیست.');
            return;
        }
        if (!confirm('از فایل در حال ترجمه صرف‌نظر می‌کنید؟')) return;
        if (this.app.autoTranslateActive) this.app.stopAutoTranslation();
        this.app.showLoader('در حال پرش و بارگذاری فایل بعدی...');
        try {
            const res = await this.app.fetchWithRetry('/api/batch-folder/skip-current', { method: 'POST' });
            const data = await res.json();
            if (data.error) {
                alert(data.error);
                return;
            }
            this.queue = data.queue;
            this._lastQueueSig = JSON.stringify(this.queue);
            this.renderQueue();
            await this.loadNextMeta(data.next);
        } catch (e) {
            alert('خطا در پرش از فایل.');
        } finally {
            this.app.hideLoader();
        }
    }

    async removeItem(id) {
        try {
            const res = await fetch(`/api/batch-folder/remove/${id}`, { method: 'POST' });
            const data = await res.json();
            if (data.error) {
                alert(data.error);
                return;
            }
            this.queue = data.queue;
            this._lastQueueSig = JSON.stringify(this.queue);
            this.renderQueue();
        } catch (e) {
            alert('خطا در حذف آیتم.');
        }
    }

    async retryItem(id) {
        try {
            const res = await fetch(`/api/batch-folder/retry/${id}`, { method: 'POST' });
            const data = await res.json();
            if (data.error) {
                alert(data.error);
                return;
            }
            this.queue = data.queue;
            this._lastQueueSig = JSON.stringify(this.queue);
            this.renderQueue();
        } catch (e) {
            alert('خطا در بازگرداندن آیتم.');
        }
    }

    async clearFinished() {
        if (!confirm('آیتم‌های انجام‌شده، اسکیپ‌شده و خطادار از صف فولدر حذف می‌شوند. ادامه؟')) return;
        try {
            const res = await fetch('/api/batch-folder/clear-finished', { method: 'POST' });
            const data = await res.json();
            this.queue = data.queue;
            this._lastQueueSig = JSON.stringify(this.queue);
            this.renderQueue();
        } catch (e) {
            alert('خطا در پاک‌سازی صف.');
        }
    }

    handleBookFinished() {
        if (this.queue.mode !== 'running') return false;
        this.advanceToNext('کتاب تمام شد — در حال ذخیره خروجی، پاکسازی رم و بارگذاری کتاب بعدی...');
        return true;
    }

    async advanceToNext(loaderMsg) {
        this.app.showLoader(loaderMsg);
        try {
            const res = await this.app.fetchWithRetry('/api/batch-folder/complete-current', { method: 'POST' });
            const data = await res.json();
            if (data.error) {
                alert('خطا در پیشروی صف فولدر: ' + data.error);
                return;
            }
            this.queue = data.queue;
            this._lastQueueSig = JSON.stringify(this.queue);
            this.renderQueue();
            await this.loadNextMeta(data.next);
        } catch (e) {
            alert('خطا در ارتباط با سرور هنگام پیشروی صف فولدر.');
        } finally {
            this.app.hideLoader();
        }
    }

    async loadNextMeta(nextMeta) {
        if (nextMeta) {
            if (this.app.clearRetryStateStorage) this.app.clearRetryStateStorage();
            if (this.app.releaseEditorMemory) this.app.releaseEditorMemory();

            // [کلیدی]: ریلود تمیز مرورگر هنگام شروع کتاب بعدی جهت تخلیه ۱۰۰٪ کش گوگل و حافظه رم
            if (this.autoRestart) {
                localStorage.setItem(this.app.autoResumeKey, '1');
                window.location.reload();
                return;
            }

            this.app.projectMeta = nextMeta;
            this.app.renderChaptersList();
            this.app.updateUIStatus(true, `کتاب در حال ترجمه: ${nextMeta.original_name}`);
            this.app.exportBtn.disabled = false;
            this.app.autoBtn.disabled = false;
            await this.app.loadChapter(0);
            this.app.badgeText.textContent = 'کتاب بعدی بارگذاری شد — شروع ترجمه به‌صورت دستی.';
        } else {
            localStorage.removeItem(this.app.autoResumeKey);
            if (this.app.clearRetryStateStorage) this.app.clearRetryStateStorage();
            if (this.app.setStayAwake) this.app.setStayAwake(false);

            this.app.projectMeta = null;
            this.app.updateUIStatus(false, 'صف ترجمه فولدر تکمیل شد ✅');
            const originalTitle = document.title;
            document.title = '✅ ترجمه گروهی فولدر تمام شد';
            setTimeout(() => { document.title = originalTitle; }, 10000);
            try {
                if ('Notification' in window && Notification.permission === 'granted') {
                    new Notification('ترجمه گروهی فولدر', {
                        body: 'ترجمه همه کتاب‌ها تمام شد؛ خروجی‌ها در پوشه فایل‌های اصلی ذخیره شدند.'
                    });
                }
            } catch (e) {}
        }
    }
}

window.addEventListener('DOMContentLoaded', () => {
    window.folderBatchManager = new FolderBatchManager(window.app);
});