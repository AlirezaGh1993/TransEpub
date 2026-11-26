# =====================================================================
#  epub_validator.py  |  پالایش و استانداردسازی خروجی XHTML
# =====================================================================
import os
import re
from bs4 import BeautifulSoup
from epub_normalizer import normalize_html_structure


def replace_html_entities(text):
    """
    جایگزینی موجودیت‌های اسمی HTML با مقادیر معادل یونیکد یا ساختار عددی معتبر XML.
    """
    entity_map = {
        '&zwnj;': '\u200c',
        '&nbsp;': '\u00a0',
        '&rlm;': '\u200f',
        '&lrm;': '\u200e',
        '&copy;': '©',
        '&reg;': '®',
        '&trade;': '™',
        '&ldquo;': '“',
        '&rdquo;': '”',
        '&lsquo;': '‘',
        '&raquo;': '»',
        '&laquo;': '«',
        '&rsquo;': '’',
        '&mdash;': '—',
        '&ndash;': '–',
        '&middot;': '·',
        '&bull;': '•',
        '&hellip;': '…',
    }
    for ent, replacement in entity_map.items():
        text = text.replace(ent, replacement)
    text = re.sub(r'&(?!(amp|lt|gt|quot|apos|#[0-9]+|#x[0-9a-fA-F]+);)[a-zA-Z0-9]+;', ' ', text)
    return text


def clean_translation_artifacts(soup):
    """پاکسازی تگ‌های زباله، شناسه‌های تزریقی مترجم‌ها و کلاس‌های مسدودکننده"""
    det_node = soup.find(id="translation-detector")
    if det_node:
        det_node.decompose()

    for font_tag in soup.find_all('font'):
        font_tag.unwrap()

    junk_attributes = ['translate', 'data-translate', 'data-i18n', 'data-lib-translated', 'data-google-container']
    for tag in soup.find_all(True):
        for attr in junk_attributes:
            if tag.has_attr(attr):
                del tag[attr]

    blocked_classes = {"skiptranslate", "notranslate", "goog-te-menu", "goog-te-banner-frame", "translated-ltr"}
    for tag in soup.find_all(True):
        classes = tag.get('class')
        if not classes:
            continue
        cleaned_classes = [c for c in classes if c not in blocked_classes]
        if len(cleaned_classes) != len(classes):
            if cleaned_classes:
                tag['class'] = cleaned_classes
            else:
                del tag['class']

    junk_pattern = re.compile(r'^[\s\u200e\u200f\u202a\u202b\u202c\u202d\u202e\xa0\u200c.]+$')
    for p_tag in soup.find_all(['p', 'div', 'span']):
        text = p_tag.get_text()
        if text and '...' in text:
            if junk_pattern.match(text):
                p_tag.clear()
                p_tag.string = '\u00a0'


def highlight_brackets(soup, color_quotes):
    """تفکیک ساختاری کاراکترهای کوتیشن و براکت با حفظ جهت‌بندی راست‌چین"""
    exclude_parents = ["script", "style", "title", "head", "span"]
    bracket_chars = ['"', "'", '(', ')', '[', ']', '<', '>', '«', '»', '“', '”', '‘', '’']
    rlm = '\u200f'
    for text_node in list(soup.find_all(string=True)):
        if text_node.parent and text_node.parent.name in exclude_parents:
            continue
        if text_node.parent and text_node.parent.name == 'span' and text_node.parent.get('class') == ['quote-highlight']:
            continue
        text_str = str(text_node)
        if any(c in text_str for c in bracket_chars):
            parts = re.split(r'([\"\'\(\)\[\]\<\>«»“”‘’])', text_str)
            new_content = []
            for part in parts:
                if part in bracket_chars:
                    span = soup.new_tag(
                        'span',
                        style=f"color: {color_quotes} !important; direction: rtl !important; unicode-bidi: embed !important; display: inline !important;",
                        dir="rtl",
                        **{'class': 'quote-highlight'}
                    )
                    span.string = f"{rlm}{part}{rlm}"
                    new_content.append(span)
                else:
                    if part:
                        new_content.append(part)
            if len(new_content) > 1:
                parent = text_node.parent
                if parent:
                    try:
                        idx = parent.contents.index(text_node)
                        parent.contents.pop(idx)
                        for item in reversed(new_content):
                            parent.insert(idx, item)
                    except ValueError:
                        pass


def apply_dynamic_colors(soup):
    """اعمال داینامیک رنگ‌های سفارشی به بخش‌های مشخص سند"""
    from epub_utils import load_global_settings
    settings = load_global_settings()
    if not settings.get('enable_coloring', True):
        return
    color_quotes = settings.get('color_quotes', '#ff4d4d')
    color_italics = settings.get('color_italics', '#2ecc71')
    color_bold = settings.get('color_bold', '#3498db')

    for tag in soup.find_all(['b', 'strong']):
        existing_style = tag.get('style', '')
        tag['style'] = (existing_style + f"; color: {color_bold} !important;").strip(';')

    for tag in soup.find_all(['i', 'em']):
        existing_style = tag.get('style', '')
        tag['style'] = (existing_style + f"; color: {color_italics} !important;").strip(';')

    highlight_brackets(soup, color_quotes)


def extract_head_assets(html_content, exclude_href_contains='rtl-style.css'):
    """
    استخراج تگ‌های استایل اصلی کتاب از هد سند جهت حفظ استایل و فاصله‌بندی‌ها.
    """
    try:
        soup = BeautifulSoup(html_content, 'html.parser')
        head = soup.find('head')
        if not head:
            return ""
        assets = []
        for tag in head.find_all(['link', 'style']):
            if tag.name == 'link':
                rel = tag.get('rel') or []
                if isinstance(rel, str):
                    rel = [rel]
                if 'stylesheet' not in [str(r).lower() for r in rel]:
                    continue
                href = tag.get('href', '') or ''
                if exclude_href_contains and exclude_href_contains in href:
                    continue
            assets.append(str(tag))
        return "\n".join(assets)
    except Exception:
        return ""


def repair_and_standardize_xhtml(body_content, rel_css_path, title="", preserved_head_html=""):
    """
    بازسازی عمیق و استانداردسازی ساختار به فرمت معتبر XHTML 1.1 / EPUB
    با گارانتی عدم ادغام خطوط و حفظ تمامی استایل‌ها و تصاویر.
    """
    # ۱. گارد محافظتی ساختاری: نرمال‌سازی هرگونه خط باقی‌مانده
    body_content = normalize_html_structure(body_content)
    body_content = replace_html_entities(body_content)

    soup = BeautifulSoup(body_content, 'html.parser')
    clean_translation_artifacts(soup)
    apply_dynamic_colors(soup)

    if soup.body:
        body_inner = soup.body.decode_contents()
    else:
        body_inner = soup.decode_contents()

    rtl_link = f'<link rel="stylesheet" type="text/css" href="{rel_css_path}" />'
    rebuilt_xhtml = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="fa" lang="fa" dir="rtl">
<head>
<meta charset="utf-8" />
<title>{title or 'Chapter'}</title>
{preserved_head_html}
{rtl_link}
</head>
<body dir="rtl">
{body_inner}
</body>
</html>"""
    # [اصلاح‌شده]: در صورت نبود lxml، fallback به html.parser تا ذخیره هرگز fail نشود
    try:
        strict_soup = BeautifulSoup(rebuilt_xhtml, 'xml')
        parser_ok = True
    except Exception:
        strict_soup = BeautifulSoup(rebuilt_xhtml, 'html.parser')
        parser_ok = False

    if parser_ok:
        head = strict_soup.find('head')
        if head and not head.find('meta', attrs={'charset': True}):
            meta_charset = strict_soup.new_tag('meta', charset='utf-8')
            head.insert(0, meta_charset)
        return strict_soup.encode(encoding='utf-8').decode('utf-8')

    # مسیر fallback: اطمینان از وجود meta charset با regex
    if '<meta charset' not in rebuilt_xhtml:
        rebuilt_xhtml = re.sub(
            r'(<head[^>]*>)',
            r'\1\n<meta charset="utf-8" />',
            rebuilt_xhtml,
            count=1,
            flags=re.IGNORECASE
        )
    return rebuilt_xhtml


def apply_glossary_to_file(file_abs_path, replacements, rel_css_path):
    """اعمال مستقیم واژه‌نامه بدون تخریب ساختار متنی و استایل‌ها"""
    if not os.path.exists(file_abs_path):
        return
    try:
        with open(file_abs_path, 'r', encoding='utf-8') as f:
            content = f.read()

        preserved_head_html = extract_head_assets(content)
        soup = BeautifulSoup(content, 'html.parser')
        for rep in replacements:
            old_word = rep.get('old', '').strip()
            new_word = rep.get('new', '').strip()
            if not old_word:
                continue
            for text_node in soup.find_all(string=True):
                if text_node.parent and text_node.parent.name not in ["script", "style", "title"]:
                    if old_word in text_node:
                        new_text = text_node.replace(old_word, new_word)
                        text_node.replace_with(new_text)

        apply_dynamic_colors(soup)
        title_tag = soup.find('title')
        title_str = title_tag.get_text() if title_tag else "Chapter"
        sanitized = repair_and_standardize_xhtml(str(soup), rel_css_path, title_str, preserved_head_html)
        with open(file_abs_path, 'w', encoding='utf-8') as f:
            f.write(sanitized)
    except Exception as e:
        print(f"Error applying glossary to file {file_abs_path}: {e}")