# =====================================================================
#  epub_utils.py  |  مسیرها، تنظیمات و ابزارهای پایه (اصلاح‌شده)
# =====================================================================
import os
import json
import time

PROJECTS_ROOT = 'projects'
ACTIVE_PROJECT_DIR = os.path.join(PROJECTS_ROOT, 'active_project')
EXTRACT_DIR = os.path.join(ACTIVE_PROJECT_DIR, 'extracted')
META_PATH = os.path.join(ACTIVE_PROJECT_DIR, 'meta.json')
GLOBAL_DIR = os.path.join(PROJECTS_ROOT, 'global')
GLOBAL_FONTS_DIR = os.path.join(GLOBAL_DIR, 'Fonts')
GLOBAL_LIBRARY_PATH = os.path.join(GLOBAL_DIR, 'library.json')
GLOBAL_SETTINGS_PATH = os.path.join(GLOBAL_DIR, 'settings.json')


def init_directories():
    """ایجاد پوشه‌های پایه پروژه در اولین اجرا"""
    for dir_name in [PROJECTS_ROOT, ACTIVE_PROJECT_DIR, EXTRACT_DIR, GLOBAL_DIR, GLOBAL_FONTS_DIR]:
        if not os.path.exists(dir_name):
            os.makedirs(dir_name)


def load_project_meta():
    if os.path.exists(META_PATH):
        try:
            with open(META_PATH, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_project_meta(meta):
    with open(META_PATH, 'w', encoding='utf-8') as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)


def load_global_settings():
    if os.path.exists(GLOBAL_SETTINGS_PATH):
        try:
            with open(GLOBAL_SETTINGS_PATH, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            pass
    # تنظیم پیش‌فرض: تقسیم‌بندی در ابتدا غیرفعال است و فقط با سرریز یا انتخاب دستی فعال می‌شود.
    # تعداد نقاط بررسی پیش‌فرض روی ۲ نقطه ثابت تنظیم شده است.
    return {
        "stability_delay": "3000",
        "buffer_percentage": "30",
        "enable_splitting": False,
        "enable_coloring": True,
        "color_quotes": "#ff4d4d",
        "color_italics": "#2ecc71",
        "color_bold": "#3498db",
        "export_path": "",
        "sentinel_count": 2
    }


def save_global_settings(settings):
    with open(GLOBAL_SETTINGS_PATH, 'w', encoding='utf-8') as f:
        json.dump(settings, f, ensure_ascii=False, indent=2)


def safe_write_text(path, content, retries=8, delay=0.25):
    """
    نوشتن اتمی و امن فایل متنی با جایگزینی فایل موقت .tmp
    """
    tmp_path = path + '.tmp'

    def write_tmp():
        with open(tmp_path, 'w', encoding='utf-8') as f:
            f.write(content)
            f.flush()
            try:
                os.fsync(f.fileno())
            except Exception:
                pass

    write_tmp()
    for attempt in range(retries):
        try:
            os.replace(tmp_path, path)
            return True
        except OSError:
            if attempt < retries - 1:
                time.sleep(delay)
                if not os.path.exists(tmp_path):
                    try:
                        write_tmp()
                    except Exception:
                        pass
    os.replace(tmp_path, path)
    return True


def safe_extract_zip(zip_file, dest_dir, allowed_names=None):
    """
    استخراج امن آرشیو ZIP با دفاع کامل در برابر Zip-Slip.

    - مسیرهای مطلق و عبارات '..' رد می‌شوند.
    - خروجی همیشه داخل dest_dir باقی می‌ماند.
    - allowed_names: لیست سفید دقیق نام‌های مجاز (اختیاری).
    """
    dest_abs = os.path.abspath(dest_dir)
    for member in zip_file.infolist():
        name = member.filename.replace('\\', '/')
        if name.startswith('/') or name.startswith('..') or '/../' in name:
            raise ValueError(f'مسیر نامعتبر در آرشیو: {name}')
        if allowed_names is not None and name not in allowed_names:
            continue
        target = os.path.abspath(os.path.join(dest_abs, name))
        if os.path.commonpath([dest_abs, target]) != dest_abs:
            raise ValueError(f'مسیر خارج از مقصد در آرشیو: {name}')
        zip_file.extract(member, dest_abs)