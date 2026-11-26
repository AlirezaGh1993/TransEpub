# =====================================================================
#  app.py  |  سرور اصلی Flask (مجهز به پاکسازی خودکار رم و هسته Go)
# =====================================================================
import os
import gc
import shutil
import json
import zipfile
import re
import threading
import xml.etree.ElementTree as ET
from flask import Flask, request, jsonify, send_file, send_from_directory
from flask_cors import CORS

from epub_utils import (
    init_directories, load_project_meta, save_project_meta,
    load_global_settings, save_global_settings, safe_write_text,
    safe_extract_zip,
    PROJECTS_ROOT, ACTIVE_PROJECT_DIR, EXTRACT_DIR, META_PATH,
    GLOBAL_DIR, GLOBAL_FONTS_DIR, GLOBAL_LIBRARY_PATH, GLOBAL_SETTINGS_PATH
)
from epub_validator import repair_and_standardize_xhtml
from epub_io import update_toc_title_optimized, run_background_glossary_batch
from epub_pipeline import do_import_epub, do_export_epub, process_remaining_replacements
from batch_queue import batch_bp, init_batch_dirs
from batch_folder import folder_bp, init_folder_dirs
from browser_launcher import launch_personal_browser
from system_power import set_display_stay_awake
from go_bridge import start_go_engine_if_needed, go_validate_chapter, call_go

app = Flask(__name__, static_folder='static', static_url_path='')
CORS(app)

ET.register_namespace('', 'http://www.daisy.org/z3986/2005/ncx/')
ET.register_namespace('opf', 'http://www.idpf.org/2007/opf')
ET.register_namespace('epub', 'http://www.idpf.org/2007/ops')
ET.register_namespace('dc', 'http://purl.org/dc/elements/1.1/')

init_directories()
init_batch_dirs()
app.register_blueprint(batch_bp)
init_folder_dirs()
app.register_blueprint(folder_bp)

# پوشه موقت import — کتاب جدید ابتدا اینجا استخراج و اعتبارسنجی می‌شود
IMPORT_STAGING_DIR = os.path.join(PROJECTS_ROOT, '_import_staging')


@app.route('/api/system/stay-awake', methods=['POST'])
def handle_stay_awake():
    data = request.json or {}
    enabled = bool(data.get('enabled', False))
    set_display_stay_awake(enabled)
    return jsonify({'success': True, 'awake': enabled})


@app.route('/api/project/cursor', methods=['POST'])
def update_project_cursor():
    if not os.path.exists(META_PATH):
        return jsonify({'error': 'پروژه‌ای یافت نشد'}), 404
    data = request.json or {}
    idx = int(data.get('index', 0))
    meta = load_project_meta()
    meta['current_index'] = idx
    save_project_meta(meta)
    gc.collect()
    call_go("gc", {})
    return jsonify({'success': True, 'current_index': idx})


@app.route('/api/import', methods=['POST'])
def import_epub():
    if 'file' not in request.files:
        return jsonify({'error': 'فایلی ارسال نشده است'}), 400
    file = request.files['file']
    if not file.filename.lower().endswith('.epub'):
        return jsonify({'error': 'فرمت فایل باید epub باشد'}), 400

    # import تراکنشی — تا پایان موفقیت‌آمیز تحلیل، پروژه قبلی دست‌نخورده می‌ماند
    if os.path.exists(IMPORT_STAGING_DIR):
        shutil.rmtree(IMPORT_STAGING_DIR, ignore_errors=True)
    staging_extract = os.path.join(IMPORT_STAGING_DIR, 'extracted')
    os.makedirs(staging_extract, exist_ok=True)

    original_filename = file.filename
    base_name, _ = os.path.splitext(original_filename)
    original_name = base_name if base_name else 'translated_book'
    epub_path = os.path.join(IMPORT_STAGING_DIR, 'original.epub')
    file.save(epub_path)

    meta, error = do_import_epub(epub_path, original_name, extract_dir=staging_extract)
    if error:
        shutil.rmtree(IMPORT_STAGING_DIR, ignore_errors=True)
        gc.collect()
        return jsonify({'error': error}), 400

    # معاوضه اتمی فقط پس از موفقیت کامل
    if os.path.exists(ACTIVE_PROJECT_DIR):
        shutil.rmtree(ACTIVE_PROJECT_DIR)
    os.makedirs(ACTIVE_PROJECT_DIR, exist_ok=True)
    os.replace(staging_extract, EXTRACT_DIR)
    os.replace(epub_path, os.path.join(ACTIVE_PROJECT_DIR, 'original.epub'))
    shutil.rmtree(IMPORT_STAGING_DIR, ignore_errors=True)

    save_project_meta(meta)
    gc.collect()
    return jsonify(meta)


@app.route('/api/project', methods=['GET'])
def get_project_status():
    if not os.path.exists(META_PATH):
        return jsonify({'active': False})
    meta = load_project_meta()
    meta['active'] = True
    return jsonify(meta)


@app.route('/api/project/clear', methods=['POST'])
def clear_project():
    try:
        if os.path.exists(ACTIVE_PROJECT_DIR):
            shutil.rmtree(ACTIVE_PROJECT_DIR)
        os.makedirs(EXTRACT_DIR, exist_ok=True)
        gc.collect()
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/project/file/<path:filepath>', methods=['GET'])
def get_project_file(filepath):
    # اعتبارسنجی دقیق مسیر با commonpath (جلوگیری از دور زدن پیشوند)
    extract_root = os.path.abspath(EXTRACT_DIR)
    safe_path = os.path.abspath(os.path.join(extract_root, filepath))
    try:
        if os.path.commonpath([extract_root, safe_path]) != extract_root:
            return '', 403
    except ValueError:
        return '', 403
    if not os.path.exists(safe_path):
        return '', 404

    if safe_path.lower().endswith(('.xhtml', '.html', '.htm')):
        try:
            # [کلیدی]: LOOSE_LINE_SPAN_PATTERN فصل‌هایی را که خطوطشان به هم
            # چسبیده (اسپن‌های خطی رها شده) شناسایی و همان‌جا ترمیم می‌کند
            from epub_normalizer import normalize_html_structure, LOOSE_LINE_SPAN_PATTERN
            with open(safe_path, 'r', encoding='utf-8', errors='ignore') as rf:
                raw_c = rf.read()
            needs_fix = ('<br' in raw_c.lower()) or bool(LOOSE_LINE_SPAN_PATTERN.search(raw_c))
            if needs_fix:
                norm_c = normalize_html_structure(raw_c)
                if norm_c and norm_c != raw_c:
                    safe_write_text(safe_path, norm_c)
        except Exception:
            pass

    response = send_file(safe_path)
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return response


@app.route('/api/project/global-fonts/<path:filename>', methods=['GET'])
def get_global_font(filename):
    return send_from_directory(GLOBAL_FONTS_DIR, filename)


@app.route('/api/project/chapter', methods=['POST'])
def save_chapter():
    req_data = request.json or {}
    filepath = req_data.get('filepath')
    content = req_data.get('content')
    translated_title = req_data.get('title')
    index = req_data.get('index', 0)

    if not filepath or content is None:
        return jsonify({'error': 'داده‌های ارسال‌شده ناقص هستند'}), 400

    full_path = os.path.join(EXTRACT_DIR, filepath)
    if not os.path.exists(full_path):
        return jsonify({'error': 'مسیر فایل پیدا نشد'}), 404

    go_val = go_validate_chapter(content)
    if go_val is not None:
        if not go_val.get('valid', True):
            return jsonify({'error': go_val.get('reason', 'محتوا فاقد متن فارسی است')}), 400
    else:
        text_only = re.sub(r'<[^>]+>', ' ', content)
        persian_chars = len(re.findall(r'[\u0600-\u06FF\uFB50-\uFDFF\uFE70-\uFEFF]', text_only))
        latin_chars = len(re.findall(r'[a-zA-Z]', text_only))
        cjk_chars = len(re.findall(r'[\u4E00-\u9FFF\u3040-\u30FF\uAC00-\uD7AF\u1100-\u11FF\u3130-\u318F]', text_only))
        foreign_chars = latin_chars + cjk_chars
        has_imgs = bool(re.search(r'<(img|image|svg)\b', content, re.IGNORECASE))

        if foreign_chars > 80 and persian_chars < 15:
            if not (has_imgs and foreign_chars < 220):
                return jsonify({'error': 'محتوای ارسالی فاقد متن ترجمه‌شده فارسی است و قابل ذخیره نمی‌باشد.'}), 400

    meta = load_project_meta()
    opf_path = os.path.join(EXTRACT_DIR, meta.get('opf_path', ''))
    opf_dir = os.path.dirname(opf_path)
    try:
        xhtml_dir = os.path.dirname(os.path.join(EXTRACT_DIR, filepath))
        css_abs_path = os.path.join(opf_dir, 'rtl-style.css')
        rel_css_path = os.path.relpath(css_abs_path, xhtml_dir).replace('\\', '/')

        original_head_html = ""
        try:
            from epub_validator import extract_head_assets
            with open(full_path, 'r', encoding='utf-8') as hf:
                original_head_html = extract_head_assets(hf.read())
        except Exception:
            original_head_html = ""

        sanitized_content = repair_and_standardize_xhtml(content, rel_css_path, translated_title, original_head_html)
        safe_write_text(full_path, sanitized_content)

        if translated_title:
            for item in meta.get('spine', []):
                if item.get('extract_path') == filepath:
                    item['title'] = translated_title
                    break
            update_toc_title_optimized(filepath, translated_title, meta)

        if 'translated_chapters' not in meta:
            meta['translated_chapters'] = {}
        meta['translated_chapters'][filepath] = True
        meta['current_index'] = index

        if 'unprocessed_replacements' not in meta:
            meta['unprocessed_replacements'] = []
        if filepath not in meta['unprocessed_replacements']:
            meta['unprocessed_replacements'].append(filepath)

        save_project_meta(meta)

        if len(meta['unprocessed_replacements']) >= 15:
            replacements = []
            if os.path.exists(GLOBAL_LIBRARY_PATH):
                try:
                    with open(GLOBAL_LIBRARY_PATH, 'r', encoding='utf-8') as lf:
                        replacements = json.load(lf)
                except Exception:
                    pass
            if replacements:
                batch_to_process = list(meta['unprocessed_replacements'])
                run_background_glossary_batch(batch_to_process, replacements)
            meta['unprocessed_replacements'] = []
            save_project_meta(meta)

        if index % 10 == 0:
            gc.collect()

        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'error': f'خطا در ترمیم و ذخیره‌سازی فایل: {str(e)}'}), 500


@app.route('/api/project/library', methods=['GET'])
def get_library():
    if os.path.exists(GLOBAL_LIBRARY_PATH):
        try:
            with open(GLOBAL_LIBRARY_PATH, 'r', encoding='utf-8') as f:
                return jsonify(json.load(f))
        except Exception:
            pass
    return jsonify([])


@app.route('/api/project/library', methods=['POST'])
def save_library():
    try:
        data = request.json
        with open(GLOBAL_LIBRARY_PATH, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/project/global-settings', methods=['GET'])
def get_g_settings():
    return jsonify(load_global_settings())


@app.route('/api/project/global-settings', methods=['POST'])
def save_g_settings():
    try:
        data = request.json
        current = load_global_settings()
        current.update(data)
        save_global_settings(current)
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/project/font', methods=['POST'])
def upload_font():
    if 'file' not in request.files:
        return jsonify({'error': 'فایل فونت ارسال نشده است'}), 400
    file = request.files['file']
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in ['.ttf', '.otf', '.woff', '.woff2']:
        return jsonify({'error': 'فرمت فونت نامعتبر است'}), 400
    font_filename = f"custom_font{ext}"
    font_dest_path = os.path.join(GLOBAL_FONTS_DIR, font_filename)
    file.save(font_dest_path)
    settings = load_global_settings()
    settings['font_filename'] = font_filename
    save_global_settings(settings)
    return jsonify({'success': True, 'font_filename': font_filename})


@app.route('/api/project/draft/export', methods=['GET'])
def export_draft():
    if not os.path.exists(META_PATH):
        return jsonify({'error': 'پروژه‌ای برای پشتیبان‌گیری یافت نشد'}), 404
    meta = load_project_meta()
    process_remaining_replacements(meta)
    draft_zip_path = os.path.join(ACTIVE_PROJECT_DIR, 'draft_backup.zip')
    try:
        with zipfile.ZipFile(draft_zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            if os.path.exists(META_PATH):
                zf.write(META_PATH, 'meta.json')
            if os.path.exists(GLOBAL_LIBRARY_PATH):
                zf.write(GLOBAL_LIBRARY_PATH, 'library.json')
            if os.path.exists(GLOBAL_SETTINGS_PATH):
                zf.write(GLOBAL_SETTINGS_PATH, 'settings.json')
            translated_dict = meta.get('translated_chapters', {})
            for rel_filepath, is_trans in translated_dict.items():
                if is_trans:
                    full_p = os.path.join(EXTRACT_DIR, rel_filepath)
                    if os.path.exists(full_p):
                        zf.write(full_p, os.path.join('extracted', rel_filepath))
        return send_file(draft_zip_path, as_attachment=True, download_name='translation_draft_backup.zip')
    except Exception as e:
        return jsonify({'error': f'خطا در ایجاد فایل پیش‌نویس: {str(e)}'}), 500


@app.route('/api/project/draft/import', methods=['POST'])
def import_draft():
    if 'file' not in request.files:
        return jsonify({'error': 'فایلی ارسال نشده است'}), 400
    file = request.files['file']
    if not os.path.exists(META_PATH):
        return jsonify({'error': 'لطفاً ابتدا فایل کتاب اصلی (EPUB) را بارگذاری نمایید.'}), 400
    temp_draft_path = os.path.join(ACTIVE_PROJECT_DIR, 'temp_draft.zip')
    file.save(temp_draft_path)
    staging_dir = os.path.join(ACTIVE_PROJECT_DIR, '_draft_staging')
    try:
        # استخراج امن و ایزوله در پوشه موقت سپس انتقال انتخابی
        if os.path.exists(staging_dir):
            shutil.rmtree(staging_dir, ignore_errors=True)
        os.makedirs(staging_dir, exist_ok=True)

        with zipfile.ZipFile(temp_draft_path, 'r') as zip_ref:
            safe_extract_zip(zip_ref, staging_dir)

        staged_meta = os.path.join(staging_dir, 'meta.json')
        if not os.path.exists(staged_meta):
            return jsonify({'error': 'فایل پیش‌نویس معتبر نیست (meta.json یافت نشد).'}), 400

        shutil.copy2(staged_meta, META_PATH)
        staged_library = os.path.join(staging_dir, 'library.json')
        if os.path.exists(staged_library):
            shutil.copy2(staged_library, GLOBAL_LIBRARY_PATH)
        staged_settings = os.path.join(staging_dir, 'settings.json')
        if os.path.exists(staged_settings):
            shutil.copy2(staged_settings, GLOBAL_SETTINGS_PATH)

        staged_extracted = os.path.join(staging_dir, 'extracted')
        if os.path.isdir(staged_extracted):
            for root, _, files in os.walk(staged_extracted):
                for fname in files:
                    src = os.path.join(root, fname)
                    rel = os.path.relpath(src, staged_extracted)
                    dest = os.path.join(EXTRACT_DIR, rel)
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    shutil.copy2(src, dest)

        shutil.rmtree(staging_dir, ignore_errors=True)
        if os.path.exists(temp_draft_path):
            os.remove(temp_draft_path)

        meta = load_project_meta()
        return jsonify({'success': True, 'meta': meta})
    except ValueError as ve:
        shutil.rmtree(staging_dir, ignore_errors=True)
        return jsonify({'error': f'فایل پیش‌نویس نامعتبر است: {str(ve)}'}), 400
    except Exception as e:
        shutil.rmtree(staging_dir, ignore_errors=True)
        return jsonify({'error': f'خطا در بازیابی نسخه پشتیبان: {str(e)}'}), 500


@app.route('/api/export', methods=['GET'])
def export_epub():
    if not os.path.exists(META_PATH):
        return jsonify({'error': 'پروژه‌ای یافت نشد'}), 404
    meta = load_project_meta()
    process_remaining_replacements(meta)
    g_settings = load_global_settings()
    custom_export_dir = (g_settings.get('export_path') or '').strip()
    original_name = meta.get('original_name', 'translated_book')
    export_filename = f"{original_name}_fa.epub"

    if custom_export_dir:
        final_path, error = do_export_epub(meta, custom_export_dir)
        gc.collect()
        if error:
            fallback_path, fb_error = do_export_epub(meta, os.getcwd())
            if fb_error:
                return jsonify({'error': f'خطا در خروجی: {error}'}), 500
            return jsonify({
                'success': True,
                'saved_to': fallback_path,
                'warning': f'خطا در دسترسی به پوشه انتخابی ({error}). فایل در ریشه پوشه ذخیره شد.'
            })
        return jsonify({'success': True, 'saved_to': final_path})

    final_path, error = do_export_epub(meta, ACTIVE_PROJECT_DIR)
    gc.collect()
    if error:
        return jsonify({'error': f'خطا در اسمبل کردن فایل EPUB: {error}'}), 500
    return send_file(final_path, as_attachment=True, download_name=export_filename)


@app.route('/')
def index():
    return send_from_directory('static', 'index.html')


@app.route('/<path:asset_path>', methods=['GET'])
def serve_static_or_extracted(asset_path):
    static_file = os.path.join(app.static_folder, asset_path)
    if os.path.exists(static_file) and not os.path.isdir(static_file):
        return send_from_directory(app.static_folder, asset_path)

    extracted_file = os.path.normpath(os.path.join(EXTRACT_DIR, asset_path))
    if extracted_file.startswith(os.path.normpath(EXTRACT_DIR)) and os.path.exists(extracted_file) and not os.path.isdir(extracted_file):
        return send_file(extracted_file)

    base_f = os.path.basename(asset_path)
    for root, _, files in os.walk(EXTRACT_DIR):
        if base_f in files:
            return send_file(os.path.join(root, base_f))

    return '', 404


if __name__ == '__main__':
    start_go_engine_if_needed()
    threading.Thread(target=launch_personal_browser, daemon=True).start()
    # حالت debug فقط با متغیر محیطی EPUB_DEBUG=1 فعال می‌شود
    app.run(host='0.0.0.0', port=5454,
            debug=os.environ.get('EPUB_DEBUG', '0') == '1',
            use_reloader=False)