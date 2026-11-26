# =====================================================================
#  epub_io.py  |  ابزارهای خواندن/نوشتن ساختار داخلی EPUB
# =====================================================================
import os
import re
import time
import zipfile
import threading
import xml.etree.ElementTree as ET
from bs4 import BeautifulSoup

from epub_utils import EXTRACT_DIR

IMAGE_TAG_PATTERN = re.compile(r'<(img|image|svg)\b', re.IGNORECASE)
_glossary_threads = []


def content_has_images(content):
    if not content:
        return False
    return bool(IMAGE_TAG_PATTERN.search(content))


def get_attrib_agnostic(elem, attr_name):
    if elem is None:
        return None
    for key, val in elem.attrib.items():
        if key == attr_name or key.endswith('}' + attr_name):
            return val
    return None


def find_xml_element(root, tag_name):
    for elem in root.iter():
        if elem.tag.endswith(tag_name):
            return elem
    return None


def find_xml_elements(root, tag_name):
    elements = []
    for elem in root.iter():
        if elem.tag.endswith(tag_name):
            elements.append(elem)
    return elements


def get_opf_path(extract_dir=None):
    base_dir = extract_dir or EXTRACT_DIR
    container_path = os.path.join(base_dir, 'META-INF', 'container.xml')
    if not os.path.exists(container_path):
        return None
    try:
        tree = ET.parse(container_path)
        root = tree.getroot()
        rootfile = find_xml_element(root, 'rootfile')
        if rootfile is not None:
            return get_attrib_agnostic(rootfile, 'full-path')
    except Exception as e:
        print(f"Error parsing container.xml: {e}")
    return None


def get_norm_extract_path(base_rel_path, href):
    if not href:
        return ""
    clean_href = href.split('#')[0]
    return os.path.normpath(os.path.join(os.path.dirname(base_rel_path), clean_href)).replace('\\', '/')


def update_toc_title_optimized(chapter_rel_path, new_title, meta):
    if not new_title:
        return

    clean_title = new_title.strip()
    while clean_title.startswith('📄'):
        clean_title = clean_title[len('📄'):].strip()

    has_image = False
    chapter_full_path = os.path.join(EXTRACT_DIR, chapter_rel_path)
    if os.path.exists(chapter_full_path):
        try:
            with open(chapter_full_path, 'r', encoding='utf-8', errors='ignore') as f:
                has_image = content_has_images(f.read())
        except Exception:
            pass

    display_title = f"📄{clean_title}" if has_image else clean_title

    # به‌روزرسانی در شیء meta
    for item in meta.get('spine', []):
        if item.get('extract_path') == chapter_rel_path:
            item['has_image'] = has_image
            item['title'] = display_title
            break

    chapter_filename = os.path.basename(chapter_rel_path)

    # به‌روزرسانی زنده NCX در صورت وجود
    ncx_rel = meta.get('ncx_path')
    if ncx_rel:
        ncx_path = os.path.normpath(os.path.join(EXTRACT_DIR, ncx_rel))
        if os.path.exists(ncx_path):
            try:
                tree = ET.parse(ncx_path)
                root_ncx = tree.getroot()
                nav_points = find_xml_elements(root_ncx, 'navPoint')
                for np in nav_points:
                    content_el = find_xml_element(np, 'content')
                    if content_el is not None:
                        src = (get_attrib_agnostic(content_el, 'src') or '').split('#')[0]
                        if chapter_filename in src or src.endswith(chapter_filename):
                            text_el = find_xml_element(np, 'text')
                            if text_el is not None:
                                text_el.text = display_title
                tree.write(ncx_path, encoding='utf-8', xml_declaration=True)
            except Exception:
                pass

    # به‌روزرسانی زنده NAV (EPUB3) در صورت وجود
    nav_rel = meta.get('nav_path')
    if nav_rel:
        nav_path = os.path.normpath(os.path.join(EXTRACT_DIR, nav_rel))
        if os.path.exists(nav_path):
            try:
                with open(nav_path, 'r', encoding='utf-8') as f:
                    html_content = f.read()
                if chapter_filename in html_content:
                    soup = BeautifulSoup(html_content, 'html.parser')
                    links = soup.find_all('a')
                    updated = False
                    for link in links:
                        href = (link.get('href', '') or '').split('#')[0]
                        if chapter_filename in href or href.endswith(chapter_filename):
                            link.string = display_title
                            updated = True
                    if updated:
                        with open(nav_path, 'w', encoding='utf-8') as f:
                            f.write(str(soup))
            except Exception:
                pass


def build_epub_core(source_dir, output_path, replacements=None):
    with zipfile.ZipFile(output_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        mimetype_path = os.path.join(source_dir, 'mimetype')
        if os.path.exists(mimetype_path):
            zf.write(mimetype_path, 'mimetype', compress_type=zipfile.ZIP_STORED)
        else:
            zf.writestr('mimetype', 'application/epub+zip', compress_type=zipfile.ZIP_STORED)

        for root, dirs, files in os.walk(source_dir):
            for file in files:
                if file.lower() in ['.ds_store', 'thumbs.db']:
                    continue
                if file.lower().endswith('.tmp'):
                    continue
                full_p = os.path.join(root, file)
                rel_p = os.path.relpath(full_p, source_dir).replace('\\', '/')
                if rel_p == 'mimetype':
                    continue
                ext = os.path.splitext(file)[1].lower()
                if ext in ['.jpg', '.jpeg', '.png', '.gif', '.webp', '.mp3', '.mp4', '.woff', '.woff2', '.ttf', '.otf', '.zip']:
                    comp_type = zipfile.ZIP_STORED
                else:
                    comp_type = zipfile.ZIP_DEFLATED
                zf.write(full_p, rel_p, compress_type=comp_type)


def run_background_glossary_batch(file_paths, replacements):
    from epub_validator import apply_glossary_to_file

    def worker():
        for rel_path in file_paths:
            file_abs_path = os.path.join(EXTRACT_DIR, rel_path)
            if os.path.exists(file_abs_path):
                try:
                    with open(file_abs_path, 'r', encoding='utf-8') as f:
                        content = f.read()
                    soup = BeautifulSoup(content, 'html.parser')
                    css_link = soup.find('link', rel='stylesheet')
                    rel_css_path = css_link.get('href', 'rtl-style.css') if css_link else 'rtl-style.css'
                    apply_glossary_to_file(file_abs_path, replacements, rel_css_path)
                except Exception as e:
                    print(f"Background glossary batch error for {rel_path}: {e}")

    _glossary_threads[:] = [t for t in _glossary_threads if t.is_alive()]
    thread = threading.Thread(target=worker)
    thread.daemon = True
    _glossary_threads.append(thread)
    thread.start()


def wait_for_glossary_threads(timeout=180):
    # [اصلاح‌شده]: یک deadline مشترک به‌جای اختصاص زمان کامل به هر ترد
    deadline = time.time() + timeout
    for t in list(_glossary_threads):
        try:
            if t.is_alive():
                remaining = deadline - time.time()
                if remaining <= 0:
                    break
                t.join(remaining)
        except Exception:
            pass
    _glossary_threads[:] = [t for t in _glossary_threads if t.is_alive()]