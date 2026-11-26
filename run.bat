@echo off
setlocal enabledelayedexpansion
chcp 65001 > nul

rem هدایت قطعی خط فرمان به پوشه محل قرارگیری اسکریپت
cd /d "%~dp0"

title سامانه مترجم هوشمند کتاب (نسخه اختصاصی دسکتاپ)
echo =====================================================================
echo  در حال راه‌اندازی سامانه مترجم هوشمند کتاب...
echo =====================================================================

rem بررسی وجود کامپایلر Go و ساخت خودکار core_engine.exe
rem [اصلاح‌شده]: پشتیبانی از هر دو ساختار — سورس Go در پوشه core\ یا در ریشه
if not exist "core_engine.exe" (
    where go >nul 2>&1
    if !errorlevel! equ 0 (
        echo [Go Core] در حال کامپایل هسته اختصاصی Go...
        if exist "core\go.mod" (
            pushd "core"
            go build -o "..\core_engine.exe" .
            popd
        ) else if exist "go.mod" (
            go build -o "core_engine.exe" .
        )
    )
)

rem اجرای هسته Go در پس‌زمینه در صورت وجود
if exist "core_engine.exe" (
    echo [Go Core] هسته پرسرعت فعال شد.
    start "" /b core_engine.exe
)

rem پیدا کردن مفسر پایتون به صورت خودکار
set "PY_CMD="
if exist "venv\Scripts\python.exe" (
    set "PY_CMD=venv\Scripts\python.exe"
) else if exist ".\venv\Scripts\python.exe" (
    set "PY_CMD=.\venv\Scripts\python.exe"
) else (
    where python >nul 2>&1
    if !errorlevel! equ 0 (
        set "PY_CMD=python"
    ) else (
        where py >nul 2>&1
        if !errorlevel! equ 0 (
            set "PY_CMD=py"
        )
    )
)

rem اخطار در صورت عدم وجود پایتون
if "%PY_CMD%"=="" (
    echo.
    echo [خطا] پایتون در سیستم یا پوشه venv یافت نشد!
    echo لطفاً پایتون را نصب کرده یا محیط مجازی venv را فعال کنید.
    echo.
    pause
    exit /b 1
)

echo [Python] اجرای سرور با: %PY_CMD%
echo ---------------------------------------------------------------------
"%PY_CMD%" app.py

if !errorlevel! neq 0 (
    echo.
    echo =====================================================================
    echo  اجرای سرور با خطا متوقف شد. متن خطای بالا را مطالعه فرمایید.
    echo =====================================================================
)

pause