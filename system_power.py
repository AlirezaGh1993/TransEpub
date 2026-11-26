# =====================================================================
#  system_power.py  |  مدیریت هوشمند روشن ماندن صفحه نمایش در حین ترجمه
# =====================================================================
import sys
import ctypes

# ثوابت استاندارد هسته ویندوز (Windows Kernel API)
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002


def set_display_stay_awake(enable=True):
    """
    روشن نگه داشتن قطعی مانیتور در حین ترجمه و بازگردانی تنظیمات پس از اتمام
    """
    if sys.platform == 'win32':
        try:
            if enable:
                # جلوگیری از به خواب رفتن سیستم و خاموش شدن مانیتور
                ctypes.windll.kernel32.SetThreadExecutionState(
                    ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED
                )
            else:
                # بازگشت به تنظیمات عادی سیستم عامل
                ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
            return True
        except Exception as e:
            print(f"Error setting system power state: {e}")
    return False