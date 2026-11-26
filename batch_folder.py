# =====================================================================
#  batch_folder.py  |  ترجمه گروهی با آدرس فولدر (متصل به Go و ضد انباشت کش)
# =====================================================================
import os
import gc
import re
import json
import time
import uuid
import shutil
import zipfile
import xml.etree.ElementTree as ET
from flask import Blueprint, request, jsonify

from epub_utils import PROJECTS_ROOT, ACTIVE_PROJECT_DIR, EXTRACT_DIR, META_PATH, load_project_meta
from epub_pipeline import do_import_epub, do_export_epub, process_remaining_replacements
from go_bridge import go_scan_folder, go_find_cover, call_go

FOLDER_BATCH_DIR = os.path.join(PROJECTS_ROOT, 'batch_folder')
FOLDER_STAGING_DIR = os.path.join(FOLDER_BATCH_DIR, 'staging')
FOLDER_QUEUE_PATH = os.path.join(FOLDER_BATCH_DIR, 'queue.json')

folder_bp = Blueprint('batch_folder', __name__)
IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.gif', '.bmp', '.avif'}


def init_folder_dirs():
    for d in [FOLDER_BATCH_DIR, FOLDER_STAGING_DIR]:
        os.makedirs(d, exist_ok=True)


def load_folder_queue():
    if os.path.exists(FOLDER_QUEUE_PATH):
        try:
            with open(FOLDER_QUEUE_PATH, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            pass
    return {'mode': 'idle', 'current_id': None, 'items': [], 'last_report': None}


def save_folder_queue(q):
    with open(FOLDER_QUEUE_PATH, 'w', encoding='utf-8') as f:
        json.dump(q, f, ensure_ascii=False, indent=2)


def get_current_folder_item(q):
    return next((it for it in q['items'] if it['id'] == q.get('current_id')), None)


def scan_folder_for_epubs(folder_path):
    to_q, skipped = go_scan_folder(folder_path)
    if to_q is not None and skipped is not None:
        return to_q, skipped

    all_epubs = []
    for root, _, files in os.walk(folder_path):
        for name in files:
            if name.lower().endswith('.epub'):
                all_epubs.append(os.path.join(root, name))

    to_queue = []
    skipped_pairs = []
    for path in sorted(all_epubs):
        base = os.path.basename(path)
        stem, _ = os.path.splitext(base)
        if stem.lower().endswith('_fa'):
            continue
        directory = os.path.dirname(path)
        output_name = f"{stem}_fa.epub"
        output_path = os.path.join(directory, output_name)
        if os.path.exists(output_path):
            skipped_pairs.append({'source': path, 'output': output_path})
        else:
            to_queue.append(path)
    return to_queue, skipped_pairs


def find_cover_image_path(zf, epub_path=None):
    if epub_path and os.path.exists(epub_path):
        cover = go_find_cover(epub_path)
        if cover:
            return cover

    for name in zf.namelist():
        base = os.path.basename(name).lower()
        name_stem, ext = os.path.splitext(base)
        if ext in IMAGE_EXTENSIONS and 'cover' in name_stem:
            return name
    return None


def _stream_copy_entry(zin, zout, item, filename, compress_type=None):
    """[بهینه‌سازی]: کپی استریمینگ به‌جای بارگذاری کامل فایل در رم"""
    zi = zipfile.ZipInfo(filename, date_time=item.date_time)
    zi.compress_type = compress_type if compress_type is not None else item.compress_type
    zi.external_attr = item.external_attr
    with zin.open(item, 'r') as src:
        with zout.open(zi, 'w') as dst:
            shutil.copyfileobj(src, dst, 512 * 1024)


def strip_non_cover_images_from_epub(epub_path):
    if not os.path.exists(epub_path):
        return False, "فایل مبدأ یافت نشد"

    tmp_path = epub_path + '.strip.tmp'
    try:
        with zipfile.ZipFile(epub_path, 'r') as zin:
            cover_zip_path = find_cover_image_path(zin, epub_path)
            norm_cover = os.path.normpath(cover_zip_path).replace('\\', '/').lower() if cover_zip_path else None

            with zipfile.ZipFile(tmp_path, 'w', compression=zipfile.ZIP_DEFLATED) as zout:
                for item in zin.infolist():
                    filename = item.filename
                    norm_filename = os.path.normpath(filename).replace('\\', '/').lower()
                    _, ext = os.path.splitext(norm_filename)

                    if ext in IMAGE_EXTENSIONS:
                        if norm_cover and norm_filename == norm_cover:
                            _stream_copy_entry(zin, zout, item, filename)
                    else:
                        if filename == 'mimetype':
                            _stream_copy_entry(zin, zout, item, filename, compress_type=zipfile.ZIP_STORED)
                        else:
                            _stream_copy_entry(zin, zout, item, filename)

        if os.path.exists(tmp_path):
            for _ in range(6):
                try:
                    os.replace(tmp_path, epub_path)
                    return True, None
                except OSError:
                    time.sleep(0.2)
            os.replace(tmp_path, epub_path)
            return True, None
        return False, "فایل خروجی ساخته نشد"
    except Exception as e:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass
        return False, str(e)


def add_folder_items(q, file_paths):
    added = 0
    existing_sources = {it.get('source_path') for it in q['items']}
    for src in file_paths:
        if src in existing_sources:
            continue
        item_id = uuid.uuid4().hex[:10]
        safe_name = os.path.basename(src)
        staged_path = os.path.join(FOLDER_STAGING_DIR, f"{item_id}_{safe_name}")
        try:
            shutil.copy2(src, staged_path)
        except Exception:
            continue
        stem, _ = os.path.splitext(safe_name)
        q['items'].append({
            'id': item_id,
            'filename': safe_name,
            'base_name': stem or 'book',
            'source_path': src,
            'output_dir': os.path.dirname(src),
            'staged_path': staged_path,
            'status': 'pending',
            'added_at': time.time(),
            'finished_at': None,
            'error': '',
            'output_path': '',
            'chapters_total': 0,
            'chapters_done': 0,
            'images_stripped': False
        })
        existing_sources.add(src)
        added += 1
    return added


def activate_next_folder_item(q):
    while True:
        item = next((it for it in q['items'] if it['status'] == 'pending'), None)
        if item is None:
            q['mode'] = 'idle'
            q['current_id'] = None
            save_folder_queue(q)
            return None

        if os.path.exists(ACTIVE_PROJECT_DIR):
            shutil.rmtree(ACTIVE_PROJECT_DIR)
        os.makedirs(EXTRACT_DIR, exist_ok=True)

        if not os.path.exists(item['staged_path']):
            if os.path.exists(item['source_path']):
                try:
                    shutil.copy2(item['source_path'], item['staged_path'])
                except Exception as e:
                    item['status'] = 'error'
                    item['error'] = f'خطا در کپی فایل منبع: {e}'
                    item['finished_at'] = time.time()
                    save_folder_queue(q)
                    continue
            else:
                item['status'] = 'error'
                item['error'] = 'فایل منبع دیگر در مسیر اصلی وجود ندارد'
                item['finished_at'] = time.time()
                save_folder_queue(q)
                continue

        meta, error = do_import_epub(item['staged_path'], item['base_name'])
        if error:
            item['status'] = 'error'
            item['error'] = error
            item['finished_at'] = time.time()
            save_folder_queue(q)
            continue

        item['status'] = 'processing'
        item['chapters_total'] = len(meta.get('spine', []))
        item['chapters_done'] = 0
        item['error'] = ''
        q['current_id'] = item['id']
        q['mode'] = 'running'
        save_folder_queue(q)
        return {'item': item, 'meta': meta}


@folder_bp.route('/api/batch-folder/add', methods=['POST'])
def folder_add():
    data = request.json or {}
    folder_path = (data.get('folder_path') or '').strip().strip('"')
    if not folder_path:
        return jsonify({'error': 'آدرس فولدر مشخص نشده است'}), 400
    folder_path = os.path.abspath(os.path.expanduser(folder_path))
    if not os.path.isdir(folder_path):
        return jsonify({'error': 'آدرس فولدر نامعتبر است یا وجود ندارد'}), 400
    init_folder_dirs()
    to_queue, skipped_pairs = scan_folder_for_epubs(folder_path)
    q = load_folder_queue()
    added = add_folder_items(q, to_queue)
    q['last_report'] = {
        'folder': folder_path,
        'scanned_at': time.time(),
        'added': added,
        'already_translated': len(skipped_pairs),
        'skipped_pairs': skipped_pairs[:200]
    }
    save_folder_queue(q)
    return jsonify({
        'success': True,
        'added': added,
        'already_translated': len(skipped_pairs),
        'skipped_pairs': skipped_pairs,
        'queue': q
    })


@folder_bp.route('/api/batch-folder/queue', methods=['GET'])
def folder_queue_status():
    q = load_folder_queue()
    cur = get_current_folder_item(q)
    if cur and cur['status'] == 'processing' and os.path.exists(META_PATH):
        try:
            m = load_project_meta()
            cur['chapters_done'] = sum(1 for v in m.get('translated_chapters', {}).values() if v)
            cur['chapters_total'] = len(m.get('spine', []))
        except Exception:
            pass
    return jsonify(q)


@folder_bp.route('/api/batch-folder/start', methods=['POST'])
def folder_start():
    q = load_folder_queue()
    cur = get_current_folder_item(q)
    if cur and cur['status'] == 'processing' and os.path.exists(META_PATH):
        q['mode'] = 'running'
        save_folder_queue(q)
        return jsonify({'success': True, 'resumed': True, 'meta': load_project_meta(), 'queue': q})
    if not any(it['status'] == 'pending' for it in q['items']):
        return jsonify({'error': 'هیچ فایلی در صف فولدر در انتظار نیست'}), 400
    result = activate_next_folder_item(q)
    if result is None:
        return jsonify({'error': 'هیچ فایل قابل import باقی نماند'}), 400
    return jsonify({'success': True, 'resumed': False, 'meta': result['meta'], 'queue': load_folder_queue()})


@folder_bp.route('/api/batch-folder/complete-current', methods=['POST'])
def folder_complete_current():
    q = load_folder_queue()
    cur = get_current_folder_item(q)
    if cur is None:
        return jsonify({'error': 'هیچ کتابی در حال پردازش نیست'}), 400
    meta = load_project_meta()
    process_remaining_replacements(meta)

    out_dir = cur.get('output_dir') or os.path.dirname(cur.get('source_path', ''))
    final_path, error = do_export_epub(meta, out_dir)
    if error:
        cur['status'] = 'error'
        cur['error'] = f'خطا در خروجی: {error}'
        exported_to = ''
    else:
        cur['status'] = 'done'
        cur['output_path'] = final_path
        exported_to = final_path

        source_path = cur.get('source_path')
        if source_path and os.path.exists(source_path):
            try:
                stripped_ok, _ = strip_non_cover_images_from_epub(source_path)
                if stripped_ok:
                    cur['images_stripped'] = True
            except Exception:
                pass

        # پاکسازی خودکار فایل کپی موقت در پوشه staging جهت جلوگیری از مصرف فضا
        staged = cur.get('staged_path')
        if staged and os.path.exists(staged):
            try:
                os.remove(staged)
            except Exception:
                pass

    cur['finished_at'] = time.time()
    next_result = activate_next_folder_item(q)

    # تخلیه و بازگردانی کامل رم سرور پایتون و هسته Go
    gc.collect()
    call_go("gc", {})

    return jsonify({
        'success': True,
        'exported_to': exported_to,
        'next': next_result['meta'] if next_result else None,
        'queue': load_folder_queue()
    })


@folder_bp.route('/api/batch-folder/skip-current', methods=['POST'])
def folder_skip_current():
    q = load_folder_queue()
    cur = get_current_folder_item(q)
    if cur is None:
        return jsonify({'error': 'هیچ فایلی در حال پردازش نیست'}), 400
    cur['status'] = 'skipped'
    cur['error'] = 'پرش توسط کاربر'
    cur['finished_at'] = time.time()
    next_result = activate_next_folder_item(q)
    gc.collect()
    return jsonify({
        'success': True,
        'next': next_result['meta'] if next_result else None,
        'queue': load_folder_queue()
    })


@folder_bp.route('/api/batch-folder/stop', methods=['POST'])
def folder_stop():
    q = load_folder_queue()
    q['mode'] = 'idle'
    save_folder_queue(q)
    return jsonify({'success': True, 'queue': q})


@folder_bp.route('/api/batch-folder/remove/<item_id>', methods=['POST'])
def folder_remove(item_id):
    q = load_folder_queue()
    item = next((it for it in q['items'] if it['id'] == item_id), None)
    if item is None:
        return jsonify({'error': 'آیتم یافت نشد'}), 404
    if item['status'] == 'processing':
        return jsonify({'error': 'فایل در حال ترجمه قابل حذف نیست'}), 400
    q['items'] = [it for it in q['items'] if it['id'] != item_id]
    if os.path.exists(item.get('staged_path', '')):
        try:
            os.remove(item['staged_path'])
        except Exception:
            pass
    save_folder_queue(q)
    return jsonify({'success': True, 'queue': q})


@folder_bp.route('/api/batch-folder/retry/<item_id>', methods=['POST'])
def folder_retry(item_id):
    q = load_folder_queue()
    item = next((it for it in q['items'] if it['id'] == item_id), None)
    if item is None:
        return jsonify({'error': 'آیتم یافت نشد'}), 404
    if item['status'] in ('error', 'skipped', 'done'):
        item['status'] = 'pending'
        item['error'] = ''
        item['finished_at'] = None
        item['output_path'] = ''
        item['chapters_done'] = 0
    save_folder_queue(q)
    return jsonify({'success': True, 'queue': q})


@folder_bp.route('/api/batch-folder/clear-finished', methods=['POST'])
def folder_clear_finished():
    q = load_folder_queue()
    kept = []
    for it in q['items']:
        if it['status'] in ('done', 'error', 'skipped'):
            if os.path.exists(it.get('staged_path', '')):
                try:
                    os.remove(it['staged_path'])
                except Exception:
                    pass
        else:
            kept.append(it)
    q['items'] = kept
    save_folder_queue(q)
    gc.collect()
    return jsonify({'success': True, 'queue': q})