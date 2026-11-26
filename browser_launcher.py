# =====================================================================
#  browser_launcher.py  |  راه‌انداز مرورگر شخصی، ایزوله و با کنترل کش
# =====================================================================
import os
import time
import shutil
import socket
import subprocess
import webbrowser
from epub_utils import PROJECTS_ROOT

CHROME_PROFILE_DIR = os.path.abspath(os.path.join(PROJECTS_ROOT, 'chrome_profile'))
_browser_launched = False


def prune_chrome_cache():
    """پاکسازی کش‌های حجیم کروم در پروفایل شخصی برای جلوگیری از پر شدن دیسک و کندی"""
    default_dir = os.path.join(CHROME_PROFILE_DIR, 'Default')
    for cache_folder in ['Cache', 'Code Cache', 'GPUCache', 'Service Worker']:
        target = os.path.join(default_dir, cache_folder)
        if os.path.exists(target):
            try:
                shutil.rmtree(target, ignore_errors=True)
            except Exception:
                pass


def find_chrome_executable():
    candidates = [
        os.path.join(os.getcwd(), 'chrome', 'chrome.exe'),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    return None


def wait_for_server(host='127.0.0.1', port=5454, timeout=10.0):
    start_time = time.time()
    while time.time() - start_time < timeout:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return True
        except (socket.timeout, ConnectionRefusedError, OSError):
            time.sleep(0.25)
    return False


def launch_personal_browser(url="http://127.0.0.1:5454"):
    global _browser_launched
    if _browser_launched:
        return
    _browser_launched = True

    wait_for_server(host='127.0.0.1', port=5454)

    os.makedirs(CHROME_PROFILE_DIR, exist_ok=True)
    prune_chrome_cache()

    chrome_exe = find_chrome_executable()

    if chrome_exe:
        cmd = [
            chrome_exe,
            f"--app={url}",
            f"--user-data-dir={CHROME_PROFILE_DIR}",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-sync",
            "--disable-translate",
            "--disk-cache-size=10485760",     # سقف کش دیسک ۱۰ مگابایت
            "--media-cache-size=10485760",    # سقف کش رسانه ۱۰ مگابایت
            "--disable-background-networking",
            "--window-size=1366,850",
            "--window-position=center"
        ]
        try:
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except Exception:
            pass

    webbrowser.open(url)