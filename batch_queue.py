# =====================================================================
#  batch_queue.py  |  ماژول ترجمه گروهی — سمت سرور
#  ---------------------------------------------------------------------
#  مدیریت صف چند فایل EPUB:
#   - افزودن چندتایی فایل (حتی حین ترجمه)
#   - پایان هر کتاب: خروجی خودکار → پاکسازی → بارگذاری کتاب بعدی
#   - اسکیپ خودکار فایل خراب (error) + پرش دستی + تلاش مجدد
#  وابستگی: epub_utils, epub_pipeline
# =====================================================================
import os
import json
import time
import uuid
import shutil
from flask import Blueprint, request, jsonify

from epub_utils import (
    PROJECTS_ROOT, ACTIVE_PROJECT_DIR, EXTRACT_DIR, META_PATH,
    load_project_meta, load_global_settings
)
from epub_pipeline import do_import_epub, do_export_epub, process_remaining_replacements

BATCH_DIR = os.path.join(PROJECTS_ROOT, 'batch')
BATCH_STAGING_DIR = os.path.join(BATCH_DIR, 'staging')   # فایل‌های در انتظار
BATCH_OUTPUT_DIR = os.path.join(BATCH_DIR, 'output')     # پوشه خروجی پیش‌فرض
BATCH_QUEUE_PATH = os.path.join(BATCH_DIR, 'queue.json')

batch_bp = Blueprint('batch', __name__)


def init_batch_dirs():
    for d in [BATCH_DIR, BATCH_STAGING_DIR, BATCH_OUTPUT_DIR]:
        os.makedirs(d, exist_ok=True)


def load_queue():
    if os.path.exists(BATCH_QUEUE_PATH):
        try:
            with open(BATCH_QUEUE_PATH, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            pass
    return {'mode': 'idle', 'current_id': None, 'items': []}


def save_queue(q):
    with open(BATCH_QUEUE_PATH, 'w', encoding='utf-8') as f:
        json.dump(q, f, ensure_ascii=False, indent=2)


def get_current_item(q):
    return next((it for it in q['items'] if it['id'] == q.get('current_id')), None)


def activate_next_pending(q):
    """
    بارگذاری کتاب در انتظار بعدی داخل پروژه فعال.
    فایل‌های خراب به‌صورت خودکار error خورده و اسکیپ می‌شوند.
    خروجی: {'item', 'meta'} در موفقیت یا None وقتی صف خالی شد.
    """
    while True:
        item = next((it for it in q['items'] if it['status'] == 'pending'), None)
        if item is None:
            q['mode'] = 'idle'
            q['current_id'] = None
            save_queue(q)
            return None

        # پاکسازی پروژه قبلی
        if os.path.exists(ACTIVE_PROJECT_DIR):
            shutil.rmtree(ACTIVE_PROJECT_DIR)
        os.makedirs(EXTRACT_DIR, exist_ok=True)

        if not os.path.exists(item['stored_path']):
            item['status'] = 'error'
            item['error'] = 'فایل اصلی در پوشه انتظار یافت نشد'
            item['finished_at'] = time.time()
            save_queue(q)
            continue

        meta, error = do_import_epub(item['stored_path'], item['base_name'])
        if error:
            # فایل خراب → اسکیپ خودکار و ادامه با فایل بعدی
            item['status'] = 'error'
            item['error'] = error
            item['finished_at'] = time.time()
            save_queue(q)
            continue

        item['status'] = 'processing'
        item['chapters_total'] = len(meta.get('spine', []))
        item['chapters_done'] = 0
        item['error'] = ''
        q['current_id'] = item['id']
        q['mode'] = 'running'
        save_queue(q)
        return {'item': item, 'meta': meta}


# ---------------------------------------------------------------------
# افزودن فایل به صف (چندتایی — حتی حین ترجمه)
# ---------------------------------------------------------------------
@batch_bp.route('/api/batch/add', methods=['POST'])
def batch_add():
    files = request.files.getlist('files')
    if not files:
        return jsonify({'error': 'فایلی ارسال نشده است'}), 400
    init_batch_dirs()
    q = load_queue()
    added = 0
    for f in files:
        if not f.filename or not f.filename.lower().endswith('.epub'):
            continue
        item_id = uuid.uuid4().hex[:10]
        safe_name = os.path.basename(f.filename)
        stored_path = os.path.join(BATCH_STAGING_DIR, f"{item_id}_{safe_name}")
        f.save(stored_path)
        q['items'].append({
            'id': item_id,
            'filename': safe_name,
            'base_name': os.path.splitext(safe_name)[0] or 'book',
            'stored_path': stored_path,
            'status': 'pending',
            'added_at': time.time(),
            'finished_at': None,
            'error': '',
            'output_path': '',
            'chapters_total': 0,
            'chapters_done': 0
        })
        added += 1
    save_queue(q)
    if added == 0:
        return jsonify({'error': 'هیچ فایل EPUB در میان فایل‌های ارسالی یافت نشد'}), 400
    return jsonify({'success': True, 'added': added, 'queue': q})


# ---------------------------------------------------------------------
# وضعیت صف (+ پیشرفت زنده ترجمه فصل‌ها)
# ---------------------------------------------------------------------
@batch_bp.route('/api/batch/queue', methods=['GET'])
def batch_status():
    q = load_queue()
    cur = get_current_item(q)
    if cur and cur['status'] == 'processing' and os.path.exists(META_PATH):
        try:
            m = load_project_meta()
            cur['chapters_done'] = sum(1 for v in m.get('translated_chapters', {}).values() if v)
            cur['chapters_total'] = len(m.get('spine', []))
        except Exception:
            pass
    return jsonify(q)


# ---------------------------------------------------------------------
# شروع صف (یا ازسرگیری بعد از توقف/ری‌استارت)
# ---------------------------------------------------------------------
@batch_bp.route('/api/batch/start', methods=['POST'])
def batch_start():
    q = load_queue()
    # ازسرگیری: اگر کتابی هنوز در حال پردازش است فقط صف را دوباره فعال کن
    cur = get_current_item(q)
    if cur and cur['status'] == 'processing' and os.path.exists(META_PATH):
        q['mode'] = 'running'
        save_queue(q)
        return jsonify({'success': True, 'resumed': True, 'meta': load_project_meta(), 'queue': q})

    if not any(it['status'] == 'pending' for it in q['items']):
        return jsonify({'error': 'هیچ فایلی در صف در انتظار نیست'}), 400

    result = activate_next_pending(q)
    if result is None:
        return jsonify({'error': 'هیچ فایل قابل import باقی نماند (همه مشکل دارند)'}), 400
    return jsonify({'success': True, 'resumed': False, 'meta': result['meta'], 'queue': load_queue()})


# ---------------------------------------------------------------------
# پایان کتاب فعلی: خروجی → پاکسازی → کتاب بعدی
# ---------------------------------------------------------------------
@batch_bp.route('/api/batch/complete-current', methods=['POST'])
def batch_complete_current():
    q = load_queue()
    cur = get_current_item(q)
    if cur is None:
        return jsonify({'error': 'هیچ کتابی در حال پردازش نیست'}), 400

    meta = load_project_meta()
    process_remaining_replacements(meta)   # اعمال واژه‌نامه‌های باقی‌مانده

    g = load_global_settings()
    out_dir = (g.get('export_path') or '').strip() or BATCH_OUTPUT_DIR

    final_path, error = do_export_epub(meta, out_dir)
    if error:
        # خطای خروجی نباید کل صف را متوقف کند — فایل error می‌خورد و صف ادامه می‌یابد
        cur['status'] = 'error'
        cur['error'] = f'خطا در خروجی: {error}'
        exported_to = ''
    else:
        cur['status'] = 'done'
        cur['output_path'] = final_path
        exported_to = final_path
    cur['finished_at'] = time.time()

    next_result = activate_next_pending(q)   # پاکسازی پروژه + بارگذاری بعدی
    return jsonify({
        'success': True,
        'exported_to': exported_to,
        'next': next_result['meta'] if next_result else None,
        'queue': load_queue()
    })


# ---------------------------------------------------------------------
# پرش دستی از فایل در حال ترجمه
# ---------------------------------------------------------------------
@batch_bp.route('/api/batch/skip-current', methods=['POST'])
def batch_skip_current():
    q = load_queue()
    cur = get_current_item(q)
    if cur is None:
        return jsonify({'error': 'هیچ فایلی در حال پردازش نیست'}), 400
    cur['status'] = 'skipped'
    cur['error'] = 'پرش توسط کاربر'
    cur['finished_at'] = time.time()
    next_result = activate_next_pending(q)
    return jsonify({
        'success': True,
        'next': next_result['meta'] if next_result else None,
        'queue': load_queue()
    })


# ---------------------------------------------------------------------
# توقف صف (کتاب فعلی برای ادامه دستی در ویرایشگر می‌ماند)
# ---------------------------------------------------------------------
@batch_bp.route('/api/batch/stop', methods=['POST'])
def batch_stop():
    q = load_queue()
    q['mode'] = 'idle'
    save_queue(q)
    return jsonify({'success': True, 'queue': q})


# ---------------------------------------------------------------------
# حذف یک آیتم از صف
# ---------------------------------------------------------------------
@batch_bp.route('/api/batch/remove/<item_id>', methods=['POST'])
def batch_remove(item_id):
    q = load_queue()
    item = next((it for it in q['items'] if it['id'] == item_id), None)
    if item is None:
        return jsonify({'error': 'آیتم یافت نشد'}), 404
    if item['status'] == 'processing':
        return jsonify({'error': 'فایل در حال ترجمه قابل حذف نیست — ابتدا آن را اسکیپ کنید'}), 400
    q['items'] = [it for it in q['items'] if it['id'] != item_id]
    if os.path.exists(item['stored_path']):
        try:
            os.remove(item['stored_path'])
        except Exception:
            pass
    save_queue(q)
    return jsonify({'success': True, 'queue': q})


# ---------------------------------------------------------------------
# تلاش مجدد: بازگرداندن فایل اسکیپ/خطا/انجام‌شده به صف انتظار
# ---------------------------------------------------------------------
@batch_bp.route('/api/batch/retry/<item_id>', methods=['POST'])
def batch_retry(item_id):
    q = load_queue()
    item = next((it for it in q['items'] if it['id'] == item_id), None)
    if item is None:
        return jsonify({'error': 'آیتم یافت نشد'}), 404
    if item['status'] in ('error', 'skipped', 'done'):
        item['status'] = 'pending'
        item['error'] = ''
        item['finished_at'] = None
        item['output_path'] = ''
        item['chapters_done'] = 0
    save_queue(q)
    return jsonify({'success': True, 'queue': q})


# ---------------------------------------------------------------------
# پاک کردن آیتم‌های خاتمه‌یافته (انجام‌شده / خطا / اسکیپ)
# ---------------------------------------------------------------------
@batch_bp.route('/api/batch/clear-finished', methods=['POST'])
def batch_clear_finished():
    q = load_queue()
    kept = []
    for it in q['items']:
        if it['status'] in ('done', 'error', 'skipped'):
            if os.path.exists(it['stored_path']):
                try:
                    os.remove(it['stored_path'])
                except Exception:
                    pass
        else:
            kept.append(it)
    q['items'] = kept
    save_queue(q)
    return jsonify({'success': True, 'queue': q})