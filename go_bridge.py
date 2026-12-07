# =====================================================================
#  go_bridge.py  |  پل ارتباطی بین پایتون و موتور پرسرعت Go
# =====================================================================
import os
import json
import urllib.request
import subprocess

GO_ENGINE_URL = "http://127.0.0.1:5455"
_go_process = None


def is_go_engine_alive():
    try:
        req = urllib.request.Request(f"{GO_ENGINE_URL}/health", headers={"User-Agent": "PythonBridge"})
        with urllib.request.urlopen(req, timeout=0.4) as resp:
            return resp.status == 200
    except Exception:
        return False


def start_go_engine_if_needed():
    global _go_process
    if is_go_engine_alive():
        return True

    exe_path = os.path.join(os.getcwd(), "core_engine.exe")
    if os.path.exists(exe_path):
        try:
            _go_process = subprocess.Popen([exe_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except Exception as e:
            print(f"Error launching core_engine.exe: {e}")
    return False


def call_go(endpoint, payload):
    try:
        url = f"{GO_ENGINE_URL}/{endpoint}"
        data = json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=15.0) as resp:
            return json.loads(resp.read().decode('utf-8'))
    except Exception:
        return None


def go_scan_folder(folder_path):
    res = call_go("scan-folder", {"folder_path": folder_path})
    if res and res.get("success"):
        return res.get("to_queue", []), res.get("skipped_pairs", [])
    return None, None


def go_validate_chapter(content):
    res = call_go("validate-chapter", {"content": content})
    if res:
        return res
    return None


def go_find_cover(epub_path):
    res = call_go("find-cover", {"epub_path": epub_path})
    if res and res.get("success"):
        return res.get("cover_path")
    return None