"""
Windows 一鍵安裝精靈輔助腳本 (僅使用 Python 標準函式庫)
提供：
  - --check-deps        比對 requirements.txt 與虛擬環境雜湊指紋
  - --write-stamp       將 requirements.txt 的 SHA256 寫入虛擬環境
  - --configure-env     首次無 .env 時互動引導設定 Yahoo 免費模式或 Shioaji 金鑰
  - --create-shortcuts  可選建立 Windows 桌面啟動 / 停止捷徑
"""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Dict

STAMP_FILENAME = ".requirements.sha256"

DEFAULT_ENV_TEMPLATE = """# Shioaji Stock Wish List Updater 環境變數設定
SHIOAJI_API_KEY=
SHIOAJI_SECRET_KEY=
SHIOAJI_ENV=simulation
DB_DIR=data
DB_NAME=Shioaji.db
DEFAULT_START_DAYS=30
YAHOO_IMPORT_MAX_PRICE=100
YAHOO_IMPORT_LIMIT=20
YAHOO_60K_BACKTRACK_DAYS=365
YAHOO_1D_BACKTRACK_DAYS=1825
"""


def get_requirements_hash(root: Path) -> str:
    req_path = root / "requirements.txt"
    if not req_path.exists():
        return ""
    return hashlib.sha256(req_path.read_bytes()).hexdigest()


def find_venv_dir(root: Path) -> Path:
    """Finds .venv (preferred) or legacy venv directory."""
    dot_venv = root / ".venv"
    if dot_venv.exists():
        return dot_venv
    legacy_venv = root / "venv"
    if legacy_venv.exists():
        return legacy_venv
    return dot_venv


def check_deps(root: Path) -> int:
    req_hash = get_requirements_hash(root)
    if not req_hash:
        print("[警告] 找不到 requirements.txt，無法比對套件狀態。")
        return 1

    # Check both .venv and legacy venv for an existing matching stamp
    candidates = [root / ".venv" / STAMP_FILENAME, root / "venv" / STAMP_FILENAME]
    for stamp_path in candidates:
        if stamp_path.exists():
            try:
                saved_hash = stamp_path.read_text(encoding="utf-8").strip()
                if saved_hash == req_hash:
                    return 0
            except OSError:
                continue
    return 1


def write_stamp(root: Path) -> int:
    req_hash = get_requirements_hash(root)
    if not req_hash:
        print("[錯誤] 找不到 requirements.txt，無法寫入安裝指紋。")
        return 1

    venv_dir = find_venv_dir(root)
    venv_dir.mkdir(parents=True, exist_ok=True)
    stamp_path = venv_dir / STAMP_FILENAME
    stamp_path.write_text(req_hash + "\n", encoding="utf-8")
    print(f"[資訊] 已記錄套件指紋：{stamp_path}")
    return 0


def render_env_content(root: Path, overrides: Dict[str, str]) -> str:
    example_path = root / ".env.example"
    if example_path.exists():
        base_text = example_path.read_text(encoding="utf-8")
    else:
        base_text = DEFAULT_ENV_TEMPLATE

    lines = base_text.splitlines()
    applied = set()
    new_lines = []

    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in line:
            key = line.split("=", 1)[0].strip()
            if key in overrides:
                new_lines.append(f"{key}={overrides[key]}")
                applied.add(key)
                continue
        new_lines.append(line)

    for key, val in overrides.items():
        if key not in applied:
            new_lines.append(f"{key}={val}")

    return "\n".join(new_lines) + "\n"


def update_config_source(root: Path, source: str) -> None:
    config_path = root / "config.json"
    data = {}
    if config_path.exists():
        try:
            loaded = json.loads(config_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except (OSError, json.JSONDecodeError):
            data = {}
    data["active_source"] = source
    config_path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def configure_env(root: Path, reconfigure: bool = False) -> int:
    env_path = root / ".env"
    if env_path.exists() and not reconfigure:
        print("[資訊] 偵測到既有 .env 設定檔，保留原設定不覆蓋。")
        return 0

    print()
    print("=" * 64)
    print("  首次環境設定精靈 (.env 與預設資料來源)")
    print("=" * 64)
    print("  [1] Yahoo Finance 免費免金鑰模式 (推薦新手，立即可用)")
    print("  [2] Shioaji 永豐金證券 API 模式 (支援 1K 歷史與即時快照)")
    print()

    try:
        choice = input("請選擇預設資料來源 [1/2，直接按 Enter 預設 1]: ").strip()
    except EOFError:
        choice = "1"

    if choice == "2":
        try:
            api_key = input("請輸入 SHIOAJI_API_KEY: ").strip()
            secret_key = input("請輸入 SHIOAJI_SECRET_KEY: ").strip()
            env_mode = input("請輸入連線環境 [simulation/production，預設 simulation]: ").strip().lower()
        except EOFError:
            api_key, secret_key, env_mode = "", "", "simulation"

        if env_mode not in ("simulation", "production"):
            env_mode = "simulation"

        env_content = render_env_content(
            root,
            {
                "SHIOAJI_API_KEY": api_key,
                "SHIOAJI_SECRET_KEY": secret_key,
                "SHIOAJI_ENV": env_mode,
            },
        )
        env_path.write_text(env_content, encoding="utf-8")
        update_config_source(root, "shioaji")
        print("[完成] 已建立 .env 並將 config.json 設為 shioaji 模式。")
        if not api_key or not secret_key:
            print("[提示] 您尚未填入完整 API 金鑰，日後可直接編輯 .env 補齊。")
    else:
        env_content = render_env_content(root, {})
        env_path.write_text(env_content, encoding="utf-8")
        update_config_source(root, "yahoo")
        print("[完成] 已建立 .env 並將 config.json 設為 yahoo 免費模式。")

    return 0


def _ps_single_quote(value: str) -> str:
    return value.replace("'", "''")


def create_shortcuts(root: Path, assume_yes: bool = False) -> int:
    if sys.platform != "win32":
        print("[提示] 目前非 Windows 環境，略過建立桌面捷徑。")
        return 0

    if not assume_yes:
        try:
            ans = input("\n是否在 Windows 桌面建立啟動與停止捷徑？(y/N): ").strip().lower()
        except EOFError:
            ans = "n"
        if ans not in ("y", "yes"):
            print("[資訊] 已略過建立桌面捷徑。")
            return 0

    start_bat = str((root / "start_app.bat").resolve())
    stop_bat = str((root / "stop_app.bat").resolve())
    work_dir = str(root.resolve())

    ps_script = f"""
$ErrorActionPreference = 'Stop'
$desktop = [Environment]::GetFolderPath('Desktop')
$shell = New-Object -ComObject WScript.Shell

$s1 = $shell.CreateShortcut((Join-Path $desktop 'Shioaji 台股量化工作站.lnk'))
$s1.TargetPath = '{_ps_single_quote(start_bat)}'
$s1.WorkingDirectory = '{_ps_single_quote(work_dir)}'
$s1.Description = '啟動 Shioaji Stock 台股量化工作站'
$s1.Save()

$s2 = $shell.CreateShortcut((Join-Path $desktop '停止 Shioaji 伺服器.lnk'))
$s2.TargetPath = '{_ps_single_quote(stop_bat)}'
$s2.WorkingDirectory = '{_ps_single_quote(work_dir)}'
$s2.Description = '停止 Shioaji Stock 背景伺服器'
$s2.Save()
"""

    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if res.returncode == 0:
            print("[完成] 已於桌面建立「Shioaji 台股量化工作站」與「停止 Shioaji 伺服器」捷徑。")
        else:
            err_msg = (res.stderr or res.stdout or "").strip()
            print(f"[警告] 建立桌面捷徑失敗，可稍後手動建立捷徑：{err_msg}")
    except Exception as exc:
        print(f"[警告] 建立桌面捷徑時發生例外：{exc}")

    # Never fail the installer solely because shortcut creation failed
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Shioaji Stock 安裝與環境設定輔助精靈")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent,
        help="專案根目錄路徑（預設為腳本所在目錄）",
    )
    parser.add_argument("--check-deps", action="store_true", help="檢查 requirements.txt 是否與已安裝指紋一致")
    parser.add_argument("--write-stamp", action="store_true", help="寫入 requirements.txt SHA256 安裝指紋")
    parser.add_argument("--configure-env", action="store_true", help="若無 .env 則互動建立 .env 與 config.json")
    parser.add_argument("--reconfigure", action="store_true", help="搭配 --configure-env 強制重新引導設定")
    parser.add_argument("--create-shortcuts", action="store_true", help="於 Windows 桌面建立啟動/停止捷徑")
    parser.add_argument("--yes", action="store_true", help="略過確認提示（搭配 --create-shortcuts）")

    args = parser.parse_args()
    root = args.root.resolve()

    if not any([args.check_deps, args.write_stamp, args.configure_env, args.create_shortcuts]):
        parser.print_help()
        return 0

    if args.check_deps:
        return check_deps(root)

    exit_code = 0
    if args.write_stamp:
        exit_code = write_stamp(root)
        if exit_code != 0:
            return exit_code

    if args.configure_env:
        exit_code = configure_env(root, reconfigure=args.reconfigure)
        if exit_code != 0:
            return exit_code

    if args.create_shortcuts:
        exit_code = create_shortcuts(root, assume_yes=args.yes)

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
