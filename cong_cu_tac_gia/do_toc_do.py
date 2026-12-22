"""Đo tốc độ giao diện trước khi phát hành (v1.14.1). Chạy trên Linux có Xvfb:

    xvfb-run -a -s "-screen 0 1920x1080x24" python3 cong_cu_tac_gia/do_toc_do.py

Tự tạo dữ liệu GIẢ trong thư mục tạm (không đụng dữ liệu thật). Thao tác nào chậm hơn NGUONG_MS thì báo lỗi (mã thoát 1).
Mốc v1.13.2 / v1.14.1 trên máy thử: chuyển thẻ ~45 ms, đổi kích thước ~40 ms, mở Bước 2 ~70 ms, mở "Cột dữ liệu" ~40 ms.
"""
import json
import os
import sys
import tempfile
import time

NGUONG_MS = 150
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "ung_dung", "he_thong"))
TMP = tempfile.mkdtemp(prefix="zalosender_tocdo_")
os.environ["ZALOSENDER_DATA"] = os.path.join(TMP, "data")
os.makedirs(os.environ["ZALOSENDER_DATA"], exist_ok=True)


def du_lieu_gia():
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A6"] = "Tài khoản: 131, Từ ngày 01/01/2026 đến ngày 05/12/2026"
    for i, h in enumerate(["Mã khách hàng", "Tên khách hàng", "TK", "D1", "D2", "P1", "P2", "Dư Nợ cuối kỳ", "C", "Số Dropbox"], 1):
        ws.cell(8, i, h)
    for c in "DEFGHI":
        ws[c + "9"] = "Số tiền"
    groups, pdf = [], os.path.join(TMP, "pdf")
    os.makedirs(pdf)
    for k in range(120):
        code = str(10 + k)
        ws.cell(10 + k, 1, f"01000{k:05d}")
        ws.cell(10 + k, 2, f"CÔNG TY TNHH MẪU SỐ {k}")
        ws.cell(10 + k, 8, (k % 7) * 1_080_000)
        ws.cell(10 + k, 10, code)
        groups.append({"name": f"{code}. Kế toán cty Mẫu {k}", "members": "5 thành viên"})
        if k % 3:
            open(os.path.join(pdf, f"{code}. Mau {k}.pdf"), "wb").write(b"%PDF-1.4\n%%EOF\n")
    xlsx = os.path.join(TMP, "cong_no_gia.xlsx")
    wb.save(xlsx)
    with open(os.path.join(os.environ["ZALOSENDER_DATA"], "nhom_zalo.json"), "w", encoding="utf-8") as f:
        json.dump({"updated": "01/01/2026 08:00", "groups": groups}, f, ensure_ascii=False)
    return xlsx, pdf


def main():
    xlsx, pdf = du_lieu_gia()
    import app as A
    A.messagebox.showinfo = lambda *a, **k: None
    root = A.App()
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    root.geometry(f"{sw}x{sh - 40}+0+0")
    root.update()
    root.load_file(xlsx)
    root.pdf_dir.set(pdf)
    root.refresh_info()
    root.update()
    bad = []

    def do(label, fn, n=6):
        t0 = time.time()
        for _ in range(n):
            fn()
            root.update()
        ms = (time.time() - t0) / n * 1000
        print(f"  {label:<34} {ms:6.0f} ms" + ("   ⚠ CHẬM" if ms > NGUONG_MS else ""))
        if ms > NGUONG_MS:
            bad.append(label)

    def step2():
        root.open_step2()
        root.update()
        for w in root.winfo_children():
            if isinstance(w, A.ComposeWindow):
                w.destroy()

    print(f"Màn hình {sw}x{sh}, ngưỡng {NGUONG_MS} ms")
    do("Chuyển thẻ Khách hàng <-> Nhóm", lambda: (root.nb.select(1), root.update(), root.nb.select(0)))
    do("Mở + đóng 'Cột dữ liệu'", lambda: (root.toggle_cfg(True), root.update(), root.toggle_cfg(False)))
    do("Đổi kích thước cửa sổ", lambda: (root.geometry(f"{sw - 200}x{sh - 140}+0+0"), root.update(),
                                          root.geometry(f"{sw}x{sh - 40}+0+0")), 4)
    do("Mở + đóng Bước 2", step2, 3)
    do("Lọc chip Sẵn sàng / Tất cả", lambda: (root.set_status_filter("ready"), root.set_status_filter("all")))
    print("KẾT QUẢ:", "ĐẠT" if not bad else "CHẬM ở: " + ", ".join(bad))
    os._exit(1 if bad else 0)


if __name__ == "__main__":
    main()
