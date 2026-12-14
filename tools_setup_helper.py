"""Helper used by 1_setup.bat: checks the computer and picks the right AI model size."""
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def ram_gb():
    try:
        import ctypes

        class MEM(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]
        m = MEM()
        m.dwLength = ctypes.sizeof(MEM)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return m.ullTotalPhys / 1024 ** 3
    except Exception:
        return 16.0


def set_model(model):
    cfg = HERE / "config.yaml"
    lines = cfg.read_text(encoding="utf-8").splitlines()
    for i, l in enumerate(lines):
        if l.strip().startswith("model:"):
            indent = l[: len(l) - len(l.lstrip())]
            lines[i] = f"{indent}model: {model}                  # chosen by 1_setup.bat for this computer"
            break
    cfg.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "model"
    if what == "model":
        gb = ram_gb()
        model = "qwen3.5:9b" if gb >= 12 else "qwen3.5:4b"
        set_model(model)
        print(model)
    elif what == "check":
        ok = True
        for name, path in (("LibreOffice (for old .doc / .xls files)", r"C:\Program Files\LibreOffice\program\soffice.exe"),
                           ("7-Zip (for .rar / .7z archives)", r"C:\Program Files\7-Zip\7z.exe")):
            if Path(path).exists():
                print(f"  OK       {name}")
            else:
                ok = False
                print(f"  MISSING  {name}  - optional, see README step 1")
        print(f"  RAM      {ram_gb():.0f} GB")
        sys.exit(0)
