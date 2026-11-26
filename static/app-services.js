// =====================================================================
//  app-services.js  |  سرویس‌های ورودی/خروجی و داده
//  ---------------------------------------------------------------------
//  شامل: آپلود EPUB/فونت/پیش‌نویس، خروجی‌ها، تنظیمات سراسری،
//        کتابخانه واژگان و فونت زنده ادیتور
//  ترتیب لود: ۳ (آخرین فایل — راه‌اندازی نهایی نیز اینجاست)
// =====================================================================

Object.assign(EpubTranslatorApp.prototype, {

    // =================================================================
    // آپلود فایل EPUB
    // =================================================================
    async handleEpubUpload(file) {
        if (!file) return;
        this.showLoader("در حال بارگذاری و تحلیل فایل کتاب...");
        const formData = new FormData();
        formData.append('file', file);
        try {
            this.setLoaderProgress(30);
            const res = await fetch('/api/import', {
                method: 'POST',
                body: formData
            });
            this.setLoaderProgress(80);
            const data = await res.json();
            if (data.error) {
                alert(data.error);
                this.updateUIStatus(false, "خطا در تحلیل");
            } else {
                this.projectMeta = data;
                this.renderChaptersList();
                this.updateUIStatus(true, "کتاب با موفقیت لود شد");
                this.exportBtn.disabled = false;
                this.autoBtn.disabled = false;
                await this.loadChapter(0);
            }
        } catch (e) {
            alert("خطا در برقراری ارتباط با سرور");
        } finally {
            this.hideLoader();
        }
    },

    // =================================================================
    // آپلود فونت سفارشی
    // =================================================================
    async handleFontUpload(file) {
        if (!file) return;
        this.showLoader("در حال تنظیم و آپلود فونت سفارشی...");
        const formData = new FormData();
        formData.append('file', file);
        try {
            const res = await fetch('/api/project/font', {
                method: 'POST',
                body: formData
            });
            const data = await res.json();
            if (data.success) {
                alert("فونت سفارشی ثبت شد. در زمان خروجی اعمال می‌شود.");
                this.loadEditorFont();
            } else {
                alert(data.error || "خطا در تنظیم فونت");
            }
        } catch (e) {
            alert("خطا در آپلود فونت");
        } finally {
            this.hideLoader();
        }
    },

    // =================================================================
    // پیش‌نویس: ذخیره و بازیابی
    // =================================================================
    exportDraftZip() {
        if (!this.projectMeta) {
            alert("پروژه فعالی وجود ندارد.");
            return;
        }
        this.showLoader("در حال جمع‌آوری فصول ترجمه‌شده و ایجاد پشتیبان سبک...");
        window.location.href = '/api/project/draft/export';
        setTimeout(() => this.hideLoader(), 1500);
    },

    async handleDraftUpload(file) {
        if (!file) return;
        this.showLoader("در حال اعمال پیش‌نویس متنی روی فصول اصلی...");
        const formData = new FormData();
        formData.append('file', file);
        try {
            const res = await fetch('/api/project/draft/import', {
                method: 'POST',
                body: formData
            });
            const data = await res.json();
            if (data.error) {
                alert(data.error);
            } else {
                alert("بک‌آپ پیش‌نویس با موفقیت همگام‌سازی شد.");
                this.projectMeta = data.meta;
                this.renderChaptersList();
                this.updateUIStatus(true, "پیش‌نویس بازیابی شد");
                await this.loadChapter(this.projectMeta.current_index || 0, 0);
            }
        } catch (e) {
            alert("خطا در پردازش فایل پیش‌نویس");
        } finally {
            this.hideLoader();
        }
    },

    // =================================================================
    // خروجی نهایی EPUB
    // =================================================================
    async exportEpub() {
        this.showLoader("در حال بازسازی ساختار کتاب و ایجاد خروجی نهایی...");
        this.setLoaderProgress(20);
        try {
            const res = await fetch('/api/export');
            this.setLoaderProgress(70);
            const contentType = res.headers.get("content-type");
            if (contentType && contentType.includes("application/json")) {
                const data = await res.json();
                if (data.success) {
                    alert(`خروجی با موفقیت در پوشه سرور ذخیره شد:\n${data.saved_to}`);
                } else {
                    alert(`خطا در خروجی: ${data.error}`);
                }
            } else {
                const blob = await res.blob();
                const url = window.URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = this.projectMeta ? `${this.projectMeta.original_name}_fa.epub` : 'translated_book_fa.epub';
                document.body.appendChild(a);
                a.click();
                a.remove();
            }
        } catch (e) {
            alert("خطا در برقراری ارتباط با وب‌سرویس خروجی.");
        } finally {
            this.hideLoader();
        }
    },

    // =================================================================
    // تنظیمات سراسری
    // =================================================================
    async loadGlobalSettings() {
        try {
            const res = await fetch('/api/project/global-settings');
            const data = await res.json();
            if (data) {
                if (data.stability_delay) this.delaySelect.value = data.stability_delay;
                if (data.buffer_percentage) {
                    this.bufferPercentage = parseInt(data.buffer_percentage);
                    this.bufferSelect.value = data.buffer_percentage;
                }
                if (data.enable_splitting !== undefined) {
                    this.splitToggle.checked = data.enable_splitting;
                }
                if (data.enable_coloring !== undefined) {
                    this.colorToggle.checked = data.enable_coloring;
                }
                if (data.color_quotes) this.colorQuotes.value = data.color_quotes;
                if (data.color_italics) this.colorItalics.value = data.color_italics;
                if (data.color_bold) this.colorBold.value = data.color_bold;
                if (data.export_path) this.exportPathInput.value = data.export_path;
                if (data.sentinel_count) {
                    this.sentinelCount = parseInt(data.sentinel_count);
                    this.sentinelSelect.value = data.sentinel_count;
                }
            }
        } catch (e) {
            console.error("خطا در بارگذاری تنظیمات سراسری:", e);
        }
    },

    async saveGlobalSettings() {
        const payload = {
            stability_delay: this.delaySelect.value,
            buffer_percentage: this.bufferSelect.value,
            enable_splitting: this.splitToggle.checked,
            enable_coloring: this.colorToggle.checked,
            color_quotes: this.colorQuotes.value,
            color_italics: this.colorItalics.value,
            color_bold: this.colorBold.value,
            export_path: this.exportPathInput.value.trim(),
            sentinel_count: this.sentinelSelect.value
        };
        try {
            await fetch('/api/project/global-settings', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify(payload)
            });
        } catch (e) {
            console.error("خطا در همگام‌سازی تنظیمات سراسری:", e);
        }
    },

    // =================================================================
    // کتابخانه واژگان
    // =================================================================
    async loadLibrary() {
        try {
            const res = await fetch('/api/project/library');
            this.library = await res.json();
            this.renderLibraryRows();
        } catch (e) {
            console.error("خطا در لود کتابخانه واژگان:", e);
        }
    },

    async saveLibraryToServer() {
        try {
            await fetch('/api/project/library', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify(this.library)
            });
        } catch (e) {
            console.error("خطا در همگام‌سازی واژه‌نامه:", e);
        }
    },

    renderLibraryRows() {
        this.libraryRows.innerHTML = "";
        this.library.forEach((entry, index) => {
            const row = document.createElement('tr');
            if (this.selectedLibRowIndex === index) {
                row.className = "selected-row";
            }
            row.innerHTML = `
                <td>${index + 1}</td>
                <td>${entry.old}</td>
                <td>${entry.new}</td>
                <td><button class="btn" style="padding: 2px 8px; background: #feb2b2; color: #9b2c2c;" onclick="app.deleteLibraryEntry(${index}); event.stopPropagation();">حذف</button></td>
            `;
            row.addEventListener('click', () => {
                this.selectedLibRowIndex = this.selectedLibRowIndex === index ? null : index;
                this.renderLibraryRows();
            });
            this.libraryRows.appendChild(row);
        });
    },

    addLibraryEntry() {
        const oldVal = this.libOldInput.value.trim();
        const newVal = this.libNewInput.value.trim();
        if (!oldVal || !newVal) {
            alert("لطفاً فیلدهای واژه اصلی و جایگزین را به درستی پر کنید.");
            return;
        }
        this.library.push({ old: oldVal, new: newVal });
        this.libOldInput.value = "";
        this.libNewInput.value = "";
        this.renderLibraryRows();
        this.saveLibraryToServer();
    },

    deleteLibraryEntry(index) {
        this.library.splice(index, 1);
        if (this.selectedLibRowIndex === index) this.selectedLibRowIndex = null;
        this.renderLibraryRows();
        this.saveLibraryToServer();
    },

    moveLibraryRow(direction) {
        const idx = this.selectedLibRowIndex;
        if (idx === null) return;
        const targetIdx = idx + direction;
        if (targetIdx < 0 || targetIdx >= this.library.length) return;
        const temp = this.library[idx];
        this.library[idx] = this.library[targetIdx];
        this.library[targetIdx] = temp;
        this.selectedLibRowIndex = targetIdx;
        this.renderLibraryRows();
        this.saveLibraryToServer();
    },

    showLibraryModal() {
        this.libraryModal.style.display = 'flex';
    },

    hideLibraryModal() {
        this.libraryModal.style.display = 'none';
    },

    // =================================================================
    // فونت زنده ادیتور
    // =================================================================
    async loadEditorFont() {
        try {
            const res = await fetch('/api/project/global-settings');
            const data = await res.json();
            if (data && data.font_filename) {
                let fontStyle = document.getElementById('dynamic-editor-font');
                if (!fontStyle) {
                    fontStyle = document.createElement('style');
                    fontStyle.id = 'dynamic-editor-font';
                    document.head.appendChild(fontStyle);
                }
                fontStyle.innerHTML = `
                    @font-face {
                        font-family: 'EditorCustomFont';
                        src: url('/api/project/global-fonts/${data.font_filename}?t=${Date.now()}');
                    }
                    #editor {
                        font-family: 'EditorCustomFont', 'Noto Sans CJK JP', 'Noto Sans CJK KR', 'Noto Sans CJK SC', 'Microsoft YaHei', Tahoma, Arial, sans-serif !important;
                    }
                `;
            }
        } catch (e) {
            console.error("خطا در بارگذاری فونت زنده ادیتور:", e);
        }
    }
});

// =====================================================================
// راه‌اندازی نهایی — تنها پس از آنکه هر سه فایل پروتوتایپ را کامل کردند
// =====================================================================
window.addEventListener('DOMContentLoaded', () => {
    window.app = new EpubTranslatorApp();
});