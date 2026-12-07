// =====================================================================
//  app-batch.js  |  ماژول ترجمه گروهی — صف چند کتاب (بهینه و ضد نشت رم)
// =====================================================================

class BatchManager {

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
            const summary = this.panel.querySelector('#bp-summary');
            if (!online && summary) {
                summary.innerHTML = '⚠ <b>اینترنت قطع شد</b> — صف پس از برقراری اتصال به‌صورت خودکار ادامه می‌یابد.';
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
            #batch-panel {
                position: fixed; bottom: 16px; left: 16px;
                width: 360px; max-height: 75vh;
                background: #fff; border: 1px solid #cbd5e0; border-radius: 10px;
                box-shadow: 0 12px 32px rgba(0,0,0,.18);
                z-index: 10001; display: flex; flex-direction: column;
                overflow: hidden; font-size: 12px;
            }
            #batch-panel.flash { box-shadow: 0 0 0 3px #38a169, 0 12px 32px rgba(0,0,0,.18); }
            .bp-header { background: #2b6cb0; color: #fff; padding: 10px 14px;
                display: flex; justify-content: space-between; align-items: center; }
            .bp-title { font-weight: bold; font-size: 13px; }
            .bp-close { background: none; border: none; color: #fff; font-size: 18px;
                cursor: pointer; transition: transform .15s; }
            .bp-close:hover { transform: scale(1.25); }
            .bp-controls { display: flex; flex-wrap: wrap; gap: 6px; padding: 10px;
                border-bottom: 1px solid #e2e8f0; }
            .bp-btn { padding: 5px 9px !important; font-size: 11px !important; }
            .bp-auto { display: block; padding: 7px 12px; font-size: 11px; color: #4a5568;
                border-bottom: 1px solid #e2e8f0; cursor: pointer; user-select: none; }
            .bp-auto:hover { background: #f7fafc; }
            .bp-drop { margin: 10px; padding: 14px; border: 2px dashed #90cdf4;
                border-radius: 8px; text-align: center; color: #3182ce; background: #ebf8ff;
                transition: all .15s; }
            .bp-drop.dragover { background: #bee3f8; border-color: #3182ce; transform: scale(1.02); }
            .bp-list { flex: 1; overflow-y: auto; padding: 0 10px 10px;
                display: flex; flex-direction: column; gap: 6px; }
            .bp-empty { text-align: center; color: #a0aec0; padding: 18px 0; }
            .bp-item { border: 1px solid #e2e8f0; border-right: 4px solid #a0aec0;
                border-radius: 6px; padding: 8px 10px; background: #fff;
                transition: box-shadow .15s; animation: bpSlideIn .25s ease; }
            @keyframes bpSlideIn { from { opacity: 0; transform: translateY(-6px); }
                to { opacity: 1; transform: none; } }
            .bp-item:hover { box-shadow: 0 2px 8px rgba(0,0,0,.08); }
            .bp-item.current { background: #fffaf0; border-right-color: #dd6b20; }
            .bp-item.st-done { border-right-color: #38a169; }
            .bp-item.st-error { border-right-color: #e53e3e; background: #fff5f5; }
            .bp-item.st-skipped { border-right-color: #d69e2e; background: #fffff0; }
            .bp-item.st-processing { border-right-color: #3182ce; }
            .bp-item-row { display: flex; align-items: center; gap: 8px; }
            .bp-idx { background: #edf2f7; border-radius: 50%; width: 20px; height: 20px;
                display: inline-flex; align-items: center; justify-content: center;
                font-weight: bold; flex-shrink: 0; font-size: 10px; }
            .bp-name { flex: 1; overflow: hidden; text-overflow: ellipsis;
                white-space: nowrap; font-weight: bold; }
            .bp-status { font-size: 10px; padding: 2px 8px; border-radius: 10px;
                background: #edf2f7; white-space: nowrap; }
            .st-done .bp-status { background: #c6f6d5; color: #22543d; }
            .st-error .bp-status { background: #fed7d7; color: #822727; }
            .st-skipped .bp-status { background: #fefcbf; color: #744210; }
            .st-processing .bp-status { background: #bee3f8; color: #2a4365; }
            .bp-progress { height: 6px; background: #e2e8f0; border-radius: 3px;
                margin-top: 7px; overflow: hidden; }
            .bp-progress-fill { height: 100%; border-radius: 3px;
                background: linear-gradient(90deg, #3182ce, #38a169); transition: width .4s; }
            .bp-progress-txt { font-size: 10px; color: #718096; margin-top: 3px; }
            .bp-err { font-size: 10px; color: #c53030; margin-top: 5px; word-break: break-word; }
            .bp-out { font-size: 10px; color: #2f855a; margin-top: 5px; word-break: break-all; }
            .bp-item-actions { display: flex; gap: 6px; margin-top: 6px; }
            .bp-act { font-size: 10px; padding: 3px 8px; border-radius: 4px;
                border: 1px solid #cbd5e0; background: #f7fafc; cursor: pointer;
                transition: background .15s; }
            .bp-act:hover { background: #e2e8f0; }
            .bp-summary { padding: 8px 12px; border-top: 1px solid #e2e8f0;
                background: #f7fafc; font-size: 11px; color: #4a5568; }
            .batch-count { background: #e53e3e; color: #fff; border-radius: 10px;
                padding: 1px 7px; font-size: 10px; margin-right: 4px; }
        `;
        document.head.appendChild(style);
    }

    buildUI() {
        this.toolbarBtn = document.createElement('button');
        this.toolbarBtn.className = 'btn btn-secondary';
        this.toolbarBtn.innerHTML = '📚 ترجمه گروهی <span id="batch-count" class="batch-count" style="display:none;">0</span>';
        this.toolbarBtn.classList.add('notranslate');
        this.toolbarBtn.setAttribute('translate', 'no');
        const toolbar = document.querySelector('.toolbar-actions');
        (toolbar || document.body).appendChild(this.toolbarBtn);

        this.panel = document.createElement('div');
        this.panel.id = 'batch-panel';
        this.panel.style.display = 'none';
        this.panel.innerHTML = `
            <div class="bp-header">
                <span class="bp-title">📚 صف ترجمه گروهی</span>
                <button class="bp-close" id="bp-close" title="بستن">×</button>
            </div>
            <div class="bp-controls">
                <button class="btn btn-primary bp-btn" id="bp-add">➕ افزودن فایل</button>
                <button class="btn btn-success bp-btn" id="bp-start">▶ شروع صف</button>
                <button class="btn btn-secondary bp-btn" id="bp-stop">⏸ توقف</button>
                <button class="btn btn-secondary bp-btn" id="bp-skip">⏭ پرش از فعلی</button>
                <button class="btn btn-secondary bp-btn" id="bp-clear">🧹 پاک‌کردن خاتمه‌یافته‌ها</button>
            </div>
            <label class="bp-auto">
                <input type="checkbox" id="bp-autorestart" checked>
                شروع خودکار ترجمه کتاب بعدی پس از پایان هر کتاب
            </label>
            <div class="bp-drop" id="bp-drop">
                فایل‌های EPUB را اینجا رها کنید<br>
                <small>(چند فایل همزمان — حتی حین ترجمه)</small>
            </div>
            <div class="bp-list" id="bp-list"></div>
            <div class="bp-summary" id="bp-summary"></div>
        `;
        this.panel.classList.add('notranslate');
        this.panel.setAttribute('translate', 'no');
        document.body.appendChild(this.panel);

        this.fileInput = document.createElement('input');
        this.fileInput.type = 'file';
        this.fileInput.accept = '.epub';
        this.fileInput.multiple = true;
        this.fileInput.style.display = 'none';
        document.body.appendChild(this.fileInput);
    }

    bindEvents() {
        this.toolbarBtn.addEventListener('click', () => this.togglePanel());
        this.panel.querySelector('#bp-close').addEventListener('click', () => this.togglePanel(false));
        this.panel.querySelector('#bp-add').addEventListener('click', () => this.fileInput.click());
        this.fileInput.addEventListener('change', (e) => {
            this.addFiles(e.target.files);
            e.target.value = '';
        });
        this.panel.querySelector('#bp-start').addEventListener('click', () => this.startBatch());
        this.panel.querySelector('#bp-stop').addEventListener('click', () => this.stopBatch());
        this.panel.querySelector('#bp-skip').addEventListener('click', () => this.skipCurrent());
        this.panel.querySelector('#bp-clear').addEventListener('click', () => this.clearFinished());
        this.panel.querySelector('#bp-autorestart').addEventListener('change', (e) => {
            this.autoRestart = e.target.checked;
        });

        const drop = this.panel.querySelector('#bp-drop');
        ['dragenter', 'dragover'].forEach(ev => drop.addEventListener(ev, (e) => {
            e.preventDefault();
            e.stopPropagation();
            drop.classList.add('dragover');
        }));
        ['dragleave', 'drop'].forEach(ev => drop.addEventListener(ev, (e) => {
            e.preventDefault();
            e.stopPropagation();
            drop.classList.remove('dragover');
        }));
        drop.addEventListener('drop', (e) => {
            if (e.dataTransfer.files.length) this.addFiles(e.dataTransfer.files);
        });

        this.panel.querySelector('#bp-list').addEventListener('click', (e) => {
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
            const res = await fetch('/api/batch/queue');
            const fresh = await res.json();
            const freshSig = JSON.stringify(fresh);
            if (!forceRender && this._lastQueueSig === freshSig) {
                return;
            }
            this._lastQueueSig = freshSig;
            this.queue = fresh;
            this.renderQueue();
            this.updateToolbarCount();
        } catch (e) {}
    }

    updateToolbarCount() {
        const badge = document.getElementById('batch-count');
        if (!badge) return;
        const pending = (this.queue.items || []).filter(i => i.status === 'pending').length;
        badge.textContent = pending;
        badge.style.display = pending > 0 ? 'inline-block' : 'none';
    }

    renderQueue() {
        const list = this.panel.querySelector('#bp-list');
        const summary = this.panel.querySelector('#bp-summary');
        const items = this.queue.items || [];

        if (!items.length) {
            list.innerHTML = '<p class="bp-empty">صف خالی است — فایل EPUB را با دکمه بالا اضافه کنید یا اینجا بکشید و رها کنید.</p>';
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
                    <div class="bp-progress"><div class="bp-progress-fill" style="width:${pct}%"></div></div>
                    <div class="bp-progress-txt">${done} از ${it.chapters_total} فصل ترجمه شده (${pct}٪)</div>`;
            }
            if (it.error) extra += `<div class="bp-err">⚠ ${it.error}</div>`;
            if (it.output_path) extra += `<div class="bp-out">💾 ${it.output_path}</div>`;

            let actions = '';
            if (it.status === 'pending') {
                actions = `<button class="bp-act" data-act="remove" data-id="${it.id}">✕ حذف</button>`;
            } else if (['done', 'skipped', 'error'].includes(it.status)) {
                actions = `
                    <button class="bp-act" data-act="retry" data-id="${it.id}">↻ بازگشت به صف</button>
                    <button class="bp-act" data-act="remove" data-id="${it.id}">✕ حذف</button>`;
            }

            return `
                <div class="bp-item ${cls} ${isCurrent ? 'current' : ''}">
                    <div class="bp-item-row">
                        <span class="bp-idx">${i + 1}</span>
                        <span class="bp-name" title="${it.filename}">${it.filename}</span>
                        <span class="bp-status">${label}</span>
                    </div>
                    ${extra}
                    ${actions ? `<div class="bp-item-actions">${actions}</div>` : ''}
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
        this.panel.querySelector('#bp-start').disabled = running || (!hasPending && !hasResumable);
        this.panel.querySelector('#bp-stop').disabled = !running;
        this.panel.querySelector('#bp-skip').disabled = !running;
    }

    async addFiles(fileList) {
        const files = Array.from(fileList).filter(f => f.name.toLowerCase().endsWith('.epub'));
        if (!files.length) {
            alert('فقط فایل‌های EPUB می‌توانند به صف اضافه شوند.');
            return;
        }
        const fd = new FormData();
        files.forEach(f => fd.append('files', f));
        this.app.showLoader(`در حال افزودن ${files.length} فایل به صف...`);
        try {
            const res = await this.app.fetchWithRetry('/api/batch/add', { method: 'POST', body: fd });
            const data = await res.json();
            if (data.error) {
                alert(data.error);
                return;
            }
            this.queue = data.queue;
            this._lastQueueSig = JSON.stringify(this.queue);
            this.renderQueue();
            this.updateToolbarCount();
            this.panel.classList.add('flash');
            setTimeout(() => this.panel.classList.remove('flash'), 900);
        } catch (e) {
            alert('خطا در افزودن فایل به صف.');
        } finally {
            this.app.hideLoader();
        }
    }

    async startBatch() {
        const isResume = this.queue.current_id &&
            this.queue.items.some(i => i.id === this.queue.current_id && i.status === 'processing');
        if (!isResume) {
            const hasPending = this.queue.items.some(i => i.status === 'pending');
            if (!hasPending) {
                alert('هیچ فایل در انتظاری در صف نیست.');
                return;
            }
            if (this.app.projectMeta &&
                !confirm('پروژه فعال فعلی با اولین فایل صف جایگزین می‌شود. ادامه می‌دهید؟')) {
                return;
            }
        }
        if ('Notification' in window && Notification.permission === 'default') {
            Notification.requestPermission();
        }
        this.app.showLoader('در حال بارگذاری فایل از صف...');
        try {
            await fetch('/api/batch-folder/stop', { method: 'POST' });
            if (window.folderBatchManager) {
                window.folderBatchManager.queue.mode = 'idle';
                window.folderBatchManager.renderQueue();
            }
        } catch (e) {}
        try {
            const res = await this.app.fetchWithRetry('/api/batch/start', { method: 'POST' });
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
                this.app.badgeText.textContent = 'صف ترجمه گروهی ازسرگیری شد.';
            } else {
                await this.loadNextMeta(data.meta);
            }
        } catch (e) {
            alert('خطا در شروع صف.');
        } finally {
            this.app.hideLoader();
        }
    }

    async stopBatch() {
        try {
            const res = await fetch('/api/batch/stop', { method: 'POST' });
            const data = await res.json();
            this.queue = data.queue;
            this._lastQueueSig = JSON.stringify(this.queue);
            this.renderQueue();
            this.app.badgeText.textContent = 'صف متوقف شد — کتاب فعلی برای ادامه دستی باقی ماند.';
        } catch (e) {
            alert('خطا در توقف صف.');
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
            const res = await this.app.fetchWithRetry('/api/batch/skip-current', { method: 'POST' });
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
            const res = await fetch(`/api/batch/remove/${id}`, { method: 'POST' });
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
            const res = await fetch(`/api/batch/retry/${id}`, { method: 'POST' });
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
        if (!confirm('آیتم‌های انجام‌شده، اسکیپ‌شده و خطادار از صف حذف می‌شوند. ادامه؟')) return;
        try {
            const res = await fetch('/api/batch/clear-finished', { method: 'POST' });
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
            const res = await this.app.fetchWithRetry('/api/batch/complete-current', { method: 'POST' });
            const data = await res.json();
            if (data.error) {
                alert('خطا در پیشروی صف: ' + data.error);
                return;
            }
            this.queue = data.queue;
            this._lastQueueSig = JSON.stringify(this.queue);
            this.renderQueue();
            await this.loadNextMeta(data.next);
        } catch (e) {
            alert('خطا در ارتباط با سرور هنگام پیشروی صف.');
        } finally {
            this.app.hideLoader();
        }
    }

    async loadNextMeta(nextMeta) {
        if (nextMeta) {
            if (this.app.clearRetryStateStorage) this.app.clearRetryStateStorage();
            if (this.app.releaseEditorMemory) this.app.releaseEditorMemory();

            // [کلیدی]: تخلیه ۱۰۰٪ رم مرورگر و کش گوگل با رفرش ایزوله هنگام شروع کتاب جدید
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
            this.app.updateUIStatus(false, 'صف ترجمه گروهی تکمیل شد ✅');
            const originalTitle = document.title;
            document.title = '✅ ترجمه گروهی تمام شد';
            setTimeout(() => { document.title = originalTitle; }, 10000);
            try {
                if ('Notification' in window && Notification.permission === 'granted') {
                    new Notification('ترجمه گروهی', {
                        body: 'ترجمه همه کتاب‌های صف تمام شد و در پوشه خروجی ذخیره شدند.'
                    });
                }
            } catch (e) {}
        }
    }
}

window.addEventListener('DOMContentLoaded', () => {
    window.batchManager = new BatchManager(window.app);
});