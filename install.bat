@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion

cd /d "%~dp0"

set "AUTO_MODE=0"
if /I "%~1"=="--auto" set "AUTO_MODE=1"

title Shioaji Stock 一鍵安裝精靈
color 0B

echo ====================================================================
echo   [INSTALL] Shioaji Stock 台股量化工作站 - 一鍵安裝與環境設定
echo ====================================================================
echo.

REM --------------------------------------------------------------------
REM 1. 偵測 uv 與本機 Python 3.10+
REM --------------------------------------------------------------------
set "HAS_UV=0"
set "PY_CMD="

where uv >nul 2>&1
if not errorlevel 1 set "HAS_UV=1"

py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if not errorlevel 1 (
    set "PY_CMD=py -3"
) else (
    python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
    if not errorlevel 1 set "PY_CMD=python"
)

if "!HAS_UV!"=="1" echo [資訊] 偵測到極速套件管理工具 [uv]
if defined PY_CMD echo [資訊] 偵測到本機 Python 3.10+：!PY_CMD!

if "!HAS_UV!"=="0" if not defined PY_CMD goto :NO_PYTHON
goto :SETUP_VENV

:NO_PYTHON
color 0E
echo [警告] 系統尚未安裝 Python 3.10+，也未偵測到 uv 工具。
echo.
set "INSTALL_PY="
set /p "INSTALL_PY=是否立即透過 Windows 內建 winget 自動安裝 Python 3.11？(Y/N): "
if /I "!INSTALL_PY!"=="Y" goto :DO_WINGET
echo.
echo [提示] 正在為您開啟 Python 官方下載頁面，安裝時請務必勾選 Add Python to PATH。
start "" "https://www.python.org/downloads/"
if "!AUTO_MODE!"=="0" pause
exit /b 1

:DO_WINGET
where winget >nul 2>&1
if errorlevel 1 goto :NO_WINGET
echo [安裝] 正在透過 winget 下載並安裝 Python 3.11，請稍候...
winget install -e --id Python.Python.3.11 --accept-package-agreements --accept-source-agreements
if errorlevel 1 goto :WINGET_FAILED
echo.
color 0A
echo [完成] Python 3.11 已安裝！
echo [提示] 因環境變數 PATH 需重新載入，請關閉本視窗後再重新雙擊 install.bat。
echo.
pause
exit /b 0

:NO_WINGET
echo [錯誤] 此系統未提供 winget 工具，請手動安裝 Python 3.11。
start "" "https://www.python.org/downloads/"
if "!AUTO_MODE!"=="0" pause
exit /b 1

:WINGET_FAILED
color 0C
echo [錯誤] winget 安裝 Python 3.11 失敗，請前往官方網站手動安裝。
start "" "https://www.python.org/downloads/"
if "!AUTO_MODE!"=="0" pause
exit /b 1

REM --------------------------------------------------------------------
REM 2. 建立虛擬環境 .venv
REM --------------------------------------------------------------------
:SETUP_VENV
if exist "%~dp0.venv\Scripts\python.exe" goto :INSTALL_DEPS

echo.
echo [步驟 1/4] 正在建立專案獨立虛擬環境 [.venv]...
if "!HAS_UV!"=="1" goto :UV_CREATE_VENV
%PY_CMD% -m venv "%~dp0.venv"
if errorlevel 1 goto :VENV_FAILED
goto :INSTALL_DEPS

:UV_CREATE_VENV
if defined PY_CMD (
    uv venv "%~dp0.venv"
) else (
    uv venv "%~dp0.venv" --python 3.11
)
if errorlevel 1 goto :VENV_FAILED
goto :INSTALL_DEPS

:VENV_FAILED
color 0C
echo [錯誤] 建立虛擬環境 [.venv] 失敗，請確認磁碟空間與 Python 安裝狀態。
if "!AUTO_MODE!"=="0" pause
exit /b 1

REM --------------------------------------------------------------------
REM 3. 安裝 / 更新 requirements.txt 套件
REM --------------------------------------------------------------------
:INSTALL_DEPS
set "VENV_PY=%~dp0.venv\Scripts\python.exe"
if not exist "!VENV_PY!" goto :VENV_FAILED

echo.
echo [步驟 2/4] 正在安裝或更新相依套件 [requirements.txt]...
if "!HAS_UV!"=="1" goto :UV_INSTALL_DEPS

"!VENV_PY!" -m pip --version >nul 2>&1
if errorlevel 1 (
    echo [資訊] 虛擬環境內尚未包含 pip，正在透過 ensurepip 初始化...
    "!VENV_PY!" -m ensurepip --upgrade
    if errorlevel 1 goto :PIP_FAILED
)
"!VENV_PY!" -m pip install --upgrade pip
"!VENV_PY!" -m pip install -r "%~dp0requirements.txt"
if errorlevel 1 goto :PIP_FAILED
goto :WRITE_STAMP

:UV_INSTALL_DEPS
uv pip install --python "!VENV_PY!" -r "%~dp0requirements.txt"
if errorlevel 1 goto :PIP_FAILED
goto :WRITE_STAMP

:PIP_FAILED
color 0C
echo [錯誤] 套件安裝失敗，請檢查網路連線或上方錯誤訊息。
if "!AUTO_MODE!"=="0" pause
exit /b 1

:WRITE_STAMP
"!VENV_PY!" "%~dp0setup_wizard.py" --write-stamp
if errorlevel 1 (
    echo [警告] 寫入套件指紋失敗，不影響主要功能。
)

REM --------------------------------------------------------------------
REM 4. 首次 .env 與預設資料來源互動設定（已有 .env 自動保留）
REM --------------------------------------------------------------------
echo.
echo [步驟 3/4] 檢查環境設定檔 [.env]...
"!VENV_PY!" "%~dp0setup_wizard.py" --configure-env
if errorlevel 1 (
    echo [警告] 環境設定精靈未完成，您可稍後手動編輯 .env 檔案。
)

if "!AUTO_MODE!"=="1" goto :AUTO_DONE

REM --------------------------------------------------------------------
REM 5. 可選建立桌面捷徑並詢問是否立即啟動
REM --------------------------------------------------------------------
echo.
echo [步驟 4/4] 桌面捷徑與啟動確認
"!VENV_PY!" "%~dp0setup_wizard.py" --create-shortcuts

echo.
color 0A
echo ====================================================================
echo   [完成] Shioaji Stock 安裝與環境檢查已全數完成！
echo ====================================================================
echo.
set "RUN_NOW="
set /p "RUN_NOW=是否立即啟動系統？(Y/N): "
if /I "!RUN_NOW!"=="Y" (
    call "%~dp0start_app.bat"
    exit /b !errorlevel!
)
exit /b 0

:AUTO_DONE
echo.
echo [資訊] 自動安裝／套件更新完成，繼續啟動系統...
exit /b 0
