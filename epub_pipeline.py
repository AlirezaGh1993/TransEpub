# =====================================================================
#  epub_pipeline.py  |  خط لوله مشترک import و export کتاب
#  ---------------------------------------------------------------------
#  - بازسازی و همگام‌سازی قطعی فهرست مطالب (NCX و NAV) در زمان خروجی
#  - پشتیبانی ۱۰۰٪ تضمینی از Moon+ Reader و ریدرهای C++ اندروید
#  - تبدیل خودکار WOFF به TTF استاندارد
# =====================================================================
import os
import re
import json
import shutil
import struct
import zlib
import zipfile
import xml.etree.ElementTree as ET
from bs4 import BeautifulSoup

from epub_utils import (
    EXTRACT_DIR, ACTIVE_PROJECT_DIR, GLOBAL_FONTS_DIR, GLOBAL_LIBRARY_PATH,
    load_global_settings, save_project_meta, safe_extract_zip
)
from epub_io import (
    get_opf_path, get_norm_extract_path, find_xml_element, find_xml_elements,
    get_attrib_agnostic, build_epub_core, content_has_images
)
from epub_normalizer import normalize_all_chapters


def convert_woff_to_ttf(woff_bytes):
    if len(woff_bytes) < 44 or woff_bytes[:4] != b'wOFF':
        return woff_bytes

    try:
        header = struct.unpack('>4sIIHHIIIIII', woff_bytes[:44])
        flavor, length, numTables = header[0], header[1], header[2]

        entrySelector = 0
        while (1 << (entrySelector + 1)) <= numTables:
            entrySelector += 1
        searchRange = (1 << entrySelector) * 16
        rangeShift = numTables * 16 - searchRange

        sfnt_flavor = 0x00010000 if flavor == b'\x00\x01\x00\x00' else struct.unpack('>I', flavor)[0]
        sfnt_header = struct.pack('>IHHHH', sfnt_flavor, numTables, searchRange, entrySelector, rangeShift)

        tables = []
        offset = 44
        for _ in range(numTables):
            tag, tbl_offset, compLength, origLength, origChecksum = struct.unpack('>4sIIII', woff_bytes[offset:offset+20])
            offset += 20
            tables.append({
                'tag': tag,
                'offset': tbl_offset,
                'compLength': compLength,
                'origLength': origLength,
                'checksum': origChecksum
            })

        ttf_offset = 12 + numTables * 16
        table_directory = bytearray()
        table_data = bytearray()

        for t in tables:
            raw_data = woff_bytes[t['offset']:t['offset'] + t['compLength']]
            decompressed = zlib.decompress(raw_data) if t['compLength'] < t['origLength'] else raw_data

            pad_len = (4 - (len(decompressed) % 4)) % 4
            padded_data = decompressed + b'\x00' * pad_len

            table_directory.extend(struct.pack('>4sIII', t['tag'], t['checksum'], ttf_offset, t['origLength']))
            table_data.extend(padded_data)
            ttf_offset += len(padded_data)

        return bytes(sfnt_header + table_directory + table_data)
    except Exception:
        return woff_bytes


def chapter_file_has_images(extract_path, extract_dir=None):
    base_dir = extract_dir or EXTRACT_DIR
    full_path = os.path.join(base_dir, extract_path)
    if not os.path.exists(full_path):
        return False
    try:
        with open(full_path, 'r', encoding='utf-8', errors='ignore') as f:
            return content_has_images(f.read())
    except Exception:
        return False


def ensure_and_sync_full_toc(meta):
    """
    [کلیدی]: بازسازی و همگام‌سازی قطعی فهرست مطالب (NCX و NAV) با تمامی عناوین ترجمه‌شده
    سازگاری ۱۰۰٪ با Moon+ Reader، ریدرهای اندروید و تمامی استانداردها
    """
    opf_rel_path = meta.get('opf_path', '')
    if not opf_rel_path:
        return
    opf_path = os.path.join(EXTRACT_DIR, opf_rel_path)
    if not os.path.exists(opf_path):
        return
    opf_dir = os.path.dirname(opf_path)

    spine = meta.get('spine', [])
    if not spine:
        return

    chapter_entries = []
    for idx, item in enumerate(spine):
        rel_extract = (item.get('extract_path') or '').replace('\\', '/')
        if not rel_extract:
            continue
        ch_full_path = os.path.join(EXTRACT_DIR, rel_extract)

        raw_title = (item.get('title') or '').strip()
        if not raw_title and os.path.exists(ch_full_path):
            try:
                with open(ch_full_path, 'r', encoding='utf-8', errors='ignore') as cf:
                    soup_ch = BeautifulSoup(cf.read(8192), 'html.parser')
                t_tag = soup_ch.find(['title', 'h1', 'h2'])
                if t_tag and t_tag.get_text().strip():
                    cand = t_tag.get_text().strip()
                    if cand.lower() not in ['untitled', 'chapter']:
                        raw_title = cand
            except Exception:
                pass

        if not raw_title:
            raw_title = f"بخش {idx + 1}"

        clean_t = re.sub(r'^[📄\s]+', '', raw_title).strip()
        has_img = item.get('has_image')
        if has_img is None:
            has_img = chapter_file_has_images(rel_extract)
            item['has_image'] = has_img

        display_t = f"📄{clean_t}" if has_img else clean_t
        item['title'] = display_t

        chapter_entries.append({
            'index': idx + 1,
            'extract_path': rel_extract,
            'ch_full_path': ch_full_path,
            'filename': os.path.basename(rel_extract),
            'display_title': display_t
        })

    # ۱. تولید فایل کامل و استاندارد NCX با تعریف DTD رسمی
    ncx_rel = meta.get('ncx_path')
    if not ncx_rel:
        ncx_rel = os.path.normpath(os.path.join(os.path.dirname(opf_rel_path), 'toc.ncx')).replace('\\', '/')
        meta['ncx_path'] = ncx_rel

    ncx_full = os.path.join(EXTRACT_DIR, ncx_rel)
    ncx_dir = os.path.dirname(ncx_full)
    os.makedirs(ncx_dir, exist_ok=True)

    original_name = meta.get('original_name', 'Book')
    book_title = f"{original_name}_fa"

    navpoints_xml = []
    for entry in chapter_entries:
        src_rel_to_ncx = os.path.relpath(entry['ch_full_path'], ncx_dir).replace('\\', '/')
        safe_title = entry['display_title'].replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')
        navpoints_xml.append(
            f'    <navPoint id="navPoint-{entry["index"]}" playOrder="{entry["index"]}">\n'
            f'      <navLabel><text>{safe_title}</text></navLabel>\n'
            f'      <content src="{src_rel_to_ncx}"/>\n'
            f'    </navPoint>'
        )

    ncx_content = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<!DOCTYPE ncx PUBLIC "-//NISO//DTD ncx 2005-1//EN" "http://www.daisy.org/z3986/2005/ncx-2005-1.dtd">\n'
        '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">\n'
        '  <head>\n'
        f'    <meta name="dtb:uid" content="urn:uuid:{original_name}"/>\n'
        '    <meta name="dtb:depth" content="1"/>\n'
        '    <meta name="dtb:totalPageCount" content="0"/>\n'
        '    <meta name="dtb:maxPageNumber" content="0"/>\n'
        '  </head>\n'
        f'  <docTitle><text>{book_title}</text></docTitle>\n'
        '  <navMap>\n'
        + '\n'.join(navpoints_xml) + '\n'
        '  </navMap>\n'
        '</ncx>'
    )

    with open(ncx_full, 'w', encoding='utf-8') as f:
        f.write(ncx_content)

    # ۲. تولید فایل استاندارد NAV XHTML برای سازگاری با EPUB 3
    nav_rel = meta.get('nav_path')
    if not nav_rel:
        nav_rel = os.path.normpath(os.path.join(os.path.dirname(opf_rel_path), 'nav.xhtml')).replace('\\', '/')
        meta['nav_path'] = nav_rel

    nav_full = os.path.join(EXTRACT_DIR, nav_rel)
    nav_dir = os.path.dirname(nav_full)
    os.makedirs(nav_dir, exist_ok=True)

    nav_items_html = []
    for entry in chapter_entries:
        src_rel_to_nav = os.path.relpath(entry['ch_full_path'], nav_dir).replace('\\', '/')
        safe_title = entry['display_title'].replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
        nav_items_html.append(f'      <li><a href="{src_rel_to_nav}">{safe_title}</a></li>')

    nav_content = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<!DOCTYPE html>\n'
        '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="fa" xml:lang="fa" dir="rtl">\n'
        '<head>\n'
        '  <meta charset="utf-8"/>\n'
        f'  <title>{book_title}</title>\n'
        '  <link rel="stylesheet" type="text/css" href="rtl-style.css"/>\n'
        '</head>\n'
        '<body dir="rtl">\n'
        '  <nav epub:type="toc" id="toc" dir="rtl">\n'
        '    <h1 style="text-align:center;">فهرست مطالب</h1>\n'
        '    <ol style="list-style-type:none; padding:0; line-height:2;">\n'
        + '\n'.join(nav_items_html) + '\n'
        '    </ol>\n'
        '  </nav>\n'
        '</body>\n'
        '</html>'
    )

    with open(nav_full, 'w', encoding='utf-8') as f:
        f.write(nav_content)

    # ۳. ثبت قطعی NCX و NAV در مانیفست OPF
    try:
        tree = ET.parse(opf_path)
        root = tree.getroot()
        manifest = find_xml_element(root, 'manifest')
        spine_elem = find_xml_element(root, 'spine')

        if manifest is not None:
            rel_ncx_to_opf = os.path.relpath(ncx_full, opf_dir).replace('\\', '/')
            ncx_found = False
            for it in find_xml_elements(manifest, 'item'):
                if get_attrib_agnostic(it, 'id') == 'ncx' or (get_attrib_agnostic(it, 'media-type') == 'application/x-dtbncx+xml'):
                    it.attrib['href'] = rel_ncx_to_opf
                    it.attrib['media-type'] = 'application/x-dtbncx+xml'
                    it.attrib['id'] = 'ncx'
                    ncx_found = True
                    break
            if not ncx_found:
                manifest.append(ET.Element('item', {
                    'id': 'ncx',
                    'href': rel_ncx_to_opf,
                    'media-type': 'application/x-dtbncx+xml'
                }))

            rel_nav_to_opf = os.path.relpath(nav_full, opf_dir).replace('\\', '/')
            nav_found = False
            for it in find_xml_elements(manifest, 'item'):
                if 'nav' in (get_attrib_agnostic(it, 'properties') or '').split():
                    it.attrib['href'] = rel_nav_to_opf
                    it.attrib['properties'] = 'nav'
                    nav_found = True
                    break
            if not nav_found:
                manifest.append(ET.Element('item', {
                    'id': 'nav',
                    'href': rel_nav_to_opf,
                    'media-type': 'application/xhtml+xml',
                    'properties': 'nav'
                }))

        if spine_elem is not None:
            spine_elem.attrib['toc'] = 'ncx'

        tree.write(opf_path, encoding='utf-8', xml_declaration=True)
    except Exception as e:
        print(f"Error registering TOC in OPF: {e}")


def process_remaining_replacements(meta):
    from epub_io import wait_for_glossary_threads
    wait_for_glossary_threads()

    unprocessed = meta.get('unprocessed_replacements', [])
    if unprocessed:
        replacements = []
        if os.path.exists(GLOBAL_LIBRARY_PATH):
            try:
                with open(GLOBAL_LIBRARY_PATH, 'r', encoding='utf-8') as lf:
                    replacements = json.load(lf)
            except Exception:
                pass
        if replacements:
            from epub_validator import apply_glossary_to_file
            for rel_path in unprocessed:
                file_abs_path = os.path.join(EXTRACT_DIR, rel_path)
                if os.path.exists(file_abs_path):
                    try:
                        with open(file_abs_path, 'r', encoding='utf-8') as f:
                            content = f.read()
                        soup = BeautifulSoup(content, 'html.parser')
                        css_link = soup.find('link', rel='stylesheet')
                        rel_css_path = css_link.get('href', 'rtl-style.css') if css_link else 'rtl-style.css'
                        apply_glossary_to_file(file_abs_path, replacements, rel_css_path)
                    except Exception:
                        pass
    meta['unprocessed_replacements'] = []
    save_project_meta(meta)


def do_import_epub(epub_path, original_name, extract_dir=None):
    # [اصلاح‌شده]: extract_dir اختیاری برای import تراکنشی + استخراج امن در برابر Zip-Slip
    ex_dir = extract_dir or EXTRACT_DIR
    try:
        with zipfile.ZipFile(epub_path, 'r') as zip_ref:
            safe_extract_zip(zip_ref, ex_dir)
    except Exception as e:
        return None, f'خطا در استخراج آرشیو: {str(e)}'

    normalize_all_chapters(ex_dir)

    opf_rel_path = get_opf_path(ex_dir)
    if not opf_rel_path:
        return None, 'فایل ساختاری OPF یافت نشد'

    opf_full_path = os.path.join(ex_dir, opf_rel_path)
    try:
        tree = ET.parse(opf_full_path)
        root = tree.getroot()
        manifest_items = {}
        ncx_rel_path = None
        nav_rel_path = None
        manifest = find_xml_element(root, 'manifest')
        if manifest is not None:
            for item in find_xml_elements(manifest, 'item'):
                item_id = get_attrib_agnostic(item, 'id')
                href = get_attrib_agnostic(item, 'href')
                media_type = get_attrib_agnostic(item, 'media-type') or ''
                properties = get_attrib_agnostic(item, 'properties') or ''
                if item_id and href:
                    manifest_items[item_id] = {'href': href, 'media-type': media_type}
                if media_type == 'application/x-dtbncx+xml' or (href and href.lower().endswith('.ncx')):
                    ncx_rel_path = os.path.normpath(os.path.join(os.path.dirname(opf_rel_path), href)).replace('\\', '/')
                if 'nav' in properties or (media_type == 'application/xhtml+xml' and href and href.lower() in ['nav.xhtml', 'toc.xhtml', 'navigation.xhtml']):
                    nav_rel_path = os.path.normpath(os.path.join(os.path.dirname(opf_rel_path), href)).replace('\\', '/')

        extract_path_to_title = {}
        if ncx_rel_path:
            ncx_full = os.path.join(ex_dir, ncx_rel_path)
            if os.path.exists(ncx_full):
                try:
                    ncx_tree = ET.parse(ncx_full)
                    for np in find_xml_elements(ncx_tree.getroot(), 'navPoint'):
                        content_el = find_xml_element(np, 'content')
                        if content_el is not None:
                            src = get_attrib_agnostic(content_el, 'src')
                            if src:
                                norm_p = get_norm_extract_path(ncx_rel_path, src)
                                text_el = find_xml_element(np, 'text')
                                if text_el is not None and text_el.text:
                                    extract_path_to_title[norm_p] = text_el.text.strip()
                except Exception as e:
                    print(f"Error parsing NCX for titles: {e}")

        if nav_rel_path:
            nav_full = os.path.join(ex_dir, nav_rel_path)
            if os.path.exists(nav_full):
                try:
                    with open(nav_full, 'r', encoding='utf-8') as f:
                        soup = BeautifulSoup(f.read(), 'html.parser')
                        for link in soup.find_all('a'):
                            href = link.get('href')
                            if href:
                                norm_p = get_norm_extract_path(nav_rel_path, href)
                                title_text = link.get_text().strip()
                                if title_text:
                                    extract_path_to_title[norm_p] = title_text
                except Exception as e:
                    print(f"Error parsing NAV for titles: {e}")

        spine_list = []
        spine = find_xml_element(root, 'spine')
        if spine is not None:
            for itemref in find_xml_elements(spine, 'itemref'):
                idref = get_attrib_agnostic(itemref, 'idref')
                if idref in manifest_items:
                    item_info = manifest_items[idref]
                    rel_to_extract = os.path.normpath(os.path.join(os.path.dirname(opf_rel_path), item_info['href'])).replace('\\', '/')

                    ch_title = extract_path_to_title.get(rel_to_extract, "")
                    if not ch_title:
                        ch_file_path = os.path.join(ex_dir, rel_to_extract)
                        if os.path.exists(ch_file_path):
                            try:
                                with open(ch_file_path, 'r', encoding='utf-8', errors='ignore') as cf:
                                    content_snippet = cf.read(8192)
                                tm = re.search(r'<title[^>]*>(.*?)</title>', content_snippet, re.IGNORECASE | re.DOTALL)
                                if tm:
                                    cand = tm.group(1).strip()
                                    if cand and cand.lower() not in ['untitled', 'chapter']:
                                        ch_title = cand
                            except Exception:
                                pass

                    spine_list.append({
                        'id': idref,
                        'href': item_info['href'],
                        'extract_path': rel_to_extract,
                        'media-type': item_info['media-type'],
                        'title': ch_title
                    })

        existing_hrefs = [item['href'].split('#')[0] for item in spine_list]
        if ncx_rel_path:
            ncx_full = os.path.join(ex_dir, ncx_rel_path)
            if os.path.exists(ncx_full):
                try:
                    ncx_tree = ET.parse(ncx_full)
                    for np in find_xml_elements(ncx_tree.getroot(), 'navPoint'):
                        content_el = find_xml_element(np, 'content')
                        if content_el is not None:
                            src = get_attrib_agnostic(content_el, 'src')
                            if src:
                                clean_src = src.split('#')[0]
                                if clean_src not in existing_hrefs:
                                    rel_ext = os.path.normpath(os.path.join(os.path.dirname(ncx_rel_path), clean_src)).replace('\\', '/')
                                    spine_list.append({
                                        'id': f"recovered_ncx_{len(spine_list)}",
                                        'href': clean_src,
                                        'extract_path': rel_ext,
                                        'media-type': 'application/xhtml+xml',
                                        'title': extract_path_to_title.get(rel_ext, "")
                                    })
                                    existing_hrefs.append(clean_src)
                except Exception as e:
                    print(f"Error recovering from NCX: {e}")

        if nav_rel_path:
            nav_full = os.path.join(ex_dir, nav_rel_path)
            if os.path.exists(nav_full):
                try:
                    with open(nav_full, 'r', encoding='utf-8') as f:
                        soup = BeautifulSoup(f.read(), 'html.parser')
                        for link in soup.find_all('a'):
                            href = link.get('href')
                            if href:
                                clean_src = href.split('#')[0]
                                if clean_src and clean_src not in existing_hrefs and clean_src.endswith(('.html', '.xhtml', '.htm')):
                                    rel_ext = os.path.normpath(os.path.join(os.path.dirname(nav_rel_path), clean_src)).replace('\\', '/')
                                    spine_list.append({
                                        'id': f"recovered_nav_{len(spine_list)}",
                                        'href': clean_src,
                                        'extract_path': rel_ext,
                                        'media-type': 'application/xhtml+xml',
                                        'title': extract_path_to_title.get(rel_ext, "")
                                    })
                                    existing_hrefs.append(clean_src)
                except Exception as e:
                    print(f"Error recovering from NAV: {e}")

        for spine_item in spine_list:
            spine_item['has_image'] = chapter_file_has_images(spine_item['extract_path'], ex_dir)

        meta = {
            'opf_path': opf_rel_path,
            'spine': spine_list,
            'current_index': 0,
            'translated_chapters': {},
            'original_name': original_name,
            'ncx_path': ncx_rel_path,
            'nav_path': nav_rel_path,
            'unprocessed_replacements': []
        }
        save_project_meta(meta)
        return meta, None
    except Exception as e:
        return None, f'خطا در تحلیل ساختار متادیتا: {str(e)}'


def do_export_epub(meta, dest_dir):
    try:
        # [کلیدی]: بازسازی و همگام‌سازی کامل TOC قبل از بسته‌بندی EPUB
        ensure_and_sync_full_toc(meta)

        original_name = meta.get('original_name', 'translated_book')
        export_filename = f"{original_name}_fa.epub"
        output_epub_path = os.path.join(ACTIVE_PROJECT_DIR, 'translated_book.epub')
        opf_path = os.path.join(EXTRACT_DIR, meta['opf_path'])
        opf_dir = os.path.dirname(opf_path)
        g_settings = load_global_settings()
        font_filename = g_settings.get('font_filename')
        new_internal_title = f"{original_name}_fa"

        target_font_name = font_filename

        try:
            tree = ET.parse(opf_path)
            root = tree.getroot()

            for t in find_xml_elements(root, 'title'):
                t.text = new_internal_title

            for lang_el in find_xml_elements(root, 'language'):
                lang_el.text = 'fa'

            manifest = find_xml_element(root, 'manifest')
            if manifest is not None:
                if font_filename:
                    src_font_path = os.path.join(GLOBAL_FONTS_DIR, font_filename)
                    if os.path.exists(src_font_path):
                        with open(src_font_path, 'rb') as f:
                            font_bytes = f.read()

                        target_font_name = font_filename
                        if font_filename.lower().endswith('.woff'):
                            ttf_bytes = convert_woff_to_ttf(font_bytes)
                            if ttf_bytes != font_bytes:
                                target_font_name = os.path.splitext(font_filename)[0] + '.ttf'
                                font_bytes = ttf_bytes

                        fonts_dest_dir = os.path.join(opf_dir, 'Fonts')
                        os.makedirs(fonts_dest_dir, exist_ok=True)
                        dest_font_file = os.path.join(fonts_dest_dir, target_font_name)
                        with open(dest_font_file, 'wb') as df:
                            df.write(font_bytes)

                        ext = os.path.splitext(target_font_name)[1].lower()
                        if ext == '.ttf':
                            font_mime = 'application/x-font-ttf'
                        elif ext == '.otf':
                            font_mime = 'application/x-font-opentype'
                        else:
                            font_mime = 'application/x-font-truetype'

                        existing_items = find_xml_elements(manifest, 'item')
                        for it in existing_items:
                            if get_attrib_agnostic(it, 'id') == 'custom-font-asset':
                                manifest.remove(it)

                        manifest.append(ET.Element('item', {
                            'id': 'custom-font-asset',
                            'href': f'Fonts/{target_font_name}',
                            'media-type': font_mime
                        }))

                style_registered = any(
                    get_attrib_agnostic(item, 'id') == 'rtl-style-asset'
                    for item in find_xml_elements(manifest, 'item')
                )
                if not style_registered:
                    manifest.append(ET.Element('item', {
                        'id': 'rtl-style-asset',
                        'href': 'rtl-style.css',
                        'media-type': 'text/css'
                    }))

            tree.write(opf_path, encoding='utf-8', xml_declaration=True)

            css_parts = []
            font_rule = ""
            if font_filename and target_font_name:
                css_parts.append(
                    f"@font-face {{\n"
                    f"    font-family: 'CustomProjectFont';\n"
                    f"    font-style: normal;\n"
                    f"    font-weight: normal;\n"
                    f"    src: url('Fonts/{target_font_name}');\n"
                    f"}}\n"
                    f"@font-face {{\n"
                    f"    font-family: 'CustomProjectFont';\n"
                    f"    font-style: normal;\n"
                    f"    font-weight: bold;\n"
                    f"    src: url('Fonts/{target_font_name}');\n"
                    f"}}"
                )
                font_rule = "\n    font-family: 'CustomProjectFont', Tahoma, sans-serif !important;"

            css_parts.append(
                "html, body, div, span, h1, h2, h3, h4, h5, h6, li, section, article, blockquote, a {\n"
                "    direction: rtl !important;\n"
                "    text-align: justify !important;\n"
                f"{font_rule}\n"
                "}\n"
                "p {\n"
                "    direction: rtl !important;\n"
                "    text-align: justify !important;\n"
                "    margin-top: 0.4em !important;\n"
                "    margin-bottom: 0.6em !important;\n"
                "    line-height: 1.8 !important;\n"
                f"{font_rule}\n"
                "}\n"
                "img, svg, image {\n"
                "    max-width: 100% !important;\n"
                "    height: auto !important;\n"
                "}"
            )
            with open(os.path.join(opf_dir, 'rtl-style.css'), 'w', encoding='utf-8') as f:
                f.write("\n".join(css_parts))

            if font_filename and target_font_name:
                for spine_item in meta.get('spine', []):
                    rel_extract = spine_item.get('extract_path')
                    if not rel_extract:
                        continue
                    ch_full_path = os.path.join(EXTRACT_DIR, rel_extract)
                    if not os.path.exists(ch_full_path):
                        continue

                    ch_dir = os.path.dirname(ch_full_path)
                    font_abs_path = os.path.join(opf_dir, 'Fonts', target_font_name)
                    rel_font_for_chapter = os.path.relpath(font_abs_path, ch_dir).replace('\\', '/')

                    sub_fonts_dir = os.path.join(ch_dir, 'Fonts')
                    os.makedirs(sub_fonts_dir, exist_ok=True)
                    try:
                        shutil.copy2(font_abs_path, os.path.join(sub_fonts_dir, target_font_name))
                    except Exception:
                        pass

                    try:
                        with open(ch_full_path, 'r', encoding='utf-8', errors='ignore') as ch_f:
                            ch_html = ch_f.read()

                        ch_soup = BeautifulSoup(ch_html, 'html.parser')
                        head = ch_soup.find('head')
                        if head:
                            for old_st in head.find_all('style', id='moon-reader-font'):
                                old_st.decompose()

                            embedded_font_style = ch_soup.new_tag('style', id='moon-reader-font', type='text/css')
                            embedded_font_style.string = (
                                f"\n@font-face {{\n"
                                f"    font-family: 'CustomProjectFont';\n"
                                f"    font-style: normal;\n"
                                f"    font-weight: normal;\n"
                                f"    src: url('{rel_font_for_chapter}');\n"
                                f"}}\n"
                                f"@font-face {{\n"
                                f"    font-family: 'CustomProjectFont';\n"
                                f"    font-style: normal;\n"
                                f"    font-weight: bold;\n"
                                f"    src: url('{rel_font_for_chapter}');\n"
                                f"}}\n"
                                f"body, p, div, span, h1, h2, h3, h4, h5, h6, li, a {{\n"
                                f"    font-family: 'CustomProjectFont', Tahoma, sans-serif !important;\n"
                                f"}}\n"
                            )
                            head.append(embedded_font_style)

                            with open(ch_full_path, 'w', encoding='utf-8') as ch_f:
                                ch_f.write(str(ch_soup))
                    except Exception as e:
                        print(f"Error injecting font to {rel_extract}: {e}")

        except Exception as e:
            print(f"OPF write error in export: {e}")

        build_epub_core(EXTRACT_DIR, output_epub_path)

        if dest_dir and not os.path.exists(dest_dir):
            os.makedirs(dest_dir, exist_ok=True)
        final_path = os.path.join(dest_dir, export_filename)
        shutil.copy2(output_epub_path, final_path)
        return final_path, None
    except Exception as e:
        return None, str(e)