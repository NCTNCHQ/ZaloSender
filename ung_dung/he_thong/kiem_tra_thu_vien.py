"""v1.13.1: Kiểm tra thư viện TRƯỚC khi mở ứng dụng.

Thiếu thư viện (vd máy vừa cài / nâng cấp Python, thư viện nằm ở bản Python cũ) thì trước đây bấm biểu tượng
không thấy gì hiện ra. Nay: hiện hộp thoại nêu rõ thiếu gì, cho TỰ CÀI NGAY (pip, cần Internet) rồi mở tiếp;
cài không được thì hướng dẫn chạy lại file cài đặt.
Chỉ dùng thư viện có sẵn của Python (không import pandas... ở đây).
"""
import importlib
import importlib.util
import os
import subprocess
import sys
import threading

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# tên module khi import -> tên gói khi cài bằng pip
REQUIRED = {"pandas": "pandas", "openpyxl": "openpyxl", "xlrd": "xlrd", "playwright": "playwright",
            "cryptography": "cryptography"}
TITLE = "Gửi tin Zalo – thiếu thư viện"
FIX_HINT = ("Cách sửa: mở thư mục cài ứng dụng, bấm đúp file cài đặt\n"
            "  • '1-CAI DAT (bam dup vao day).bat'  (bản cài từ v1.11)\n"
            "  • hoặc 'CAI_DAT.bat'  (bản cài cũ hơn)\n"
            "rồi mở lại ứng dụng. Cần có Internet.")


def missing():
    importlib.invalidate_caches()
    out = []
    for mod, pkg in REQUIRED.items():
        try:
            if importlib.util.find_spec(mod) is None:
                out.append(pkg)
        except (ImportError, ValueError):
            out.append(pkg)
    return out


def console_python():
    """pythonw.exe (không cửa sổ) -> dùng python.exe cùng thư mục để chạy pip."""
    exe = sys.executable or "python"
    if os.path.basename(exe).lower() == "pythonw.exe":
        alt = os.path.join(os.path.dirname(exe), "python.exe")
        if os.path.isfile(alt):
            return alt
    return exe


def pip_install(pkgs):
    """Trả về (thành công, đoạn cuối thông báo lỗi)."""
    req = os.path.join(BASE_DIR, "requirements.txt")
    args = [console_python(), "-m", "pip", "install", "--disable-pip-version-check"]
    args += ["-r", req] if os.path.isfile(req) else list(pkgs)
    flags = 0x08000000 if sys.platform.startswith("win") else 0  # CREATE_NO_WINDOW
    try:
        r = subprocess.run(args, capture_output=True, text=True, creationflags=flags, timeout=900,
                           stdin=subprocess.DEVNULL)
    except Exception as e:  # không có pip / hết thời gian...
        return False, str(e)
    tail = ((r.stderr or "") + "\n" + (r.stdout or "")).strip()[-600:]
    return r.returncode == 0, tail


def _log(text):
    try:
        import datadir
        with open(datadir.path("loi.txt"), "w", encoding="utf-8") as f:
            f.write(text)
    except Exception:
        pass


def _native_box(text):
    """Khi cả tkinter cũng không có: hộp thoại của Windows."""
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, text, TITLE, 0x10 | 0x40000)
            return
        except Exception:
            pass
    print(f"{TITLE}: {text}")


def ensure(ask=None, show=None):
    """Gọi đầu tiên khi mở ứng dụng. Đủ thư viện -> không làm gì. ask/show: thay hộp thoại (kiểm thử)."""
    miss = missing()
    if not miss:
        return True
    names = ", ".join(miss)
    try:
        import tkinter as tk
        from tkinter import messagebox, ttk
    except Exception:
        _native_box(f"Máy thiếu thư viện: {names}.\n\n{FIX_HINT}")
        _log(f"Thiếu thư viện: {names} (không có tkinter)")
        sys.exit(1)

    root = tk.Tk()
    root.withdraw()
    ask = ask or (lambda t, m: messagebox.askyesno(t, m, parent=root))
    show = show or (lambda kind, t, m: getattr(messagebox, kind)(t, m, parent=root))
    if not ask(TITLE, f"Máy đang thiếu thư viện cần cho ứng dụng:\n   {names}\n\n"
                      "Thường gặp khi máy vừa cài thêm hoặc nâng cấp Python.\n\n"
                      "Bấm YES để TỰ CÀI NGAY (cần Internet, khoảng 1–3 phút).\n"
                      "Bấm NO để tự cài sau."):
        show("showinfo", TITLE, FIX_HINT)
        _log(f"Thiếu thư viện: {names} (người dùng chọn cài sau)")
        root.destroy()
        sys.exit(1)

    # cửa sổ chờ trong lúc pip chạy
    win = tk.Toplevel(root)
    win.title("Đang cài thư viện…")
    win.resizable(False, False)
    win.configure(background="#FFFFFF")
    tk.Label(win, text="Đang cài thư viện, vui lòng đợi…", bg="#FFFFFF", fg="#1C2430",
             font=("Segoe UI", 11, "bold") if sys.platform.startswith("win") else ("", 11, "bold")
             ).pack(padx=24, pady=(20, 4), anchor="w")
    tk.Label(win, text=names, bg="#FFFFFF", fg="#6B7686").pack(padx=24, anchor="w")
    bar = ttk.Progressbar(win, mode="indeterminate", length=360)
    bar.pack(padx=24, pady=(12, 22))
    bar.start(12)
    win.protocol("WM_DELETE_WINDOW", lambda: None)  # không cho đóng giữa chừng
    result = {}

    def work():
        result["ok"], result["tail"] = pip_install(miss)

    th = threading.Thread(target=work, daemon=True)
    th.start()

    def wait():
        if th.is_alive():
            root.after(300, wait)
        else:
            root.quit()
    root.after(300, wait)
    root.mainloop()
    win.destroy()

    still = missing()
    if result.get("ok") and not still:
        root.destroy()
        return True  # cài xong -> mở ứng dụng luôn
    detail = result.get("tail", "")
    _log(f"Cài thư viện thất bại. Còn thiếu: {', '.join(still) or names}\n\n{detail}")
    show("showerror", TITLE, f"Chưa cài được thư viện: {', '.join(still) or names}.\n\n{FIX_HINT}\n\n"
                             f"Chi tiết (đã lưu vào loi.txt):\n{detail[-300:]}")
    root.destroy()
    sys.exit(1)
