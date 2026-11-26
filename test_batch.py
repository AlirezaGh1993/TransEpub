# =====================================================================
#  test_batch.py  |  تست و عیب‌یابی خودکار ابزار ترجمه گروهی
#  ---------------------------------------------------------------------
#  اجرا:  python test_batch.py
#  این اسکریپت در یک پوشه ایزوله (test_batch_sandbox) اجرا می‌شود و
#  به پروژه‌ها و تنظیمات واقعی شما هیچ آسیبی نمی‌زند.
# =====================================================================
import os
import io
import sys
import shutil
import zipfile

# ---------- ایزوله‌سازی کامل قبل از import کردن اپلیکیشن ----------
SCRIPT_ROOT = os.path.dirname(os.path.abspath(__file__))
SANDBOX = os.path.join(SCRIPT_ROOT, 'test_batch_sandbox')
if os.path.exists(SANDBOX):
    shutil.rmtree(SANDBOX)
os.makedirs(SANDBOX)
os.chdir(SANDBOX)          # همه مسیرهای نسبی 'projects/...' اینجا ساخته می‌شوند
sys.path.insert(0, SCRIPT_ROOT)

TEST_DIR = os.path.join(SANDBOX, 'test_files')
os.makedirs(TEST_DIR, exist_ok=True)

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


def make_test_epub(path, title, chapters=2, corrupt=False):
    """ساخت یک EPUB حداقلی معتبر برای تست (یا فایل عمداً خراب)"""
    if corrupt:
        with open(path, 'wb') as f:
            f.write(b'THIS IS NOT A VALID ZIP/EPUB FILE')
        return
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('mimetype', 'application/epub+zip', compress_type=zipfile.ZIP_STORED)
        zf.writestr('META-INF/container.xml',
                    '<?xml version="1.0" encoding="UTF-8"?>\n'
                    '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
                    '  <rootfiles>\n'
                    '    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>\n'
                    '  </rootfiles>\n'
                    '</container>')
        manifest_items = '\n    '.join(
            f'<item id="ch{i}" href="ch{i}.xhtml" media-type="application/xhtml+xml"/>'
            for i in range(chapters))
        spine_refs = '\n    '.join(f'<itemref idref="ch{i}"/>' for i in range(chapters))
        zf.writestr('OEBPS/content.opf',
                    '<?xml version="1.0" encoding="utf-8"?>\n'
                    '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="pub-id">\n'
                    '  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
                    f'    <dc:identifier id="pub-id">urn:test:{title}</dc:identifier>\n'
                    f'    <dc:title>{title}</dc:title>\n'
                    '    <dc:language>en</dc:language>\n'
                    '  </metadata>\n'
                    f'  <manifest>\n    {manifest_items}\n  </manifest>\n'
                    f'  <spine>\n    {spine_refs}\n  </spine>\n'
                    '</package>')
        for i in range(chapters):
            zf.writestr(f'OEBPS/ch{i}.xhtml',
                        '<?xml version="1.0" encoding="utf-8"?>\n'
                        '<html xmlns="http://www.w3.org/1999/xhtml">\n'
                        f'<head><title>Chapter {i + 1}</title></head>\n'
                        f'<body><h1>Chapter {i + 1}</h1><p>Sample text {i + 1}.</p></body>\n'
                        '</html>')


def main():
    print("=" * 62)
    print(" تست ابزار ترجمه گروهی — batch_queue")
    print(f" محیط ایزوله: {SANDBOX}")
    print("=" * 62)

    make_test_epub(os.path.join(TEST_DIR, 'book_one.epub'), 'BookOne', chapters=2)
    make_test_epub(os.path.join(TEST_DIR, 'book_two.epub'), 'BookTwo', chapters=3)
    make_test_epub(os.path.join(TEST_DIR, 'book_bad.epub'), 'BookBad', corrupt=True)
    make_test_epub(os.path.join(TEST_DIR, 'book_three.epub'), 'BookThree', chapters=1)

    from app import app
    client = app.test_client()

    # ---------- ۱. افزودن چند فایل همزمان ----------
    print("\n[1] افزودن چند فایل به صف")
    with open(os.path.join(TEST_DIR, 'book_one.epub'), 'rb') as f1, \
         open(os.path.join(TEST_DIR, 'book_two.epub'), 'rb') as f2, \
         open(os.path.join(TEST_DIR, 'book_bad.epub'), 'rb') as f3:
        r = client.post('/api/batch/add', data={
            'files': [
                (io.BytesIO(f1.read()), 'book_one.epub'),
                (io.BytesIO(f2.read()), 'book_two.epub'),
                (io.BytesIO(f3.read()), 'book_bad.epub'),
            ]
        }, content_type='multipart/form-data')
    data = r.get_json()
    check('درخواست موفق', r.status_code == 200 and data.get('success') is True)
    check('۳ فایل به صف اضافه شد', data.get('added') == 3)

    # ---------- ۲. شروع صف ----------
    print("\n[2] شروع صف و import کتاب اول")
    r = client.post('/api/batch/start')
    data = r.get_json()
    check('صف با موفقیت شروع شد', data.get('success') is True, data.get('error'))
    meta = data.get('meta') or {}
    check('کتاب اول بارگذاری شد', meta.get('original_name') == 'book_one')
    check('کتاب اول ۲ فصل دارد', len(meta.get('spine', [])) == 2)

    # ---------- ۳. افزودن فایل حین ترجمه ----------
    print("\n[3] افزودن فایل جدید در حین ترجمه")
    with open(os.path.join(TEST_DIR, 'book_three.epub'), 'rb') as f4:
        r = client.post('/api/batch/add', data={
            'files': [(io.BytesIO(f4.read()), 'book_three.epub')]
        }, content_type='multipart/form-data')
    data = r.get_json()
    check('فایل جدید اضافه شد', data.get('added') == 1)
    check('صف اکنون ۴ آیتم دارد', len(data['queue']['items']) == 4)

    # ---------- ۴. خروجی کتاب اول + بارگذاری بعدی ----------
    print("\n[4] خروجی خودکار کتاب اول و بارگذاری کتاب بعدی")
    r = client.post('/api/batch/complete-current')
    data = r.get_json()
    check('پیشروی موفق', data.get('success') is True, data.get('error'))
    exported = data.get('exported_to') or ''
    check('فایل خروجی روی دیسک ساخته شد', os.path.exists(exported), exported)
    check('نام فایل خروجی صحیح است', exported.endswith('book_one_fa.epub'))
    nxt = data.get('next') or {}
    check('کتاب بعدی (book_two) بارگذاری شد', nxt.get('original_name') == 'book_two')
    check('کتاب دوم ۳ فصل دارد', len(nxt.get('spine', [])) == 3)

    # ---------- ۵. اسکیپ خودکار فایل خراب ----------
    print("\n[5] اسکیپ خودکار فایل خراب")
    r = client.post('/api/batch/complete-current')
    data = r.get_json()
    check('پیشروی موفق', data.get('success') is True)
    nxt = data.get('next') or {}
    check('پس از فایل خراب، book_three بارگذاری شد', nxt.get('original_name') == 'book_three')
    statuses = {it['filename']: it['status'] for it in data['queue']['items']}
    check('فایل خراب با وضعیت error علامت خورد', statuses.get('book_bad.epub') == 'error')
    bad_item = next(it for it in data['queue']['items'] if it['filename'] == 'book_bad.epub')
    check('دلیل خطا ثبت شده است', bool(bad_item.get('error')))

    # ---------- ۶. پرش دستی ----------
    print("\n[6] پرش دستی از فایل در حال ترجمه")
    r = client.post('/api/batch/skip-current')
    data = r.get_json()
    check('پرش موفق', data.get('success') is True)
    check('فایل بعدی وجود ندارد (صف خالی)', data.get('next') is None)
    statuses = {it['filename']: it['status'] for it in data['queue']['items']}
    check('book_three با وضعیت skipped علامت خورد', statuses.get('book_three.epub') == 'skipped')
    check('حالت صف متوقف شد', data['queue']['mode'] == 'idle')

    # ---------- ۷. تلاش مجدد ----------
    print("\n[7] بازگرداندن فایل اسکیپ‌شده به صف")
    q = client.get('/api/batch/queue').get_json()
    item3 = next(it for it in q['items'] if it['filename'] == 'book_three.epub')
    r = client.post(f"/api/batch/retry/{item3['id']}")
    data = r.get_json()
    it3 = next(it for it in data['queue']['items'] if it['id'] == item3['id'])
    check('فایل دوباره در انتظار شد', it3['status'] == 'pending')

    # ---------- ۸. شروع مجدد و خروجی نهایی ----------
    print("\n[8] شروع مجدد و خروجی کتاب آخر")
    r = client.post('/api/batch/start')
    data = r.get_json()
    check('صف دوباره شروع شد', data.get('success') is True, data.get('error'))
    r = client.post('/api/batch/complete-current')
    data = r.get_json()
    check('کتاب آخر خروجی شد', data.get('success') is True)
    check('فایل بعدی وجود ندارد', data.get('next') is None)
    statuses = {it['filename']: it['status'] for it in data['queue']['items']}
    check('book_three با وضعیت done علامت خورد', statuses.get('book_three.epub') == 'done')

    # ---------- ۹. پاک‌سازی ----------
    print("\n[9] پاک کردن آیتم‌های خاتمه‌یافته")
    r = client.post('/api/batch/clear-finished')
    data = r.get_json()
    remaining = [it['filename'] for it in data['queue']['items']]
    check('همه آیتم‌های خاتمه‌یافته حذف شدند', len(remaining) == 0, remaining)

    # ---------- گزارش نهایی ----------
    print("\n" + "=" * 62)
    print(f" نتیجه: {PASSED} موفق  |  {FAILED} ناموفق")
    print("=" * 62)
    if FAILED:
        print("⚠ برخی تست‌ها ناموفق بودند — خطوط [FAIL] بالا را بررسی کنید.")
        sys.exit(1)
    print("✅ همه تست‌های ابزار ترجمه گروهی با موفقیت انجام شد.")


if __name__ == '__main__':
    main()