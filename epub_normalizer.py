# =====================================================================
#  epub_normalizer.py  |  استانداردسازی عمیق ساختار متنی و حفظ قطعی تصاویر
# =====================================================================
import os
import re
from bs4 import BeautifulSoup, NavigableString, Tag
from epub_utils import safe_write_text

INLINE_TAGS = {'span', 'b', 'strong', 'i', 'em', 'u', 'a', 'font', 'small', 'big'}
MEDIA_TAGS = {'img', 'svg', 'image', 'video', 'audio', 'table', 'canvas', 'iframe'}
BLOCK_TAGS = {'p', 'div', 'section', 'article', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'blockquote', 'ul', 'ol', 'pre'}

# [اصلاح‌شده]: الگوی تشخیص اسپن‌های خطی رها شده در بدنه —
# برای repair خودکار فصل‌هایی که خطوطشان به هم چسبیده‌اند (get_project_file)
LINE_SPAN_ID_PATTERN = re.compile(r'^line_\d+$', re.IGNORECASE)
LOOSE_LINE_SPAN_PATTERN = re.compile(
    r'</p>\s*<span[^>]*data-line|</span><span[^>]*data-line|<body[^>]*>\s*<span[^>]*data-line',
    re.IGNORECASE
)
SPACER_TEXT_PATTERN = re.compile(r'[\s\u200b\u200c\u200d\u200e\u200f\ufeff\xa0]')


def get_tag_name(node):
    if isinstance(node, Tag) and getattr(node, 'name', None):
        return str(node.name).lower()
    return ''


def is_ignorable_spacer(node):
    if isinstance(node, NavigableString):
        s = str(node)
        cleaned = re.sub(r'[\s\u200b\u200c\u200d\u200e\u200f\ufeff\xa0]', '', s)
        return len(cleaned) == 0
    return False


def is_line_span(node):
    """
    تشخیص «اسپن خطی» وب‌نوول: عنصر اینلاین دارای data-line یا id به شکل line_N.
    این اسپن‌ها حامل یک خط کامل متن هستند و هر کدام باید پاراگراف مستقل شوند.
    """
    if not isinstance(node, Tag) or get_tag_name(node) not in INLINE_TAGS:
        return False
    if node.get('data-line') is not None:
        return True
    return bool(LINE_SPAN_ID_PATTERN.match(node.get('id') or ''))


def is_spacer_block(node):
    """
    تشخیص بلوک خالیِ جداکننده (فقط فاصله/nbsp بدون هیچ فرزند المانی).
    در فصول وب‌نوول این بلوک‌ها مرز خطوط هستند و نباید با زباله اشتباه شوند —
    اینجا به‌عنوان «مرز پاراگراف» مصرف می‌شوند.
    """
    if not isinstance(node, Tag) or get_tag_name(node) not in BLOCK_TAGS:
        return False
    if node.find(True) or node.find(list(MEDIA_TAGS)):
        return False
    return not SPACER_TEXT_PATTERN.sub('', node.get_text())


def lift_br_from_inlines(soup):
    for br in list(soup.find_all(['br', 'BR'])):
        parent = br.parent
        if parent and get_tag_name(parent) in INLINE_TAGS:
            siblings = list(parent.contents)
            try:
                br_idx = siblings.index(br)
            except ValueError:
                continue

            before = siblings[:br_idx]
            after = siblings[br_idx + 1:]

            new_before = soup.new_tag(parent.name, **dict(parent.attrs)) if before else None
            for item in before:
                new_before.append(item)

            new_after = soup.new_tag(parent.name, **dict(parent.attrs)) if after else None
            for item in after:
                new_after.append(item)

            if new_before and len(new_before.contents) > 0:
                parent.insert_before(new_before)
            parent.insert_before(br)
            if new_after and len(new_after.contents) > 0:
                parent.insert_before(new_after)

            parent.decompose()


def lift_media_from_inlines(soup):
    """
    [کلیدی]: بیرون کشیدن تگ‌های مدیا (img, svg, image) از درون تگ‌های اینلاین مانند font و span
    تا در فرآیند پاراگراف‌بندی هرگز حذف یا ادغام نشوند.
    """
    for media_tag in list(soup.find_all(['img', 'svg', 'image'])):
        parent = media_tag.parent
        if parent and get_tag_name(parent) in (INLINE_TAGS - {'a'}):
            siblings = list(parent.contents)
            try:
                m_idx = siblings.index(media_tag)
            except ValueError:
                continue

            before = siblings[:m_idx]
            after = siblings[m_idx + 1:]

            new_before = soup.new_tag(parent.name, **dict(parent.attrs)) if before else None
            for item in before:
                new_before.append(item)

            new_after = soup.new_tag(parent.name, **dict(parent.attrs)) if after else None
            for item in after:
                new_after.append(item)

            if new_before and len(new_before.contents) > 0:
                parent.insert_before(new_before)
            parent.insert_before(media_tag)
            if new_after and len(new_after.contents) > 0:
                parent.insert_before(new_after)

            parent.decompose()


def wrap_line_spans_into_paragraphs(soup):
    """
    [کلیدی — رفع باگ چسبیدن خطوط]:
    تبدیل ساختار خطی فصول وب‌نوول به پاراگراف‌های واقعی.
    الگوی کتاب: هر خط = <span data-line="N"> و جداکننده = <p> خالی.
    این پاس هر اسپن خطی را در <p> مستقل می‌پیچد و بلوک‌های خالی جداکننده را
    به‌عنوان مرز پاراگراف مصرف می‌کند. فایل‌های ترجمه‌شدهٔ خراب (اسپن‌های چسبیده)
    نیز به همین ترتیب خط‌به‌خط ترمیم می‌شوند.
    """
    containers = []
    if soup.body:
        containers.append(soup.body)
    for tag_name in ('div', 'section', 'article'):
        containers.extend(soup.find_all(tag_name))
    for container in containers:
        _wrap_line_spans_in_container(container, soup)


def _wrap_line_spans_in_container(container, soup):
    new_children = []
    run = []

    def run_has_content():
        for n in run:
            if isinstance(n, NavigableString):
                if not is_ignorable_spacer(n):
                    return True
            elif isinstance(n, Tag):
                if get_tag_name(n) in MEDIA_TAGS or n.find(list(MEDIA_TAGS)):
                    return True
                if n.get_text().strip():
                    return True
        return False

    def flush():
        nonlocal run
        if not run:
            return
        if run_has_content():
            p = soup.new_tag('p')
            for item in run:
                p.append(item)
            new_children.append(p)
        else:
            # اجرای فاقد متن → حفظ یک پاراگراف فاصله برای حفظ فاصله‌گذاری اصلی کتاب
            spacer_p = soup.new_tag('p')
            spacer_p.append(NavigableString('\u00a0'))
            new_children.append(spacer_p)
        run = []

    for child in list(container.contents):
        if isinstance(child, NavigableString):
            if is_ignorable_spacer(child) and not run:
                continue
            run.append(child)
            continue

        child_name = get_tag_name(child)

        if child_name in MEDIA_TAGS:
            flush()
            media_p = soup.new_tag('p')
            media_p.append(child)
            new_children.append(media_p)
        elif is_line_span(child):
            # هر اسپن خطی → پاراگراف مستقل (حتی اگر خالی باشد، برای حفظ خط خالی)
            flush()
            line_p = soup.new_tag('p')
            line_p.append(child)
            new_children.append(line_p)
        elif child_name in BLOCK_TAGS:
            if is_spacer_block(child):
                # بلوک خالی جداکننده = مرز پاراگراف؛ مصرف و حذف می‌شود
                flush()
                child.decompose()
            else:
                flush()
                new_children.append(child)
        else:
            if is_ignorable_spacer(child) and len(run) == 0:
                continue
            run.append(child)

    flush()

    if not new_children:
        return
    container.clear()
    for nc in new_children:
        container.append(nc)


def normalize_container_flow(container, soup):
    if not container:
        return False

    c_name = get_tag_name(container)
    if c_name in ['pre', 'code', 'table', 'thead', 'tbody', 'tr', 'td', 'script', 'style']:
        return False

    has_br = bool(container.find(['br', 'BR'], recursive=False))
    has_direct_text = any(
        isinstance(c, NavigableString) and not is_ignorable_spacer(c)
        for c in container.contents
    )

    if not has_br and not (c_name == 'body' and has_direct_text):
        for child in list(container.children):
            if isinstance(child, Tag) and get_tag_name(child) in ['div', 'section', 'article', 'blockquote', 'p']:
                normalize_container_flow(child, soup)
        return False

    parent_attrs = dict(container.attrs) if (container.attrs and c_name != 'body') else {}
    new_children = []
    current_p_items = []

    def commit_p():
        nonlocal current_p_items
        has_content = False
        for n in current_p_items:
            tag_name = get_tag_name(n)
            # بررسی تگ‌های مدیا هم به صورت مستقیم و هم به صورت فرزند تگ
            if tag_name in MEDIA_TAGS:
                has_content = True
                break
            if isinstance(n, Tag) and n.find(list(MEDIA_TAGS)):
                has_content = True
                break
            if isinstance(n, NavigableString):
                if not is_ignorable_spacer(n):
                    has_content = True
                    break
            elif getattr(n, 'get_text', None) and n.get_text().strip():
                has_content = True
                break

        if has_content:
            p_tag = soup.new_tag('p', **parent_attrs)
            for item in current_p_items:
                if isinstance(item, NavigableString):
                    clean_str = str(item).replace('\u200b', '').replace('\ufeff', '')
                    p_tag.append(NavigableString(clean_str))
                else:
                    p_tag.append(item)
            new_children.append(p_tag)
        current_p_items = []

    for child in list(container.contents):
        child_name = get_tag_name(child)

        if child_name == 'br':
            commit_p()
        elif child_name in MEDIA_TAGS:
            commit_p()
            img_p = soup.new_tag('p', **parent_attrs)
            img_p.append(child)
            new_children.append(img_p)
        elif isinstance(child, Tag) and child.find(list(MEDIA_TAGS)) and child_name not in BLOCK_TAGS:
            # کانتینرهای غیربلاک که حامل تصویر هستند حفظ می‌شوند
            commit_p()
            img_p = soup.new_tag('p', **parent_attrs)
            img_p.append(child)
            new_children.append(img_p)
        elif child_name in BLOCK_TAGS and child_name != 'p':
            commit_p()
            normalize_container_flow(child, soup)
            new_children.append(child)
        elif child_name == 'p':
            commit_p()
            if child.find(['br', 'BR']):
                normalize_container_flow(child, soup)
            new_children.append(child)
        else:
            if is_ignorable_spacer(child) and len(current_p_items) == 0:
                continue
            current_p_items.append(child)

    commit_p()

    if new_children:
        container.clear()
        for nc in new_children:
            container.append(nc)
        return True

    return False


def normalize_html_structure(html_content):
    if not html_content:
        return html_content

    soup = BeautifulSoup(html_content, 'html.parser')
    lift_br_from_inlines(soup)
    lift_media_from_inlines(soup)
    # [کلیدی]: ابتدا اسپن‌های خطی به پاراگراف تبدیل می‌شوند تا
    # RemoveEmptyBlocks در Go مرز خطوط را حذف نکند
    wrap_line_spans_into_paragraphs(soup)

    root_target = soup.body if soup.body else soup
    normalize_container_flow(root_target, soup)

    return str(soup)


def normalize_all_chapters(extract_dir):
    if not os.path.exists(extract_dir):
        return

    for root, _, files in os.walk(extract_dir):
        for f in files:
            if f.lower().endswith(('.xhtml', '.html', '.htm')):
                full_path = os.path.join(root, f)
                try:
                    with open(full_path, 'r', encoding='utf-8', errors='ignore') as fp:
                        content = fp.read()

                    normalized = normalize_html_structure(content)
                    if normalized and normalized != content:
                        safe_write_text(full_path, normalized)
                except Exception as e:
                    print(f"Error normalizing {full_path}: {e}")