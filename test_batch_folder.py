# =====================================================================
#  test_batch_folder.py  |  تست خودکار ترجمه گروهی فولدر و حذف تصاویر فایل اصلی
#  اجرا:  python test_batch_folder.py
# =====================================================================
import os
import io
import sys
import shutil
import zipfile

SCRIPT_ROOT = os.path.dirname(os.path.abspath(__file__))
SANDBOX = os.path.join(SCRIPT_ROOT, 'test_folder_sandbox')
if os.path.exists(SANDBOX):
    shutil.rmtree(SANDBOX)
os.makedirs(SANDBOX)
os.chdir(SANDBOX)
sys.path.insert(0, SCRIPT_ROOT)

PASSED = 0
FAILED = 0


def check(name, condition, detail=''):
    global PASSED, FAILED
    if condition:
        PASSED += 1
        print(f"  [PASS] {name}")
    else:
        FAILED += 1
        print(f"  [FAIL] {name} {('-- ' + str(detail)) if detail else ''}")


def make_epub(path, title, chapters=1, with_images=True):
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('mimetype', 'application/epub+zip', compress_type=zipfile.ZIP_STORED)
        zf.writestr('META-INF/container.xml',
                    '<?xml version="1.0" encoding="UTF-8"?>\n'
                    '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
                    '  <rootfiles>\n'
                    '    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>\n'
                    '  </rootfiles>\n'
                    '</container>')
        
        manifest_extra = ""
        meta_cover = ""
        if with_images:
            meta_cover = '<meta name="cover" content="cover_img_id"/>'
            manifest_extra = (
                '<item id="cover_img_id" href="Images/cover.jpg" media-type="image/jpeg"/>\n'
                '    <item id="ill_img_id" href="Images/illustration.png" media-type="image/png"/>'
            )
            zf.writestr('OEBPS/Images/cover.jpg', b'FAKE_COVER_JPEG_DATA_BYTES_12345')
            zf.writestr('OEBPS/Images/illustration.png', b'FAKE_ILLUSTRATION_PNG_DATA_BYTES_67890')

        manifest_items = '\n    '.join(
            f'<item id="ch{i}" href="ch{i}.xhtml" media-type="application/xhtml+xml"/>'
            for i in range(chapters))
        if manifest_extra:
            manifest_items += '\n    ' + manifest_extra

        spine_refs = '\n    '.join(f'<itemref idref="ch{i}"/>' for i in range(chapters))
        
        zf.writestr('OEBPS/content.opf',
                    f'<?xml version="1.0" encoding="utf-8"?>\n'
                    f'<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="pub-id">\n'
                    f'  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
                    f'    <dc:identifier id="pub-id">urn:test:{title}</dc:identifier>\n'
                    f'    <dc:title>{title}</dc:title>\n'
                    f'    <dc:language>en</dc:language>\n'
                    f'    {meta_cover}\n'
                    f'  </metadata>\n'
                    f'  <manifest>\n    {manifest_items}\n  </manifest>\n'
                    f'  <spine>\n    {spine_refs}\n  </spine>\n'
                    f'</package>')
        
        for i in range(chapters):
            img_tag = '<p><img src="Images/illustration.png" alt="sample"/></p>' if with_images else ''
            zf.writestr(f'OEBPS/ch{i}.xhtml',
                        '<?xml version="1.0" encoding="utf-8"?>\n'
                        '<html xmlns="http://www.w3.org/1999/xhtml">\n'
                        f'<head><title>Chapter {i + 1}</title></head>\n'
                        f'<body><h1>Chapter {i + 1}</h1><p>Sample text {i + 1}.</p>{img_tag}</body>\n'
                        '</html>')


def main():
    print("=" * 66)
    print(" تست قابلیت حذف تصاویر غیر کاور از فایل اصلی در ترجمه فولدری")
    print(f" محیط ایزوله: {SANDBOX}")
    print("=" * 66)

    books_root = os.path.join(SANDBOX, 'books')
    os.makedirs(books_root)

    orig_book1 = os.path.join(books_root, 'book1.epub')
    make_epub(orig_book1, 'Book1', chapters=1, with_images=True)

    from app import app
    client = app.test_client()

    # ۱. اسکن و اضافه کردن به صف
    print("\n[1] اسکن و اضافه کردن کتاب به صف")
    r = client.post('/api/batch-folder/add', json={'folder_path': books_root})
    data = r.get_json()
    check('افزودن موفق', data.get('added') == 1)

    # ۲. شروع ترجمه
    print("\n[2] شروع ترجمه گروهی")
    r = client.post('/api/batch-folder/start')
    check('شروع موفق', r.get_json().get('success') is True)

    # ۳. اتمام ترجمه و ایجاد خروجی
    print("\n[3] اتمام ترجمه و ایجاد خروجی")
    r = client.post('/api/batch-folder/complete-current')
    data = r.get_json()
    check('اتمام کتاب موفق', data.get('success') is True)

    trans_book1 = os.path.join(books_root, 'book1_fa.epub')
    check('فایل ترجمه شده در کنار فایل اصلی ساخته شد', os.path.exists(trans_book1))

    # ۴. بررسی وجود تمام تصاویر در فایل ترجمه شده
    print("\n[4] بررسی کامل بودن تصاویر در فایل ترجمه شده (_fa)")
    with zipfile.ZipFile(trans_book1, 'r') as zf_trans:
        names_trans = zf_trans.namelist()
        check('کاور در فایل ترجمه شده موجود است', any('cover.jpg' in n for n in names_trans))
        check('تصویر داخلی در فایل ترجمه شده موجود است', any('illustration.png' in n for n in names_trans))

    # ۵. بررسی حذف تصاویر غیر کاور از فایل اصلی
    print("\n[5] بررسی وضعیت تصاویر در فایل اصلی")
    with zipfile.ZipFile(orig_book1, 'r') as zf_orig:
        names_orig = zf_orig.namelist()
        check('تصویر کاور در فایل اصلی حفظ شده است', any('cover.jpg' in n for n in names_orig))
        check('تصاویر داخلی با موفقیت از فایل اصلی حذف شدند', not any('illustration.png' in n for n in names_orig))

        # ۶. اطمینان از عدم تغییر در کدهای HTML فصل
        ch_html = zf_orig.read('OEBPS/ch0.xhtml').decode('utf-8')
        check('کدهای HTML فصل بدون تغییر باقی مانده‌اند', 'Images/illustration.png' in ch_html)

    # ۷. بررسی قابلیت بازیابی تصاویر با کپی مجدد
    print("\n[6] بررسی تست بازیابی تصاویر در فایل اصلی")
    with zipfile.ZipFile(trans_book1, 'r') as zf_trans:
        ill_data = zf_trans.read('OEBPS/Images/illustration.png')
    
    # کپی کردن تصویر به فایل اصلی
    with zipfile.ZipFile(orig_book1, 'a') as zf_orig:
        zf_orig.writestr('OEBPS/Images/illustration.png', ill_data)

    with zipfile.ZipFile(orig_book1, 'r') as zf_orig_restored:
        check('تصویر پس از کپی در فایل اصلی قابل شناسایی است', 'OEBPS/Images/illustration.png' in zf_orig_restored.namelist())

    print("\n" + "=" * 66)
    print(f" نتیجه: {PASSED} موفق  |  {FAILED} ناموفق")
    print("=" * 66)
    if FAILED:
        sys.exit(1)
    print("✅ تمامی تست‌ها با موفقیت انجام شدند.")


if __name__ == '__main__':
    main()