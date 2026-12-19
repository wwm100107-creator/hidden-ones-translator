"""Create a Windows Desktop shortcut pointing to the local .venv launcher."""
from __future__ import annotations

import ctypes
import subprocess
import tempfile
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
ICO_PATH = APP_DIR / "app" / "app.ico"
PYTHONW = APP_DIR / ".venv" / "Scripts" / "pythonw.exe"
RUN_PY = APP_DIR / "run.py"


def main() -> int:
    if not PYTHONW.exists():
        print(f"Không tìm thấy {PYTHONW}. Hãy chạy setup.bat trước.")
        return 1

    buf = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf)
    desktop_dir = Path(buf.value)

    tmp_lnk = desktop_dir / "HiddenOnesTranslator_tmp.lnk"
    final_lnk = desktop_dir / "Dịch Game - The Hidden Ones.lnk"

    ps_script = f"""$ws = New-Object -ComObject WScript.Shell
$sc = $ws.CreateShortcut("{tmp_lnk}")
$sc.TargetPath = "{PYTHONW}"
$sc.Arguments = '-X utf8 "{RUN_PY}"'
$sc.WorkingDirectory = "{APP_DIR}"
$sc.IconLocation = "{ICO_PATH},0"
$sc.Description = "Dich man hinh & Giai Thuat Phap 3 sao - The Hidden Ones (YiRenZhiXia)"
$sc.Save()
"""
    with tempfile.NamedTemporaryFile("w", suffix=".ps1", encoding="utf-8-sig", delete=False) as tf:
        tf.write(ps_script)
        ps_path = Path(tf.name)

    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(ps_path)],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=15,
        )
        if res.returncode != 0 or not tmp_lnk.exists():
            print("Không thể tạo shortcut:", res.stderr.strip())
            return 1
        tmp_lnk.replace(final_lnk)
        print(f"Đã tạo shortcut: {final_lnk}")
        return 0
    finally:
        ps_path.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
