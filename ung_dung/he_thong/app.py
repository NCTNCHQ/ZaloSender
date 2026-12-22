"""Ứng dụng gửi tin nhắn Zalo tự động cho khách hàng / nhóm được chọn.

Bước 1: Chọn khách hàng (từ file Excel/CSV) và/hoặc nhóm Zalo (lấy từ Zalo Web) bằng cách tích chọn.
Bước 2: Nhập nội dung tin nhắn, chọn file PDF đính kèm -> Gửi (tin nhắn trước, PDF sau).
"""
import csv
import datetime
import json
import os
import queue
import random
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
import traceback
from collections import Counter
from tkinter import filedialog, messagebox, ttk

import kiem_tra_thu_vien  # v1.13.1: thiếu thư viện -> báo rõ và cho tự cài, trước khi import pandas...
kiem_tra_thu_vien.ensure()
import core  # noqa: E402
import license as lic  # noqa: E402
from version import APP_NAME, APP_VERSION, AUTHOR, AUTHOR_EMAIL

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ICON_ICO = os.path.join(BASE_DIR, "icon.ico")
ICON_PNG = os.path.join(BASE_DIR, "icon.png")
import datadir  # noqa: E402

GROUPS_FILE = datadir.path("nhom_zalo.json")
CHECK, UNCHECK = "☑", "☐"
NONE = "(không dùng)"
GROUP_FIELD = "Tên nhóm"
MONTH_FIELD = "Tháng"
DATE_FIELD = "Đến ngày"     # v1.11: lấy từ dòng "Từ ngày … đến ngày …" của file công nợ
AMOUNT_FIELD = "Số tiền"    # v1.11: luôn dùng được {Số tiền} = cột số tiền đã chọn
DEFAULT_TEMPLATE = """Công ty A-One Kính gửi Quý Khách hàng đề nghị thanh toán phí dịch vụ Tháng {Tháng} và hóa đơn kèm theo.
Kính đề nghị quý khách hàng thanh toán số tiền trên bằng Chuyển Khoản trong vòng 7 ngày từ khi nhận được hóa đơn

Thông tin chi tiết
Công Ty TNHH Tư Vấn A-one
Số TK: 25058788
Tại Ngân hàng Thương mại cổ phần Kỹ Thương Việt Nam (Techcombank) – Trụ sở vận hành
Số tiền thanh toán: {Số tiền} VNĐ

Trân Trọng cảm ơn quý khách hàng!"""
# v1.11: mẫu cho file công nợ của kế toán (số tiền = tổng dư nợ cộng dồn đến ngày lập báo cáo)
CONG_NO_NAME = "AONE – Công nợ"
CONG_NO_TEMPLATE = """Công ty A-One kính gửi Quý Khách hàng thông báo công nợ phí dịch vụ tính đến ngày {Đến ngày} và hóa đơn kèm theo.
Kính đề nghị quý khách hàng thanh toán số tiền trên bằng Chuyển Khoản trong vòng 7 ngày từ khi nhận được hóa đơn

Thông tin chi tiết
Công Ty TNHH Tư Vấn A-one
Số TK: 25058788
Tại Ngân hàng Thương mại cổ phần Kỹ Thương Việt Nam (Techcombank) – Trụ sở vận hành
Tổng số tiền cần thanh toán: {Số tiền} VNĐ

Trân Trọng cảm ơn quý khách hàng!"""


FRIEND_FIELD = "Tên bạn bè"
ZALO_FIELD = "Tên Zalo"  # v1.8: trường chung cho mọi người nhận (tên nhóm / bạn bè trên Zalo)
VN_LETTERS = ["A", "Ă", "Â", "B", "C", "D", "Đ", "E", "Ê", "G", "H", "I", "K", "L", "M", "N", "O", "Ô", "Ơ",
              "P", "Q", "R", "S", "T", "U", "Ư", "V", "X", "Y", "0-9"]
LIST_KINDS = {
    "nhom": {"unit": "nhóm", "file": "nhom_zalo.json", "fetch": "🔄 Lấy danh sách nhóm từ Zalo",
             "name_col": "Tên nhóm", "export": "DanhSachNhomZalo", "sheet": "Nhóm Zalo",
             "sorts": (("num", "1. Số đầu tên"), ("mem", "2. Thành viên (nhiều → ít)"), ("az", "3. A → Z")),
             "shows": (("num", "1. Chỉ nhóm có số"), ("matched", "2. Chỉ đã ghép Excel"),
                       ("unmatched", "3. Chỉ chưa ghép"), ("checked", "4. Chỉ đã tích ☑"),
                       ("all", "5. Mặc định (tất cả)")),
             "hint": "Tích ở đây để gửi cho nhóm KHÔNG có trong file Excel (thông báo chung). "
                     "Nhóm đã ghép với khách trong Excel sẽ tự gộp (chỉ gửi 1 lần)."},
    "ban": {"unit": "bạn bè", "file": "ban_be_zalo.json", "fetch": "🔄 Lấy danh sách bạn bè từ Zalo",
            "name_col": "Tên bạn bè", "export": "DanhSachBanBeZalo", "sheet": "Bạn bè Zalo",
            "sorts": (("num", "1. Số đầu tên"), ("az", "2. A → Z"), ("za", "3. Z → A"),
                      ("matched", "4. Đã ghép Excel lên trước"), ("recent", "5. Gửi gần nhất lên trước")),
            "shows": (("num", "1. Chỉ tên có số"), ("matched", "2. Chỉ bạn đã ghép Excel"),
                      ("unmatched", "3. Chỉ bạn chưa ghép"), ("checked", "4. Chỉ bạn đã tích ☑"),
                      ("all", "5. Mặc định (tất cả)")),
            "hint": "Tích để gửi thông báo chung cho bạn bè. Khách trong Excel là bạn bè thì ghép ở '🔗 Ghép Zalo'. "
                    "Người TRÙNG TÊN sẽ không được gửi (không phân biệt được)."},
}


def set_icon(win):
    pro = lic.is_pro()
    ico = os.path.join(BASE_DIR, "icon_pro.ico" if pro else "icon.ico")
    png = os.path.join(BASE_DIR, "icon_pro.png" if pro else "icon.png")
    try:
        if sys.platform.startswith("win") and os.path.exists(ico):
            win.iconbitmap(ico)
        elif os.path.exists(png):
            win._icon_img = tk.PhotoImage(file=png)
            win.iconphoto(True, win._icon_img)
    except Exception:
        pass


def app_title():
    return f"{APP_NAME} – {lic.get().edition} v{APP_VERSION}"


# ================= v1.13: HỆ THỐNG GIAO DIỆN (màu, chữ, khoảng cách dùng chung) =================
C = {
    "bg": "#EEF2FA",        # nền ứng dụng (xanh tím rất nhạt)
    "surface": "#FFFFFF",   # thẻ kính / bảng
    "subtle": "#F5F7FC",    # dòng xen kẽ, ô phụ
    "border": "#E3E8F2",
    "border_strong": "#D3DAE6",
    "head_l": "#E6F0FF", "head_r": "#EFE9FF",   # dải tiêu đề chuyển màu (xanh trời -> tím nhạt)
    "track": "#E2E8F3",     # rãnh thanh thẻ
    "text": "#1C2430",
    "muted": "#6B7686",
    "accent": "#0068FF",    # xanh Zalo
    "accent_dark": "#0052CC",
    "accent_soft": "#E8F1FF",
    "ok": "#15803D", "ok_soft": "#E7F6EC",
    "warn": "#B45309", "warn_soft": "#FFF4E0",
    "err": "#C0262D", "err_soft": "#FDECEC",
    "gold": "#8A5A00", "gold_soft": "#FFF3D1", "gold_line": "#F0C14B",
}
UI = {"scale": 1.0, "family": "", "boost": 0}


def px(v):
    """Kích thước điểm ảnh theo độ phóng màn hình (Windows 125% / 150% vẫn cân đối)."""
    return int(round(v * UI["scale"]))


def font(size=10, weight="normal"):
    fam = UI["family"]
    size = size + UI["boost"]  # v1.14: màn hình lớn -> chữ to hơn một cỡ
    if weight == "bold" and fam == "Segoe UI":
        return ("Segoe UI Semibold", size)
    return (fam, size, weight) if weight != "normal" else (fam, size)


def setup_style(root):
    """v1.13: giao diện sáng, phẳng, một màu nhấn (xanh Zalo); nút phụ viền mảnh, nút chính xanh đậm."""
    st = ttk.Style(root)
    try:
        st.theme_use("clam")
    except tk.TclError:
        pass
    try:
        UI["scale"] = max(1.0, min(2.0, root.winfo_fpixels("1i") / 96.0))
    except Exception:
        UI["scale"] = 1.0
    UI["family"] = "Segoe UI" if sys.platform.startswith("win") else ""
    try:  # v1.14: màn hình rộng (>= 1600 điểm sau khi trừ độ phóng) -> chữ +1 cỡ, khoảng cách rộng hơn chút
        if root.winfo_screenwidth() / UI["scale"] >= 1600:
            UI["boost"] = 1
            UI["scale"] *= 1.08
    except Exception:
        pass
    bg, sf, bd = C["bg"], C["surface"], C["border"]
    st.configure(".", font=font(10), background=bg, foreground=C["text"], bordercolor=bd,
                 lightcolor=bg, darkcolor=bg, troughcolor=C["subtle"], focuscolor=C["accent"])
    st.configure("TFrame", background=bg)
    st.configure("Card.TFrame", background=sf)
    st.configure("TLabel", background=bg, foreground=C["text"])
    st.configure("Card.TLabel", background=sf)
    st.configure("Muted.TLabel", foreground=C["muted"])
    st.configure("CardMuted.TLabel", background=sf, foreground=C["muted"])
    st.configure("Title.TLabel", font=font(11, "bold"))
    st.configure("CardTitle.TLabel", background=sf, font=font(10, "bold"))
    st.configure("Warn.TLabel", foreground=C["err"], font=font(9, "bold"))
    # Nút phụ: nền trắng, viền mảnh
    st.configure("TButton", padding=(px(12), px(5)), borderwidth=1, relief="solid", background=sf,
                 foreground=C["text"], bordercolor=C["border_strong"], lightcolor=sf, darkcolor=sf,
                 focuscolor=sf, font=font(10))
    st.map("TButton", background=[("disabled", C["subtle"]), ("pressed", C["accent_soft"]), ("active", "#F1F5FB")],
           bordercolor=[("active", C["accent"])], foreground=[("disabled", "#A0A8B4")],
           lightcolor=[("active", "#F1F5FB")], darkcolor=[("active", "#F1F5FB")])
    # Nút chính: xanh đậm, chữ trắng
    st.configure("Accent.TButton", font=font(10, "bold"), foreground="#FFFFFF", background=C["accent"],
                 bordercolor=C["accent"], lightcolor=C["accent"], darkcolor=C["accent"], focuscolor=C["accent"],
                 padding=(px(16), px(7)))
    st.map("Accent.TButton", background=[("disabled", "#A9C6F5"), ("pressed", C["accent_dark"]), ("active", "#1F7BFF")],
           bordercolor=[("disabled", "#A9C6F5"), ("active", "#1F7BFF")], foreground=[("disabled", "#F3F7FF")],
           lightcolor=[("active", "#1F7BFF")], darkcolor=[("active", "#1F7BFF")])
    # Nút "nhẹ": không viền (⋯, ⓘ, Chọn ▾...)
    for name, base in (("Ghost.TButton", bg), ("CardGhost.TButton", sf)):
        st.configure(name, padding=(px(8), px(5)), background=base, bordercolor=base, lightcolor=base,
                     darkcolor=base, focuscolor=base, foreground=C["text"])
        st.map(name, background=[("pressed", C["accent_soft"]), ("active", "#E9EEF6")],
               bordercolor=[("active", "#E9EEF6")], lightcolor=[("active", "#E9EEF6")],
               darkcolor=[("active", "#E9EEF6")], foreground=[("active", C["accent_dark"])])
    # Nút cần chú ý (Ghép Zalo khi còn khách cần xác nhận)
    st.configure("Attention.TButton", foreground=C["warn"], background=C["warn_soft"], bordercolor="#F2C98A",
                 lightcolor=C["warn_soft"], darkcolor=C["warn_soft"], font=font(10, "bold"))
    st.map("Attention.TButton", background=[("pressed", "#FFE7BF"), ("active", "#FFEBCB")],
           bordercolor=[("active", C["warn"])])
    st.configure("Pro.TButton", font=font(9, "bold"), foreground=C["gold"], background=C["gold_soft"],
                 bordercolor=C["gold_line"], lightcolor=C["gold_soft"], darkcolor=C["gold_soft"],
                 padding=(px(12), px(4)))
    st.map("Pro.TButton", background=[("pressed", "#FFE49A"), ("active", "#FFEBB5")],
           bordercolor=[("active", "#D9A21B")])
    st.configure("Info.TButton", font=font(10, "bold"), foreground=C["accent_dark"], bordercolor="#B9D3FB")
    st.map("Info.TButton", background=[("pressed", C["accent_soft"]), ("active", "#EEF5FF")],
           bordercolor=[("active", C["accent"])])
    # Thẻ làm việc: dùng thanh thẻ riêng (TabBar) -> ẩn đầu thẻ của Notebook
    st.configure("Bare.TNotebook", background=bg, borderwidth=0, tabmargins=0, padding=0)
    st.layout("Bare.TNotebook.Tab", [])
    st.configure("TNotebook", background=bg, borderwidth=0)
    st.configure("TNotebook.Tab", padding=(px(14), px(6)), background="#E6EBF2", bordercolor=bd)
    st.map("TNotebook.Tab", background=[("selected", sf)], foreground=[("selected", C["accent_dark"])])
    # Bảng
    st.configure("Treeview", rowheight=px(30), background=sf, fieldbackground=sf, bordercolor=bd,
                 borderwidth=0, font=font(10))
    st.configure("Treeview.Heading", font=font(9, "bold"), background="#F1F4F9", foreground="#4A5566",
                 relief="flat", borderwidth=0, bordercolor=bd, padding=(px(6), px(7)))
    st.map("Treeview.Heading", background=[("active", "#E6ECF5")])
    st.map("Treeview", background=[("selected", "#DCE9FF")], foreground=[("selected", C["text"])])
    st.configure("TCombobox", padding=px(4), arrowsize=px(14), bordercolor=C["border_strong"],
                 fieldbackground=sf, background=sf, lightcolor=sf, darkcolor=sf)
    st.map("TCombobox", bordercolor=[("focus", C["accent"]), ("active", C["accent"])],
           fieldbackground=[("readonly", sf)], selectbackground=[("readonly", sf)],
           selectforeground=[("readonly", C["text"])])
    st.configure("TEntry", padding=px(5), bordercolor=C["border_strong"], fieldbackground=sf,
                 lightcolor=sf, darkcolor=sf)
    st.map("TEntry", bordercolor=[("focus", C["accent"])], lightcolor=[("focus", C["accent"])])
    st.configure("TCheckbutton", padding=(px(2), px(3)), background=bg)
    st.configure("Card.TCheckbutton", background=sf)
    st.map("TCheckbutton", background=[("active", bg)])
    st.map("Card.TCheckbutton", background=[("active", sf)])
    st.configure("TRadiobutton", background=bg)
    st.configure("TSpinbox", padding=px(3), bordercolor=C["border_strong"], fieldbackground=sf)
    st.configure("TScrollbar", background="#E3E8EF", bordercolor=C["subtle"], troughcolor=C["subtle"],
                 arrowcolor=C["muted"], lightcolor="#E3E8EF", darkcolor="#E3E8EF", gripcount=0)
    st.map("TScrollbar", background=[("active", "#CBD3DE")])
    st.configure("TPanedwindow", background=bg)
    st.configure("Sash", sashthickness=px(8), background=bg, gripcount=0)
    st.configure("Horizontal.TProgressbar", background=C["accent"], troughcolor="#E6EBF2",
                 bordercolor="#E6EBF2", lightcolor=C["accent"], darkcolor=C["accent"])
    st.configure("TLabelframe", background=bg, bordercolor=bd)
    st.configure("TLabelframe.Label", background=bg, foreground=C["muted"], font=font(9, "bold"))
    root.configure(background=bg)
    root.option_add("*Toplevel.background", bg)  # cửa sổ phụ cùng nền
    root.option_add("*Menu.font", font(10))
    root.option_add("*Menu.activeBackground", C["accent_soft"])
    root.option_add("*Menu.activeForeground", C["text"])
    root.option_add("*TCombobox*Listbox.font", font(10))
    root.option_add("*TCombobox*Listbox.selectBackground", C["accent_soft"])
    root.option_add("*TCombobox*Listbox.selectForeground", C["text"])
    apply_glass(root, st)
    return st


# ================= v1.14: "KÍNH MỀM" — bo góc, bóng đổ mềm, nút viên thuốc =================
def _img_element(st, name, imgs, border, sticky="nsew", size=None):
    """imgs: {"": normal, "active": ..., "pressed": ..., "disabled": ..., "focus": ...}
    v1.14.1: ảnh có PHẦN GIỮA LỚN (ít lần dán lặp khi kéo giãn -> vẽ lại nhanh); size=(rộng, cao) tối thiểu
    khai báo riêng để phần tử không bị to theo ảnh."""
    spec = [imgs[""]]
    for state in ("disabled", "pressed", "focus", "active"):
        if state in imgs:
            spec.append((state, imgs[state]))
    try:
        extra = {"width": size[0], "height": size[1]} if size else {}
        st.element_create(name, "image", spec[0], *spec[1:], border=border, padding=0, sticky=sticky, **extra)
    except tk.TclError:
        pass  # đã tạo


BUTTON_KINDS = {
    #          fill,        top(gloss),  border,     hover_fill, hover_border, press_fill, fg,            font_bold
    "sec":    ("#FFFFFF", None,      "#D5DCE8", "#F3F7FF", "#A9C8FF", "#E6F0FF", "text", False),
    "accent": ("#0A6CFF", "#4A93FF", None,      "#1E7BFF", None,      "#0052CC", "#FFFFFF", True),
    "ghost":  (None,      None,      None,      "#E6ECF7", None,      "#DCE6F8", "text", False),
    "attn":   ("#FFF3DF", None,      "#F3CF95", "#FFEBCB", "#E2A54B", "#FFE2B0", "warn", True),
    "pro":    ("#FFF3D1", "#FFF9E6", "#EFC655", "#FFEDB8", "#D9A21B", "#FFE49A", "gold", True),
    "info":   ("#FFFFFF", None,      "#BCD4FB", "#EEF5FF", "#0A6CFF", "#E6F0FF", "accent_dark", True),
}


def make_button_style(st, style, kind, bg, master):
    """Tạo style nút bo tròn `style` (vd 'Accent.TButton') trộn sẵn với màu nền `bg` phía sau."""
    import kinh
    fill, top, border, hfill, hborder, pfill, fg, bold = BUTTON_KINDS[kind]
    r = px(9)
    w, h = 2 * r + 160, 2 * r + 6  # phần giữa rộng 160 điểm ảnh: nút dài cũng chỉ dán lặp vài lần
    base_fill = fill or bg
    imgs = {
        "": kinh.rrect(w, h, r, base_fill, bg, border=border, top=top, master=master),
        "active": kinh.rrect(w, h, r, hfill, bg, border=hborder or border,
                             top=(top and kinh.color_at(top, "#FFFFFF", 0.15)), master=master),
        "pressed": kinh.rrect(w, h, r, pfill, bg, border=hborder or border, master=master),
        "disabled": kinh.rrect(w, h, r, "#EEF1F6" if kind != "accent" else "#AFC9F5", bg,
                               border=None if kind in ("accent", "ghost") else "#E1E6EE", master=master),
    }
    el = style.replace(".", "_") + ".bg"
    _img_element(st, el, imgs, border=r + 1, size=(2 * r + 4, h))
    st.layout(style, [(el, {"sticky": "nsew", "children": [("Button.padding", {"sticky": "nsew", "children": [
        ("Button.label", {"sticky": "nsew"})]})]})])
    fgc = C.get(fg, fg)
    st.configure(style, foreground=fgc, background=bg, padding=(px(14), px(6)),
                 font=font(10, "bold") if bold else font(10), anchor="center")
    st.map(style, foreground=[("disabled", "#FFFFFF" if kind == "accent" else "#A0A8B4"),
                              ("active", C["accent_dark"] if kind in ("ghost", "sec") else fgc)],
           background=[("active", bg), ("pressed", bg)])


def apply_glass(root, st):
    import kinh
    kinh._CACHE.clear()  # ảnh của cửa sổ gốc cũ (nếu có) không dùng lại được
    _ICON_CACHE.clear()
    _SPRITES.clear()
    m = root
    bg, sf = C["bg"], C["surface"]
    # thẻ kính: trắng, bo 14, viền sáng, bóng đổ mềm phía dưới
    r, sh, dy = px(14), px(10), px(3)
    n = 2 * (r + sh) + 240  # phần giữa 240 điểm ảnh (trước là 4 -> chậm 10 lần khi vẽ lại)
    card_img = kinh.rrect(n, n + dy, r, sf, bg, border=C["border"], shadow=sh, shadow_dy=dy, shadow_alpha=0.09,
                          glow="#FFFFFF", master=m)
    _img_element(st, "Glass.card", {"": card_img}, border=(r + sh, r + sh - dy, r + sh, r + sh + dy),
                 size=(2 * (r + sh) + 2, 2 * (r + sh) + 2))
    st.layout("Glass.TFrame", [("Glass.card", {"sticky": "nsew"})])
    st.configure("Glass.TFrame", background=bg)
    UI["card_pad"] = (sh, sh - dy, sh, sh + dy)
    # ô phụ trong thẻ (màu nhạt, bo 10) — dùng cho các ô "bước" ở màn hình chào
    t = px(10)
    tile = kinh.rrect(2 * t + 200, 2 * t + 200, t, C["subtle"], sf, border="#E8ECF5", master=m)
    _img_element(st, "Tile.card", {"": tile}, border=t + 1, size=(2 * t + 4, 2 * t + 4))
    st.layout("Tile.TFrame", [("Tile.card", {"sticky": "nsew"})])
    st.configure("Tile.TFrame", background=sf)
    st.configure("Tile.TLabel", background=C["subtle"])
    st.configure("TileMuted.TLabel", background=C["subtle"], foreground=C["muted"])
    st.configure("TileTitle.TLabel", background=C["subtle"], font=font(10, "bold"))
    # nút: mặc định đặt trên thẻ trắng; bản "Bg." đặt trực tiếp trên nền
    for style, kind, on in (("TButton", "sec", sf), ("Accent.TButton", "accent", sf), ("CardGhost.TButton", "ghost", sf),
                            ("Ghost.TButton", "ghost", bg), ("Attention.TButton", "attn", sf),
                            ("Pro.TButton", "pro", sf), ("Info.TButton", "info", sf),
                            ("Tile.TButton", "sec", C["subtle"]), ("TileAccent.TButton", "accent", C["subtle"]),
                            ("Head.TButton", "ghost", C["head_r"]), ("HeadPro.TButton", "pro", C["head_r"])):
        make_button_style(st, style, kind, on, m)
    st.configure("Accent.TButton", padding=(px(18), px(7)))
    make_button_style(st, "Small.TButton", "sec", sf, m)
    st.configure("Small.TButton", padding=(px(10), px(5)))
    st.configure("TileAccent.TButton", padding=(px(16), px(6)))
    # ô nhập / ô chọn bo góc 8
    fr = px(8)
    fw, fh = 2 * fr + 240, 2 * fr + 6
    for prefix, on in (("Round", sf), ("BgRound", bg)):
        field = {"": kinh.rrect(fw, fh, fr, sf, on, border=C["border_strong"], master=m),
                 "focus": kinh.rrect(fw, fh, fr, sf, on, border=C["accent"], bw=1.6, master=m),
                 "disabled": kinh.rrect(fw, fh, fr, C["subtle"], on, border=C["border"], master=m)}
        _img_element(st, prefix + ".field", field, border=fr, size=(2 * fr + 4, fh))
    for name, prefix in (("TEntry", "Round"), ("Bg.TEntry", "BgRound")):
        st.layout(name, [(prefix + ".field", {"sticky": "nsew", "children": [("Entry.padding", {"sticky": "nsew", "children": [
            ("Entry.textarea", {"sticky": "nsew"})]})]})])
        st.configure(name, padding=(px(8), px(5)), fieldbackground=sf, background=sf)
    st.layout("TCombobox", [("Round.field", {"sticky": "nsew", "children": [
        ("Combobox.downarrow", {"side": "right", "sticky": "ns"}),
        ("Combobox.padding", {"expand": "1", "sticky": "nsew", "children": [("Combobox.textarea", {"sticky": "nsew"})]})]})])
    st.configure("TCombobox", padding=(px(8), px(4)), arrowsize=px(12), arrowcolor=C["muted"], background=sf,
                 lightcolor=sf, darkcolor=sf, bordercolor=sf, relief="flat", fieldbackground=sf)
    st.map("TCombobox", background=[("active", sf), ("pressed", sf)], arrowcolor=[("active", C["accent"])])
    st.configure("TSpinbox", padding=(px(6), px(3)), arrowcolor=C["muted"], background=sf, lightcolor=sf, darkcolor=sf,
                 bordercolor=C["border_strong"], fieldbackground=sf, arrowsize=px(10))
    # thanh cuộn mảnh, con trượt bo tròn
    tr = px(4)
    for orient, w_, h_ in (("Vertical", 2 * tr + 2, 4 * tr + 160), ("Horizontal", 4 * tr + 160, 2 * tr + 2)):
        th = {"": kinh.rrect(w_, h_, tr, "#D6DCE7", sf, master=m),
              "active": kinh.rrect(w_, h_, tr, "#A9B4C6", sf, master=m),
              "pressed": kinh.rrect(w_, h_, tr, "#93A0B5", sf, master=m)}
        _img_element(st, orient + ".rthumb", th, border=tr,
                     size=(2 * tr + 2, 4 * tr) if orient == "Vertical" else (4 * tr, 2 * tr + 2))
        st.layout(orient + ".TScrollbar", [(orient + ".Scrollbar.trough", {"sticky": "nsew", "children": [
            (orient + ".rthumb", {"expand": "1", "sticky": "nsew"})]})])
        st.configure(orient + ".TScrollbar", troughcolor=sf, background=sf, bordercolor=sf, lightcolor=sf,
                     darkcolor=sf, width=px(10), arrowsize=0)
    # bảng: tiêu đề phẳng, không viền
    st.configure("Treeview", rowheight=px(32), font=font(10))
    st.configure("Treeview.Heading", background="#F3F5FA", foreground="#55607A", font=font(9, "bold"),
                 padding=(px(8), px(8)))
    st.map("Treeview", background=[("selected", "#E1ECFF")])
    st.configure("Horizontal.TProgressbar", thickness=px(8))
    # thanh thông báo bo góc: "Note" (có bản mới, vàng nhạt) / "Alert" (bắt buộc cập nhật, đỏ nhạt)
    nr = px(12)
    for name, fill, line, fg in (("Note", "#FFF6D8", "#F1D88A", "#7A5A00"), ("Alert", "#FDECEA", "#F2B5AE", "#B42318")):
        img = kinh.rrect(2 * nr + 300, 2 * nr + 30, nr, fill, bg, border=line, master=m)
        _img_element(st, name + ".card", {"": img}, border=nr + 1, size=(2 * nr + 4, 2 * nr + 4))
        st.layout(name + ".TFrame", [(name + ".card", {"sticky": "nsew"})])
        st.configure(name + ".TFrame", background=bg)
        st.configure(name + ".TLabel", background=fill, foreground=fg, font=font(10, "bold"))
        make_button_style(st, name + "Accent.TButton", "accent", fill, m)
        make_button_style(st, name + "Btn.TButton", "sec", fill, m)
        make_button_style(st, name + "Ghost.TButton", "ghost", fill, m)
    st.configure("Bare.TNotebook", bordercolor=bg, lightcolor=bg, darkcolor=bg, background=bg)
    st.layout("Bare.TNotebook", [("Notebook.client", {"sticky": "nsew"})])


def card(master, pad=12, **kw):
    """v1.14: thẻ kính bo góc có bóng đổ mềm. Trả về (khung ngoài, khung trong để đặt nội dung)."""
    l, t, r, b = UI.get("card_pad", (0, 0, 0, 0))
    p = px(pad)
    outer = ttk.Frame(master, style="Glass.TFrame", padding=(l + p, t + p, r + p, b + p))
    inner = ttk.Frame(outer, style="Card.TFrame")
    inner.pack(fill="both", expand=True)
    return outer, inner


def tile(master, pad=12):
    """Ô phụ bo góc màu nhạt đặt trong thẻ trắng."""
    outer = ttk.Frame(master, style="Tile.TFrame", padding=px(pad))
    return outer


def hsep(master, color=None):
    tk.Frame(master, height=1, bg=color or C["border"]).pack(fill="x")


def add_placeholder(entry, text):
    """Chữ gợi ý mờ trong ô nhập (không ghi vào biến của ô)."""
    lab = tk.Label(entry, text=text, fg="#9AA3AF", bg=C["surface"], font=font(10), cursor="xterm")

    def update(*_):
        if entry.get() or entry.focus_get() is entry:
            lab.place_forget()
        else:
            lab.place(x=px(7), rely=0.5, anchor="w")
    lab.bind("<Button-1>", lambda e: entry.focus_set())
    entry.bind("<FocusIn>", update, add="+")
    entry.bind("<FocusOut>", update, add="+")
    entry.bind("<KeyRelease>", update, add="+")
    entry.after(50, update)
    entry._placeholder_update = update
    return lab


def dialog_head(win, title, subtitle=None, icon=None):
    """Đầu cửa sổ phụ: nền trắng, tiêu đề đậm, dòng phụ mờ."""
    head = tk.Frame(win, bg=C["surface"])
    head.pack(fill="x")
    hin = tk.Frame(head, bg=C["surface"])
    hin.pack(fill="x", padx=px(20), pady=px(14))
    tk.Label(hin, text=(icon + "  " if icon else "") + title, bg=C["surface"], fg=C["text"],
             font=font(13, "bold")).pack(anchor="w")
    sub = None
    if subtitle is not None:
        sub = tk.Label(hin, text=subtitle, bg=C["surface"], fg=C["muted"], font=font(10), justify="left")
        sub.pack(anchor="w", pady=(px(2), 0))
    hsep(win)
    return hin, sub


def dialog_foot(win):
    """Thanh nút dưới cùng của cửa sổ phụ (nền trắng, vạch mảnh phía trên)."""
    bottom = tk.Frame(win, bg=C["surface"])
    bottom.pack(side="bottom", fill="x")
    tk.Frame(bottom, height=1, bg=C["border"]).pack(fill="x")
    bar = tk.Frame(bottom, bg=C["surface"])
    bar.pack(fill="x", padx=px(20), pady=px(10))
    return bar


# ================= v1.15: BỘ BIỂU TƯỢNG NÉT MẢNH (thay emoji) =================
ICON_DIR = os.path.join(BASE_DIR, "bieu_tuong")
_ICON_CACHE, _SPRITES = {}, {}
TONE_FILE = {"": "xam", "_w": "trang", "_a": "xanh", "_g": "vang", "_o": "cam"}
EMOJI_ICON = [("⚙", "sliders"), ("🔗", "link"), ("ⓘ", "help"), ("ℹ", "help"), ("⭐", "star"), ("💾", "save"),
              ("🔄", "refresh"), ("📤", "export"), ("📋", "copy"), ("✉", "mail"), ("🔑", "lock"), ("📂", "folder"),
              ("📁", "folder"), ("⬇", "download"), ("📎", "file"), ("📄", "file"), ("↺", "refresh"), ("✕", "close"),
              ("✖", "close"), ("✓", "check"), ("✔", "check"), ("■", "stop"), ("⏹", "stop"), ("←", "arrow_left"),
              ("{ }", "braces"), ("🔒", "lock"), ("🗑", "close"), ("✏", "braces"), ("➕", "plus"), ("+", "plus"),
              ("👤", "user"), ("👥", "users"), ("🤝", "friends"), ("📝", "file"), ("🔎", "search"), ("🔍", "search"),
              ("🖼", "image"), ("⚠", "warn")]
TEXT_ICON = {"Chọn file…": "file", "Đổi file…": "file", "Chọn thư mục…": "folder", "⋯": "more", "–": "minus",
             "Xem có gì mới": "eye", "Đóng": None, "Xong": "check"}


def ico(name, tone="", size=16):
    """Ảnh biểu tượng `name` (cắt từ ảnh ghép bieu_tuong/<màu>_<cỡ>.png), cỡ gần nhất với px(size)."""
    if not name:
        return None
    want = px(size)
    s = min((16, 20, 24, 32), key=lambda v: (abs(v - want), v))
    key = (name, tone, s)
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]
    try:
        names = _SPRITES.get("names")
        if names is None:
            with open(os.path.join(ICON_DIR, "danh_sach.txt"), encoding="utf-8") as f:
                names = _SPRITES["names"] = [l.strip() for l in f if l.strip()]
        sk = (tone, s)
        if sk not in _SPRITES:
            _SPRITES[sk] = tk.PhotoImage(file=os.path.join(ICON_DIR, f"{TONE_FILE[tone]}_{s}.png"))
        k = names.index(name)
        img = tk.PhotoImage(width=s, height=s)
        img.tk.call(img, "copy", _SPRITES[sk], "-from", k * s, 0, k * s + s, s, "-to", 0, 0)
    except Exception:
        img = None  # thiếu file -> giữ chữ như cũ
    _ICON_CACHE[key] = img
    return img


def _split_icon(text):
    """'⚙  Cột dữ liệu  ▸' -> ('sliders', 'Cột dữ liệu  ▸', trái); 'Gửi  →' -> ('arrow_right', 'Gửi', phải)."""
    t = (text or "").strip()
    if t in TEXT_ICON:
        return TEXT_ICON[t], ("" if TEXT_ICON[t] in ("more", "minus") else t), "left"
    for em, name in EMOJI_ICON:
        if t.startswith(em) and (len(t) == len(em) or not t[len(em)].isalnum() or em in ("{ }",)):
            return name, t[len(em):].strip(), "left"
    if t.endswith("→"):
        return "arrow_right", t[:-1].strip(), "right"
    return None, text, "left"


def _tone_for(style):
    style = style or ""
    if "Accent" in style:
        return "_w"
    if "Attention" in style:
        return "_o"
    if "Pro" in style:
        return "_g"
    return ""


def iconize_widget(w):
    """Thay emoji ở đầu chữ của nút / nhãn ttk bằng biểu tượng nét mảnh (gọi lại được nhiều lần)."""
    try:
        if not isinstance(w, (ttk.Button, ttk.Label, ttk.Checkbutton)) or isinstance(w, ttk.Checkbutton):
            return
        text = str(w.cget("text"))
        name, rest, side = _split_icon(text)
        if not name:
            return
        img = ico(name, _tone_for(str(w.cget("style"))), 16)
        if img is None:
            return
        w._icon_img = img
        w.configure(image=img, text=(" " + rest) if (rest and side == "left") else ((rest + " ") if rest else ""),
                    compound=side if rest else "image")
    except tk.TclError:
        pass


def icon_tile(name, d=44, bg=None, fill=None, tone="_a"):
    """Ô vuông bo tròn màu nhạt có biểu tượng ở giữa (dùng cho ô 'File Excel', 'Thư mục PDF')."""
    import kinh
    bg, fill = bg or C["surface"], fill or C["accent_soft"]
    key = ("tile", name, d, bg, fill, tone)
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]
    size = px(d)
    base = kinh.rrect(size, size, size * 0.3, fill, bg)
    img = tk.PhotoImage(width=size, height=size)
    img.tk.call(img, "copy", base)
    ic = ico(name, tone, 24)
    if ic is not None:
        off = (size - ic.width()) // 2
        img.tk.call(img, "copy", ic, "-to", off, off)  # mặc định trộn theo độ trong suốt (overlay)
    _ICON_CACHE[key] = img
    return img


def app_logo(target):
    """Biểu tượng ứng dụng (icon.png 256 px) thu nhỏ về khoảng `target` px."""
    key = ("logo", target, lic.is_pro())
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]
    try:
        full = tk.PhotoImage(file=os.path.join(BASE_DIR, "icon_pro.png" if lic.is_pro() else "icon.png"))
        img = full.subsample(max(1, round(full.width() / max(16, px(target)))))
    except Exception:
        img = None
    _ICON_CACHE[key] = img
    return img


def iconize(root):
    for child in root.winfo_children():
        iconize_widget(child)
        iconize(child)


def iconize_menu(menu):
    try:
        end = menu.index("end")
    except tk.TclError:
        return
    if end is None:
        return
    menu._icons = getattr(menu, "_icons", [])
    for i in range(end + 1):
        if menu.type(i) in ("separator", "tearoff"):
            continue
        label = menu.entrycget(i, "label")
        name, rest, _ = _split_icon(label)
        if name and name not in ("more", "minus"):
            img = ico(name, "", 16)
            if img is not None:
                menu._icons.append(img)
                menu.entryconfigure(i, label="  " + rest, image=img, compound="left")
        sub = menu.entrycget(i, "menu") if menu.type(i) == "cascade" else ""
        if sub:
            iconize_menu(menu.nametowidget(sub))


def popup_below(widget, menu):
    iconize_menu(menu)
    menu.tk_popup(widget.winfo_rootx(), widget.winfo_rooty() + widget.winfo_height())


class Chip(tk.Label):
    """Nút tròn dạng viên thuốc bấm được để lọc nhanh: 'Sẵn sàng 8', 'Cần xử lý 3'..."""
    TONES = {"neutral": ("#EDF0F6", "#4A5566"), "ok": (C["ok_soft"], C["ok"]),
             "warn": (C["warn_soft"], C["warn"]), "err": (C["err_soft"], C["err"]),
             "accent": (C["accent_soft"], C["accent_dark"])}

    def __init__(self, master, tone="neutral", command=None, bg=None):
        self._bg = bg or C["surface"]
        super().__init__(master, bd=0, padx=0, pady=0, cursor="hand2", compound="center", bg=self._bg,
                         font=font(9, "bold"), highlightthickness=0)
        self.tone, self.command, self.active = tone, command, False
        self.bind("<Button-1>", lambda e: self.command and self.command())
        self.paint()

    def configure(self, cnf=None, **kw):
        r = super().configure(cnf, **kw)
        if "text" in kw and hasattr(self, "tone"):
            self.paint()
        return r
    config = configure

    def paint(self):
        import kinh
        from tkinter import font as tkfont
        soft, strong = self.TONES[self.tone]
        fill, fg = (strong, "#FFFFFF") if self.active else (soft, strong)
        txt = self.cget("text") or " "
        w = tkfont.Font(font=self.cget("font")).measure(txt) + px(24)
        h = px(26)
        self._img = kinh.rrect(w, h, h / 2, fill, self._bg, master=self)
        super().configure(image=self._img, fg=fg, activeforeground=fg)

    def set_active(self, on):
        self.active = on
        self.paint()


class TabBar(tk.Canvas):
    """v1.14: thanh thẻ dạng viên thuốc trượt (kiểu iOS): rãnh xám nhạt, thẻ đang mở là viên trắng nổi."""

    def __init__(self, master, nb, bg=None):
        self._bg = bg or C["bg"]
        super().__init__(master, bg=self._bg, highlightthickness=0, height=px(44), bd=0)
        self.nb, self.items = nb, []
        nb.bind("<<NotebookTabChanged>>", lambda e: self.paint(), add="+")
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", self._motion)
        self.bind("<Leave>", lambda e: self._motion(None))
        self._hover = None

    def add(self, text, badge_var=None):
        name, rest, _ = _split_icon(text)
        lock = rest.endswith("🔒")
        rest = rest.replace("🔒", "").strip()
        self.items.append(rest)
        self.icons = getattr(self, "icons", []) + [(name, lock)]
        self.paint()

    def _cur(self):
        try:
            return self.nb.index(self.nb.select())
        except Exception:
            return 0

    def _layout(self):
        from tkinter import font as tkfont
        f = tkfont.Font(font=font(10, "bold"))
        x, out = px(4), []
        for i, t in enumerate(self.items):
            name, lock = getattr(self, "icons", [(None, False)] * len(self.items))[i]
            w = f.measure(t) + px(32) + (px(22) if name else 0) + (px(20) if lock else 0)
            out.append((x, w))
            x += w + px(2)
        return out, x + px(2)

    def paint(self):
        import kinh
        self.delete("all")
        if not self.items:
            return
        lay, total = self._layout()
        h = px(40)
        self.configure(width=total)
        self._track = kinh.rrect(total, h, h / 2, C["track"], self._bg, master=self)
        self.create_image(0, px(2), image=self._track, anchor="nw")
        cur = self._cur()
        x, w = lay[cur]
        ph = h - px(6)
        self._pill = kinh.rrect(w, ph + px(4), ph / 2, "#FFFFFF", C["track"], border="#E7ECF4", shadow=px(2),
                                shadow_dy=1, shadow_alpha=0.12, master=self)
        self.create_image(x, px(2) + px(1), image=self._pill, anchor="nw")
        from tkinter import font as tkfont
        fnt = tkfont.Font(font=font(10, "bold"))
        for i, (t, (x, w)) in enumerate(zip(self.items, lay)):
            col = C["accent_dark"] if i == cur else (C["text"] if i == self._hover else C["muted"])
            name, lock = self.icons[i] if hasattr(self, "icons") else (None, False)
            cy = px(2) + h / 2
            cx = x + px(16)
            if name:
                img = ico(name, "_a" if i == cur else "", 16)
                if img is not None:
                    self.create_image(cx, cy, image=img, anchor="w")
                    cx += img.width() + px(6)
            self.create_text(cx, cy, text=t, fill=col, font=font(10, "bold"), anchor="w")
            if lock:
                img = ico("lock", "", 16)
                if img is not None:
                    self.create_image(cx + fnt.measure(t) + px(5), cy, image=img, anchor="w")
        self._lay = lay

    def _hit(self, ev):
        for i, (x, w) in enumerate(getattr(self, "_lay", [])):
            if x <= ev.x <= x + w:
                return i
        return None

    def _click(self, ev):
        i = self._hit(ev)
        if i is not None:
            self.nb.select(i)

    def _motion(self, ev):
        i = self._hit(ev) if ev else None
        if i != self._hover:
            self._hover = i
            self.configure(cursor="hand2" if i is not None else "")
            self.paint()


class Stepper(tk.Canvas):
    """① Chọn người nhận —— ② Soạn & gửi (vẽ trên nền `bg`, vòng tròn khử răng cưa)."""

    def __init__(self, master, steps, current=0, bg=None):
        import kinh
        from tkinter import font as tkfont
        bg = bg or C["surface"]
        super().__init__(master, bg=bg, highlightthickness=0, bd=0, height=px(26))
        d = px(22)
        fb, fn = tkfont.Font(font=font(10, "bold")), tkfont.Font(font=font(10))
        self._imgs = []
        x = 0
        for i, txt in enumerate(steps):
            on, done = i == current, i < current
            fill = C["accent"] if (on or done) else "#DCE2EC"
            img = kinh.circle(d, fill, bg, master=self)
            self._imgs.append(img)
            self.create_image(x, px(13), image=img, anchor="w")
            self.create_text(x + d / 2, px(13), text="✓" if done else str(i + 1),
                             fill="#FFFFFF" if (on or done) else C["muted"], font=font(9, "bold"))
            x += d + px(7)
            f = fb if on else fn
            self.create_text(x, px(13), text=txt, anchor="w", fill=C["text"] if on else C["muted"],
                             font=font(10, "bold") if on else font(10))
            x += f.measure(txt) + px(12)
            if i < len(steps) - 1:
                self.create_line(x, px(13), x + px(28), px(13), fill="#C9D2E0", width=max(1, px(1.5)))
                x += px(28) + px(12)
        self.configure(width=x)


# v1.12: gửi kèm PDF và ảnh (ảnh gửi dạng ảnh xem trực tiếp)
ATTACH_FILETYPES = [("PDF và ảnh", "*.pdf *.jpg *.jpeg *.png"), ("PDF", "*.pdf"), ("Ảnh", "*.jpg *.jpeg *.png"),
                    ("Tất cả", "*.*")]


def build_plans(targets, tpl, month, folder, shared_pdfs, has_pdf_col, groups, check_groups, only=None,
                den_ngay="", internal_kw=("xu ly",)):
    """Tính trước cho từng người nhận: nội dung, PDF, kiểm tra nhóm Zalo, lỗi.
    Dùng chung cho Bước 1 (hiện trong bảng), xem trước và Bước 2 (gửi).
    Trả về (plans, các_file_PDF_trong_thư_mục_không_khớp_ai)."""
    extra = {MONTH_FIELD: (month or "").strip(), DATE_FIELD: (den_ngay or "").strip()}
    folder = (folder or "").strip()
    auto_pdf = bool(folder) and not has_pdf_col
    findex = core.index_pdf_folder(folder) if folder else {}  # v1.12: PDF + ảnh
    index = findex if auto_pdf else {}
    missing_shared = [p for p in shared_pdfs if not os.path.isfile(p)]
    group_names = [core.norm_name(g["name"]) for g in groups]
    check_groups = check_groups and bool(group_names)
    ident = lambda t: core.norm_name(t["cust_key"]) if t.get("cust_key") else core.file_key(t["label"] or t["search_name"])
    key_count = Counter(ident(t) for t in targets)
    zalo_count = Counter(core.norm_name(t["search_name"]) for t in targets
                         if t["search_name"] and not t["phone"] and t.get("match", {}).get("status", core.MATCH_NAME)
                         in core.MATCH_OK)
    # PDF: file công nợ -> theo Số Dropbox (hoặc file chọn tay); file thường -> tên Excel / nhóm / SĐT / mã
    pdf_hits, pdf_missing_manual = {}, {}
    if auto_pdf:
        for i, t in enumerate(targets):
            if t.get("pdf_manual"):
                found = [os.path.join(folder, n) for n in t["pdf_manual"] if os.path.isfile(os.path.join(folder, n))]
                pdf_hits[i] = [os.path.abspath(f) for f in found]
                pdf_missing_manual[i] = [n for n in t["pdf_manual"] if not os.path.isfile(os.path.join(folder, n))]
            elif "code_parsed" in t:
                pdf_hits[i] = core.pdf_by_code(t["code_parsed"], index)
            else:
                keys = [t["label"], t.get("excel_name", ""), t["search_name"], t["phone"],
                        core.dropbox_code(t.get("excel_name") or t["label"])]
                pdf_hits[i] = core.match_pdfs(dict.fromkeys(k for k in keys if k), index)
    pdf_users = Counter(f for fs in pdf_hits.values() for f in fs)
    no_pdf_source = not folder and not has_pdf_col and not shared_pdfs
    plans, used = [], set()
    for i, t in enumerate(targets):
        if only is not None and i not in only:
            continue
        ttpl = t.get("tpl_text") or tpl  # v1.11: mẫu tin riêng cho khách (PRO)
        fields = list(dict.fromkeys(core._PLACEHOLDER.findall(ttpl or "")))
        # tin nhắn nói "kèm theo" mà không có nguồn PDF nào -> không gửi (tránh gửi thiếu hóa đơn)
        needs_pdf = bool(re.search(r"kem theo|dinh kem|attached", core.strip_accents(ttpl or "")))
        zf = {ZALO_FIELD: t["search_name"] or t["label"] or t["phone"]} if lic.is_pro() else {}  # {Tên Zalo}: PRO
        row = core.prepare_row(t["row"], {**extra, **zf})
        p = {"t": t, "row": row, "msg": core.render_message(ttpl, row) if ttpl else "", "tpl": ttpl,
             "files": [], "error": "", "zalo": "", "data": "", "warn": ""}
        p["data"] = "; ".join(f"{m}: {core.render_message('{' + m + '}', row)}" for m in fields
                              if m not in (MONTH_FIELD, DATE_FIELD))
        errors = []
        if missing_shared:
            errors.append("Thiếu file PDF chung: " + ", ".join(os.path.basename(m) for m in missing_shared))
        if needs_pdf and no_pdf_source:
            errors.append("Chưa chọn thư mục PDF (tin nhắn ghi 'hóa đơn kèm theo') — bấm 'Chọn thư mục PDF' ở Bước 1")
        if not t["phone"] and not t["search_name"]:
            errors.append(f"Không có SĐT hợp lệ ({t['raw_phone']!r}) và không có tên Zalo")
        if t.get("duplicate"):
            errors.append("Có nhiều nhóm / bạn bè trùng tên này trên Zalo")
        m = t.get("match")
        if m and m.get("warn_name"):
            p["warn"] = m["warn_name"]
        if t["phone"]:
            p["zalo"] = "theo SĐT"
        elif t["search_name"] and t.get("zalo_type", "nhom") == "nhom" and (not m or m["status"] in core.MATCH_OK) \
                and core.is_internal_group(t["search_name"], internal_kw):
            p["zalo"] = "🔒 nhóm nội bộ"
            errors.append("Nhóm nội bộ (có chữ 'Xử lý') — không gửi")
        elif m and m["status"] not in core.MATCH_OK:  # chưa ghép được nhóm Zalo
            if m["status"] == core.MATCH_SUGGEST:
                p["zalo"] = f"⚠ gợi ý: {m['zalo']}"
                errors.append(f"Chờ bạn xác nhận Zalo (gợi ý '{m['zalo']}', {m['note']}) — bấm '🔗 Ghép Zalo'")
            elif m["status"] == core.MATCH_AMBIGUOUS:
                p["zalo"] = "⚠ cần chọn"
                errors.append(f"Chờ bạn chọn nhóm / bạn bè Zalo ({m['note']}) — bấm '🔗 Ghép Zalo'")
            else:
                p["zalo"] = "❌ không thấy"
                errors.append(f"Chưa ghép được nhóm / bạn bè Zalo ({m['note']}) — bấm '🔗 Ghép Zalo'")
        elif t["search_name"] and check_groups:
            c = group_names.count(core.norm_name(t["search_name"]))
            p["zalo"] = (("⚠ " if p["warn"] else "✅ ") + t["search_name"]) if c == 1 else \
                ("❌ không thấy" if c == 0 else "⚠ trùng tên")
            if c == 1 and zalo_count[core.norm_name(t["search_name"])] > 1:
                errors.append(f"Nhiều khách cùng ghép vào nhóm '{t['search_name']}'")
            if c == 0:
                errors.append("Không có nhóm tên này trong danh sách nhóm Zalo")
            elif c > 1 and not t.get("duplicate"):
                errors.append("Có nhiều nhóm / bạn bè trùng tên này trên Zalo")
        elif t["search_name"]:
            p["zalo"] = "tìm khi gửi"
        if ttpl:
            if not extra[MONTH_FIELD] and MONTH_FIELD in fields:
                errors.append("Chưa nhập Tháng")
            if not extra[DATE_FIELD] and DATE_FIELD in fields:
                errors.append("Chưa nhập Đến ngày")
            miss = core.unknown_placeholders(ttpl, list(row.keys()))
            if miss:
                errors.append("Tin nhắn có trường không có trong Excel: " + ", ".join("{" + m + "}" for m in miss))
            empty = core.empty_placeholders(ttpl, row)
            if empty:
                errors.append("Thiếu dữ liệu: " + ", ".join(empty))
        own = []
        if has_pdf_col and t["own_pdf"]:
            own, missing = core.resolve_pdfs(t["own_pdf"], folder, findex)
            if missing:
                errors.append("Thiếu file PDF: " + ", ".join(missing))
        elif auto_pdf and t["kind"] == "Khách hàng":  # nhóm/bạn bè tích trực tiếp: chỉ nhận PDF chung
            own = pdf_hits.get(i, [])
            if pdf_missing_manual.get(i):
                errors.append("Không còn file PDF đã chọn: " + ", ".join(pdf_missing_manual[i])
                              + " — chọn lại ở '🔗 Ghép Zalo'")
            elif not own:
                code = core.code_text(t.get("code_parsed")) if "code_parsed" in t else ""
                errors.append((f"Không tìm thấy file PDF có mã {code}" if code else
                               "Không tìm thấy file PDF trùng tên / mã") + " — chọn tay ở '🔗 Ghép Zalo'")
            elif key_count[ident(t)] > 1:
                errors.append("Có nhiều người nhận trùng tên / mã, không biết PDF của ai")
            elif any(pdf_users[f] > 1 for f in own):
                shared = [os.path.basename(f) for f in own if pdf_users[f] > 1]
                errors.append("File PDF khớp nhiều khách: " + ", ".join(shared))
        used.update(own)
        p["files"] = list(shared_pdfs) + own
        p["error"] = "; ".join(errors)
        plans.append(p)
    unmatched = [os.path.basename(f) for f in index if f not in used] if only is None else []
    return plans, unmatched


def show_preview(widget, template, row):
    """Hiện tin nhắn trong ô xem trước, tô ĐỎ các chữ thay đổi theo khách (tháng, số tiền...)."""
    widget.config(state="normal")
    widget.delete("1.0", "end")
    widget.tag_configure("var", foreground="#D0021B", font=font(10, "bold"))
    widget.tag_configure("missing", foreground="#ffffff", background="#d0021b")
    for text, kind in core.render_segments(template or "", row):
        widget.insert("end", text if text or kind != "missing" else "[TRỐNG]", kind or ())
    widget.config(state="disabled")


class CheckTable(ttk.Frame):
    """Bảng có cột tích chọn ☐/☑, ô lọc, nút chọn tất cả / bỏ chọn."""

    def __init__(self, master, on_change, on_select=None, multi=False, toolbar=True):
        super().__init__(master, style="Card.TFrame")
        self.multi = multi  # v1.12: giữ Ctrl / Shift để chọn nhiều dòng (đặt lại nhiều khách)
        self.on_change = on_change
        self.on_select = on_select
        self.columns, self.rows, self.checked = [], [], set()
        self.order = None        # v1.7: thứ tự hiển thị (danh sách chỉ số dòng); None = như dữ liệu gốc
        self.row_filter = None   # v1.7: hàm lọc thêm (chỉ số dòng -> True/False)
        self.is_locked = None    # v1.11: dòng không cho tích (vd nhóm nội bộ "Xử lý")
        self.filter_var = tk.StringVar()
        self.filter_var.trace_add("write", lambda *_: self.refresh())
        if toolbar:  # v1.13: ô tìm + nút "Chọn ▾" (thẻ Khách hàng tự đặt thanh công cụ riêng)
            bar = ttk.Frame(self, style="Card.TFrame")
            bar.pack(fill="x", pady=(0, px(8)))
            self.search_entry(bar).pack(side="left")
            self.select_button(bar).pack(side="left", padx=px(6))

        box = ttk.Frame(self, style="Card.TFrame")
        box.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(box, show="headings", selectmode="extended" if multi else "browse")
        self.tree.tag_configure("odd", background=C["subtle"])
        self.tree.tag_configure("locked", foreground="#9AA3AF")
        ysb = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        xsb = ttk.Scrollbar(box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ysb.set, xscrollcommand=xsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ysb.grid(row=0, column=1, sticky="ns")
        xsb.grid(row=1, column=0, sticky="ew")
        box.rowconfigure(0, weight=1)
        box.columnconfigure(0, weight=1)
        self.tree.bind("<Button-1>", self._on_click)
        self.tree.bind("<space>", lambda e: self.tree.focus() and self.toggle(self.tree.focus()))

    def search_entry(self, master, width=28):
        e = ttk.Entry(master, textvariable=self.filter_var, width=width)
        add_placeholder(e, "🔍  Tìm nhanh…")
        return e

    def select_button(self, master, style="TButton"):
        b = ttk.Button(master, text="Chọn  ▾", style=style)
        m = tk.Menu(b, tearoff=0)
        m.add_command(label="☑  Chọn tất cả (đang hiển thị)", command=lambda: self.set_visible(True))
        m.add_command(label="☐  Bỏ chọn tất cả", command=self.clear)
        b.configure(command=lambda: popup_below(b, m))
        return b

    def set_data(self, columns, rows, keep_checked=False, widths=None):
        same_cols = list(columns) == self.columns
        self.columns, self.rows = list(columns), [list(r) for r in rows]
        if not keep_checked:
            self.checked.clear()
        self.checked &= set(range(len(self.rows)))
        sel = self.tree.selection()
        if not same_cols:
            self.tree["columns"] = ["_chk"] + self.columns
            self.tree.heading("_chk", text="✓")
            self.tree.column("_chk", width=px(44), anchor="center", stretch=False)
            for c in self.columns:
                self.tree.heading(c, text=c, anchor="w")
                self.tree.column(c, width=px((widths or {}).get(c, 160)), anchor="w")
        self.refresh()
        sel = [i for i in sel if self.tree.exists(i)]
        if sel:
            self.tree.selection_set(sel)

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        q = core.strip_accents(self.filter_var.get())
        order = self.order if self.order is not None else range(len(self.rows))
        n = 0
        for idx in order:
            if idx >= len(self.rows):
                continue
            values = self.rows[idx]
            if self.row_filter and not self.row_filter(idx):
                continue
            if q and q not in core.strip_accents(" ".join(map(str, values))):
                continue
            mark = CHECK if idx in self.checked else UNCHECK
            tags = ("odd",) if n % 2 else ()
            if self.is_locked and self.is_locked(idx):
                tags += ("locked",)
            self.tree.insert("", "end", iid=str(idx), values=[mark] + values, tags=tags)
            n += 1
        self.on_change()

    def toggle(self, iid):
        idx = int(iid)
        if self.is_locked and self.is_locked(idx) and idx not in self.checked:
            return
        if idx in self.checked:
            self.checked.discard(idx)
        else:
            self.checked.add(idx)
        self.tree.set(iid, "_chk", CHECK if idx in self.checked else UNCHECK)
        self.on_change()

    def _on_click(self, event):
        if self.tree.identify_region(event.x, event.y) != "cell":
            return
        iid = self.tree.identify_row(event.y)
        if not iid:
            return
        self.tree.focus(iid)
        # bấm vào cột "Chọn" (hoặc bảng không có xem trước) -> tích/bỏ tích; cột khác -> xem trước
        if self.tree.identify_column(event.x) == "#1" or not self.on_select:
            self.toggle(iid)
        if self.on_select:
            if self.multi and event.state & 0x0005 and self.tree.identify_column(event.x) != "#1":
                return None  # Ctrl / Shift + bấm: để Treeview tự chọn thêm dòng
            self.tree.selection_set(iid)
            self.on_select(int(iid))
            return "break" if self.tree.identify_column(event.x) == "#1" else None

    def set_visible(self, value):
        for iid in self.tree.get_children():
            if value and self.is_locked and self.is_locked(int(iid)):
                continue
            (self.checked.add if value else self.checked.discard)(int(iid))
            self.tree.set(iid, "_chk", CHECK if value else UNCHECK)
        self.on_change()

    def clear(self):
        self.checked.clear()
        self.refresh()


class ZaloListTab(ttk.Frame):
    """v1.8: Thẻ danh sách trên Zalo (nhóm hoặc bạn bè): lấy danh sách, tích chọn, sắp xếp, hiển thị,
    lọc theo chữ cái đầu, menu chuột phải, xuất Excel."""

    def __init__(self, nb, app, kind):
        super().__init__(nb)
        self.app, self.kind, self.cfg = app, kind, LIST_KINDS[kind]
        self.items, self.updated = [], ""
        st = core.load_settings()
        self.sort_var = tk.StringVar(value=st.get(f"{kind}_sort", st.get("group_sort", "") if kind == "nhom" else ""))
        old_show = st.get("group_show", "all") if kind == "nhom" else "all"
        self.show_var = tk.StringVar(value=st.get(f"{kind}_show", old_show))
        self.letter_var = tk.StringVar(value="")

        self.locked = (kind == "ban" and not lic.is_pro())  # thẻ Bạn bè: chỉ bản PRO
        if self.locked:
            self._build_locked()
            return
        outer, inner = card(self, pad=10)
        outer.pack(fill="both", expand=True)
        top = ttk.Frame(inner, style="Card.TFrame")
        top.pack(fill="x")
        self.fetch_btn = ttk.Button(top, text=self.cfg["fetch"], style="Accent.TButton", command=self.start_fetch)
        self.fetch_btn.pack(side="left")
        self.status = ttk.Label(top, text=f"Chưa có danh sách {self.cfg['unit']}", style="CardMuted.TLabel")
        self.status.pack(side="left", padx=px(12))
        self.table = CheckTable(inner, app.update_count, toolbar=False)
        self.menu_btn = ttk.Button(top, text="Sắp xếp · Lọc · Xuất  ▾", command=self.show_menu_at_button)
        self.menu_btn.pack(side="right")
        self.table.select_button(top).pack(side="right", padx=px(6))
        self.table.search_entry(top, width=24).pack(side="right")

        # v1.9: không còn 3 hàng Sắp xếp / Hiển thị / Chữ đầu -> dùng menu chuột phải hoặc nút ▾
        vr = ttk.Frame(inner, style="Card.TFrame")
        vr.pack(fill="x")
        self.view_label = ttk.Label(vr, text="", style="CardTitle.TLabel", foreground=C["accent_dark"])
        self.view_label.pack(side="left")
        self.clear_btn = ttk.Button(vr, text="✕  Bỏ lọc", style="CardGhost.TButton", command=self.clear_view)
        ttk.Label(inner, text=self.cfg["hint"], style="CardMuted.TLabel",
                  wraplength=px(1150)).pack(anchor="w", pady=(px(6), px(8)))
        self.table.pack(fill="both", expand=True)
        self.table.row_filter = self.visible
        if kind == "nhom":
            self.table.is_locked = lambda i: i < len(self.items) and core.is_internal_group(
                self.items[i]["name"], self.app.internal_kw)
        self.menu = self._build_menu()
        iconize_menu(self.menu)
        self.table.tree.bind("<Button-3>", lambda e: self.menu.tk_popup(e.x_root, e.y_root))
        self.update_view_label()

    PRO_SHOWS = ("matched", "unmatched", "checked")

    def _build_locked(self):
        """Bản Standard: thẻ Bạn bè bị khóa, giới thiệu chức năng và nút nâng cấp."""
        self.table = CheckTable(ttk.Frame(self), self.app.update_count)  # bảng ẩn để mã khác dùng chung
        outer, box = card(self, pad=32)
        outer.pack(expand=True)
        ttk.Label(box, text="🔒  Thẻ Bạn bè Zalo chỉ có ở bản PRO", style="CardTitle.TLabel",
                  font=font(14, "bold")).pack(pady=(0, px(12)))
        for line in ("• Lấy danh sách bạn bè từ Zalo, sắp xếp, lọc theo chữ cái đầu, xuất Excel",
                     "• Gửi thông báo chung cho bạn bè (chat riêng)",
                     "• Ghép khách hàng trong Excel với bạn bè Zalo để gửi đề nghị thanh toán kèm PDF",
                     "• Tự phát hiện bạn bè trùng tên để tránh gửi nhầm"):
            ttk.Label(box, text=line, style="Card.TLabel").pack(anchor="w", pady=px(1))
        ttk.Button(box, text="⭐  Nâng cấp PRO", style="Pro.TButton",
                   command=lambda: UpgradeWindow(self.app)).pack(pady=(px(18), 0))
        self.status = ttk.Label(box, text="")
        self.fetch_btn = ttk.Button(box)

    def _build_menu(self):
        pro = lic.is_pro()
        m = tk.Menu(self, tearoff=0)
        ms = tk.Menu(m, tearoff=0)
        for val, txt in self.cfg["sorts"]:
            ms.add_checkbutton(label=txt, variable=self.sort_var, onvalue=val, offvalue="", command=self.apply_view)
        m.add_cascade(label="Sắp xếp (chọn 1)", menu=ms)
        mh = tk.Menu(m, tearoff=0)
        for val, txt in self.cfg["shows"]:
            if val in self.PRO_SHOWS and not pro:
                mh.add_command(label="🔒 " + txt + "  (PRO)", command=self.pro_prompt)
            else:
                mh.add_checkbutton(label=txt, variable=self.show_var, onvalue=val, offvalue="all",
                                   command=self.apply_view)
        m.add_cascade(label="Hiển thị", menu=mh)
        if pro:
            ml = tk.Menu(m, tearoff=0)
            for val, txt in [("", "Tất cả")] + [(l.lower(), l) for l in VN_LETTERS]:
                ml.add_radiobutton(label=txt, variable=self.letter_var, value=val, command=self.apply_view,
                                   columnbreak=(txt in ("K", "S")))
            m.add_cascade(label="Chữ đầu", menu=ml)
        else:
            m.add_command(label="🔒 Chữ đầu  (PRO)", command=self.pro_prompt)
        m.add_separator()
        m.add_command(label="✖ Bỏ sắp xếp & lọc", command=self.clear_view)
        m.add_command(label="📤 Xuất danh sách đang hiển thị ra Excel", command=self.export)
        return m

    def show_menu_at_button(self):
        b = self.menu_btn
        self.menu.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height())

    def pro_prompt(self):
        if messagebox.askyesno("Chức năng PRO", "Chức năng này thuộc bản PRO.\nMở cửa sổ Nâng cấp PRO?"):
            UpgradeWindow(self.app)

    def clear_view(self):
        self.sort_var.set("")
        self.show_var.set("all")
        self.letter_var.set("")
        self.apply_view()

    def update_view_label(self):
        parts = []
        sorts, shows = dict(self.cfg["sorts"]), dict(self.cfg["shows"])
        if self.sort_var.get() in sorts:
            parts.append("Sắp xếp: " + sorts[self.sort_var.get()].split(". ", 1)[-1])
        if self.show_var.get() != "all" and self.show_var.get() in shows:
            parts.append(shows[self.show_var.get()].split(". ", 1)[-1])
        if self.letter_var.get():
            parts.append(f'Chữ đầu "{self.letter_var.get().upper()}"')
        if parts:
            self.view_label.config(text="Đang xem:  " + "  ·  ".join(parts))
            self.clear_btn.pack(side="left", padx=px(8))
        else:
            self.view_label.config(text="")
            self.clear_btn.pack_forget()

    # ----- dữ liệu -----
    @property
    def path(self):
        return datadir.path(self.cfg["file"])

    def load_saved(self):
        if self.locked:
            return
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            self.set_items(data.get("groups" if self.kind == "nhom" else "friends", []), data.get("updated", ""),
                           refresh=False)
        except Exception:
            pass

    def set_items(self, items, updated, refresh=True):
        self.items, self.updated = items, updated
        dup = sum(1 for it in items if int(it.get("same_name", 1)) > 1)
        self.status.config(text=f"{len(items)} {self.cfg['unit']} — cập nhật lúc {updated}"
                                + (f"   ⚠ {dup} tên bị trùng (không gửi được)" if dup else ""))
        self.update_table(keep_checked=False)
        if refresh:
            self.app.refresh_info()

    def rows(self):
        mc = self.app.matched_customers()
        last = core.last_sent_map()
        out = []
        for it in self.items:
            k = core.norm_name(it["name"])
            sent = last.get(k)
            matched = "; ".join(mc.get(k, []))
            when = sent.strftime("%d/%m/%Y %H:%M") if sent else ""
            if self.kind == "nhom":
                if core.is_internal_group(it["name"], self.app.internal_kw):
                    matched = "🔒 Nhóm nội bộ (Xử lý) — không gửi"
                out.append([it["name"], it.get("members", ""), core.dropbox_code(it["name"]), matched, when])
            else:
                same = int(it.get("same_name", 1))
                out.append([it["name"], core.dropbox_code(it["name"]), f"⚠ {same} người" if same > 1 else "",
                            matched, when])
        return out

    def columns(self):
        if self.kind == "nhom":
            return ["Tên nhóm", "Thành viên", "Mã Dropbox", "Khách hàng đã ghép (Excel)", "Gửi gần nhất"]
        return ["Tên bạn bè", "Mã Dropbox", "Trùng tên", "Khách hàng đã ghép (Excel)", "Gửi gần nhất"]

    def update_table(self, keep_checked=True):
        self._rows = self.rows()
        self.table.order = self.order()
        w = {c: 120 for c in self.columns()}
        w.update({self.cfg["name_col"]: 360, "Khách hàng đã ghép (Excel)": 330, "Gửi gần nhất": 130})
        self.table.set_data(self.columns(), self._rows, keep_checked=keep_checked, widths=w)

    def order(self):
        idx = list(range(len(self.items)))
        name = lambda i: self.items[i]["name"]
        mode = self.sort_var.get()
        rows = getattr(self, "_rows", None) or self.rows()
        if mode == "num":
            idx.sort(key=lambda i: (core.leading_number(name(i)) is None, core.leading_number(name(i)) or 0,
                                    core.vn_sort_key(name(i))))
        elif mode == "mem":
            idx.sort(key=lambda i: (-core.member_count(self.items[i].get("members")), core.vn_sort_key(name(i))))
        elif mode == "az":
            idx.sort(key=lambda i: core.vn_sort_key(name(i)))
        elif mode == "za":
            idx.sort(key=lambda i: core.vn_sort_key(name(i)), reverse=True)
        elif mode == "matched":
            idx.sort(key=lambda i: (not rows[i][3], core.vn_sort_key(name(i))))
        elif mode == "recent":
            last = core.last_sent_map()
            idx.sort(key=lambda i: (-(last[core.norm_name(name(i))].timestamp())
                                    if core.norm_name(name(i)) in last else float("inf"), core.vn_sort_key(name(i))))
        return idx

    def visible(self, i):
        if i >= len(self.items):
            return False
        name = self.items[i]["name"]
        show = self.show_var.get()
        if show in self.PRO_SHOWS and not lic.is_pro():
            show = "all"
        rows = getattr(self, "_rows", None)
        matched = bool(rows[i][3]) if rows and i < len(rows) else False
        if show == "num" and core.leading_number(name) is None:
            return False
        if show == "matched" and not matched:
            return False
        if show == "unmatched" and matched:
            return False
        if show == "checked" and i not in self.table.checked:
            return False
        letter = self.letter_var.get() if lic.is_pro() else ""
        if letter and core.first_letter(name) != letter:
            return False
        return True

    def apply_view(self):
        if self.locked:
            return
        core.save_settings(**{f"{self.kind}_sort": self.sort_var.get(), f"{self.kind}_show": self.show_var.get()})
        self.table.order = self.order()
        self.table.refresh()
        self.update_view_label()

    # ----- lấy danh sách từ Zalo -----
    def start_fetch(self):
        if self.app.busy.is_set():
            messagebox.showinfo("Đang bận", "Ứng dụng đang dùng Zalo (lấy danh sách hoặc gửi tin). Hãy đợi xong.")
            return
        self.app.busy.set()
        self.fetch_btn.config(state="disabled")
        self.status.config(text="Đang mở Zalo Web...")
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self):
        q, kind, sender = self.app.q, self.kind, None
        try:
            from zalo_web import ZaloWebSender
            sender = ZaloWebSender(log=lambda m: q.put(("list_status", (kind, m))))
            sender.start()
            sender.wait_for_login()
            items = sender.fetch_groups() if kind == "nhom" else sender.fetch_friends()
            updated = f"{datetime.datetime.now():%d/%m/%Y %H:%M}"
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump({"updated": updated, ("groups" if kind == "nhom" else "friends"): items}, f,
                          ensure_ascii=False, indent=1)
            q.put(("list_done", (kind, items, updated)))
        except Exception as e:
            q.put(("list_error", (kind, (str(e) or type(e).__name__).splitlines()[0])))
        finally:
            try:
                if sender:
                    sender.close()
            except Exception:
                pass
            self.app.busy.clear()

    # ----- xuất Excel -----
    def export(self):
        if not self.items:
            messagebox.showinfo("Chưa có dữ liệu", f"Hãy bấm '{self.cfg['fetch'][2:]}' trước.")
            return
        path = filedialog.asksaveasfilename(
            title=f"Lưu danh sách {self.cfg['unit']} Zalo", defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")],
            initialfile=f"{self.cfg['export']}_{datetime.datetime.now():%Y%m%d_%H%M}.xlsx")
        if not path:
            return
        visible = [int(i) for i in self.table.tree.get_children()]  # đúng thứ tự & bộ lọc đang hiển thị
        rows = self.rows()
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Alignment, Font, PatternFill
            wb = Workbook()
            ws = wb.active
            ws.title = self.cfg["sheet"]
            if self.kind == "nhom":
                ws.append(["STT", "Tên nhóm Zalo", "Số thành viên", "Mã Dropbox", "Có số đầu tên",
                           "Khách hàng đã ghép (Excel)", "Gửi gần nhất"])
                for n, i in enumerate(visible, 1):
                    name, members, code, matched, when = rows[i]
                    ws.append([n, name, core.member_count(members), code or None,
                               "Có" if core.leading_number(name) is not None else "Không", matched or None, when or None])
                widths = (6, 48, 14, 14, 14, 44, 18)
            else:
                ws.append(["STT", "Tên bạn bè Zalo", "Mã Dropbox", "Có số đầu tên", "Số người trùng tên",
                           "Khách hàng đã ghép (Excel)", "Gửi gần nhất"])
                for n, i in enumerate(visible, 1):
                    name, code, _same, matched, when = rows[i]
                    ws.append([n, name, code or None, "Có" if core.leading_number(name) is not None else "Không",
                               int(self.items[i].get("same_name", 1)), matched or None, when or None])
                widths = (6, 40, 14, 14, 18, 44, 18)
            for c in ws[1]:
                c.font = Font(bold=True, color="FFFFFF")
                c.fill = PatternFill("solid", fgColor="0068FF")
                c.alignment = Alignment(horizontal="center", vertical="center")
            for col, w in zip("ABCDEFG", widths):
                ws.column_dimensions[col].width = w
            ws.freeze_panes = "A2"
            ws.auto_filter.ref = ws.dimensions
            wb.save(path)
        except PermissionError:
            messagebox.showerror("Không lưu được", "File đang mở trong Excel. Hãy đóng file rồi thử lại.")
            return
        except Exception as e:
            messagebox.showerror("Lỗi xuất Excel", str(e))
            return
        if messagebox.askyesno("Đã xuất", f"Đã lưu {len(visible)} {self.cfg['unit']} vào:\n{path}\n\nMở file ngay?"):
            try:
                os.startfile(path)  # Windows
            except Exception:
                pass


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(app_title())
        setup_style(self)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{min(px(1280), sw - 20)}x{min(px(800), sh - 80)}+10+5")
        self.minsize(min(px(1000), sw - 40), min(px(620), sh - 80))
        try:  # v1.13: mở phóng to toàn màn hình
            if sys.platform.startswith("win"):
                self.state("zoomed")
            else:
                self.attributes("-zoomed", True)
        except tk.TclError:
            pass
        set_icon(self)
        self.df = None
        self.busy = threading.Event()  # đang dùng Chrome (lấy nhóm / gửi tin)
        self.q = queue.Queue()
        st = core.load_settings()
        self.month = tk.StringVar(value=core.previous_month())          # dùng chung Bước 1 & 2
        self.month.trace_add("write", lambda *_: self.schedule_refresh())
        self.pdf_dir = tk.StringVar(value=st.get("pdf_dir", ""))         # v1.4: chọn ở Bước 1
        self.check_groups = tk.BooleanVar(value=True)
        self.step1_plans = []
        self.buffer = None
        self.gmap = core.GroupMap()  # v1.7: ghi nhớ ghép nhóm
        self.pdfmap = core.PdfMap()  # v1.11: PDF chọn tay theo Mã khách hàng
        self.file_meta = {}
        self.den_ngay = tk.StringVar(value=f"{datetime.date.today():%d/%m/%Y}")
        self.den_ngay.trace_add("write", lambda *_: self.schedule_refresh())
        self.show_zero = tk.BooleanVar(value=False)
        self.internal_kw = [core.strip_accents(k) for k in st.get("internal_keywords", ["xử lý"])]
        self.tstore = core.TemplateStore(DEFAULT_TEMPLATE, "AONE",
                                         builtins={CONG_NO_NAME: CONG_NO_TEMPLATE})  # v1.8 kho mẫu; v1.11 mẫu Công nợ
        self._refresh_job = None
        self._build()
        self._load_saved_groups()
        self.after(150, self._poll)
        # v1.3: tự mở lại file Excel lần trước và tích chọn tất cả
        last = core.load_settings().get("excel_path")
        if last and os.path.isfile(last):
            self.after(200, lambda: self.load_file(last, auto=True))
        self.after(1500, self._mark_started)
        self.after(4000, self._refresh_desktop_icon)
        self.after(3000, lambda: self.check_update(silent=True))

    def _refresh_desktop_icon(self):
        """v1.15 / v1.15.1: biểu tượng ứng dụng mới -> làm mới lối tắt Desktop (chạy nền).
        Chỉ đánh dấu xong khi tạo lối tắt THÀNH CÔNG; lỗi thì lần mở sau thử lại."""
        want = f"{ICON_REV}-{'pro' if lic.is_pro() else 'std'}"
        if not sys.platform.startswith("win") or core.load_settings().get("icon_set") == want:
            return

        def work():
            if update_desktop_icon(lic.is_pro()):
                self.q.put(("icon_ok", want))
        threading.Thread(target=work, daemon=True).start()

    # ================= v1.10: CẬP NHẬT QUA GITHUB =================
    def _mark_started(self):
        """Báo cho trình cập nhật biết bản này đã mở thành công (nếu không, nó sẽ quay về bản cũ)."""
        try:
            with open(datadir.path("khoi_dong_ok.json"), "w", encoding="utf-8") as f:
                json.dump({"version": APP_VERSION, "pid": os.getpid(),
                           "at": f"{datetime.datetime.now():%d/%m/%Y %H:%M:%S}"}, f)
        except Exception:
            pass

    def check_update(self, silent=True, parent=None):
        """silent=True: tự kiểm tra lúc mở (tối đa 1 lần/ngày, lỗi mạng thì im lặng)."""
        today = f"{datetime.date.today():%Y-%m-%d}"
        if silent and core.load_settings().get("last_update_check") == today:
            cached = core.load_settings().get("update_cache")
            if cached:
                self.show_update_bar(cached)
            return

        def work():
            try:
                import updater
                data = updater.check()
                core.save_settings(last_update_check=today, update_cache=data)
                self.q.put(("update", ("", data, silent, parent, None)))
            except Exception as e:
                self.q.put(("update", ("", None, silent, parent, str(e).splitlines()[0] if str(e) else type(e).__name__)))
        threading.Thread(target=work, daemon=True).start()

    def _on_update_result(self, data, silent, parent, err):
        if data:
            self.show_update_bar(data)
            if data.get("required"):
                self.force_update(data)
            elif not silent:
                messagebox.showinfo("Có bản mới", f"Đã có phiên bản v{data['version']}. "
                                    "Bấm 'Cập nhật ngay' ở thanh thông báo phía trên.", parent=parent or self)
        elif not silent:
            if err:
                messagebox.showwarning("Không kiểm tra được", "Không kiểm tra được bản mới (mất mạng hoặc chưa có "
                                       f"bản phát hành).\nChi tiết: {err}", parent=parent or self)
            else:
                messagebox.showinfo("Đã là bản mới nhất", f"Bạn đang dùng bản mới nhất v{APP_VERSION}.",
                                    parent=parent or self)

    def show_update_bar(self, data):
        import updater
        if not data or not updater.is_newer(data.get("version")):
            return
        req = bool(data.get("required"))
        kind = "Alert" if req else "Note"
        try:
            self.update_bar.destroy()
        except Exception:
            pass
        bar = self.update_bar = ttk.Frame(self, style=kind + ".TFrame", padding=(px(16), px(8), px(10), px(8)))
        notes = (data.get("notes") or "").strip().splitlines()
        ttk.Label(bar, style=kind + ".TLabel",
                  text=("⛔  BẮT BUỘC cập nhật" if req else "🔔  Có phiên bản mới") + f" v{data['version']}"
                       + (f"  —  {notes[0].lstrip('•- ')[:70]}" if notes else "")).pack(side="left")
        ttk.Button(bar, text="⬇  Cập nhật ngay", style=kind + "Accent.TButton",
                   command=lambda: self.start_update(data)).pack(side="right")
        ttk.Button(bar, text="Xem có gì mới", style=kind + "Btn.TButton",
                   command=lambda: messagebox.showinfo(f"Có gì mới trong v{data['version']}",
                                                       data.get("notes") or "(không có ghi chú)", parent=self)
                   ).pack(side="right", padx=px(6))
        if not req:
            ttk.Button(bar, text="Để sau", style=kind + "Ghost.TButton", command=bar.pack_forget).pack(side="right")
        iconize(bar)
        bar.pack(fill="x", padx=px(18), pady=(px(10), 0), before=self.tabbar)

    def force_update(self, data):
        if messagebox.askyesno("Bắt buộc cập nhật", f"Bản v{data['version']} là bản BẮT BUỘC (sửa lỗi quan trọng).\n"
                               "Cập nhật ngay bây giờ?\n\n(Chọn 'No' để đóng ứng dụng.)", parent=self):
            self.start_update(data)
        else:
            self.destroy()

    def start_update(self, data):
        if self.busy.is_set():
            messagebox.showinfo("Đang bận", "Ứng dụng đang gửi tin / lấy danh sách. Hãy đợi xong rồi cập nhật.",
                                parent=self)
            return
        UpdateWindow(self, data)

    # ================= BƯỚC 1 =================
    def _build(self):
        # --- v1.14: thanh tiêu đề dạng dải kính chuyển màu (xanh trời -> tím nhạt) ---
        self._build_header()
        self.apply_license_ui()

        # --- Thanh dưới cùng: số đã chọn | Tiếp tục ---
        bottom = tk.Frame(self, bg=C["surface"])
        bottom.pack(side="bottom", fill="x")
        tk.Frame(bottom, height=1, bg=C["border"]).pack(fill="x")
        bin_ = tk.Frame(bottom, bg=C["surface"])
        bin_.pack(fill="x", padx=px(18), pady=px(9))
        self.count_label = tk.Label(bin_, text="Chưa chọn người nhận", bg=C["surface"], fg=C["text"], font=font(10))
        self.count_label.pack(side="left")
        ttk.Button(bin_, text="Tiếp tục: Soạn tin  →", style="Accent.TButton",
                   command=self.open_step2).pack(side="right")

        # --- Thanh thẻ ---
        self.nb = ttk.Notebook(self, style="Bare.TNotebook")
        self.tabbar = TabBar(self, self.nb)
        self.tabbar.pack(anchor="w", padx=px(18), pady=(px(12), 0))
        self.nb.pack(fill="both", expand=True, padx=px(18), pady=(px(6), px(10)))

        # --- Thẻ khách hàng ---
        tab1 = ttk.Frame(self.nb)
        self.nb.add(tab1, text="Khách hàng")
        self.tabbar.add("👤  Khách hàng")

        src = ttk.Frame(tab1)
        src.pack(fill="x")
        src.columnconfigure(0, weight=5, uniform="src")
        src.columnconfigure(1, weight=4, uniform="src")
        # Thẻ nguồn 1: file Excel
        c1, f1 = card(src, pad=10)
        c1.grid(row=0, column=0, sticky="nsew", padx=(0, px(10)))
        self.file_btn = ttk.Button(f1, text="Chọn file…", style="Accent.TButton", command=self.open_file)
        self.file_btn.pack(side="right", padx=(px(8), 0))
        tk.Label(f1, image=icon_tile("file"), bg=C["surface"]).pack(side="left", padx=(0, px(12)))
        t1 = ttk.Frame(f1, style="Card.TFrame")
        t1.pack(side="left", fill="x", expand=True)
        self.file_title = ttk.Label(t1, text="Chưa chọn file Excel", style="CardTitle.TLabel")
        self.file_title.pack(anchor="w")
        self.file_label = ttk.Label(t1, text="File khách hàng hoặc file công nợ của kế toán (.xlsx, .xls, .csv)",
                                    style="CardMuted.TLabel")
        self.file_label.pack(anchor="w")
        # Thẻ nguồn 2: thư mục PDF / ảnh
        c2, f2 = card(src, pad=10)
        c2.grid(row=0, column=1, sticky="nsew")
        ttk.Button(f2, text="Chọn thư mục…", command=self.pick_pdf_dir).pack(side="right", padx=(px(8), 0))
        tk.Label(f2, image=icon_tile("folder"), bg=C["surface"]).pack(side="left", padx=(0, px(12)))
        t2 = ttk.Frame(f2, style="Card.TFrame")
        t2.pack(side="left", fill="x", expand=True)
        self.pdf_title = ttk.Label(t2, text="Chưa chọn thư mục PDF", style="CardTitle.TLabel")
        self.pdf_title.pack(anchor="w")
        self.pdf_label = ttk.Label(t2, text="Hóa đơn PDF / ảnh đặt tên theo khách hoặc Số Dropbox",
                                   style="CardMuted.TLabel")
        self.pdf_label.pack(anchor="w")
        self.pdf_dir.trace_add("write", lambda *_: (self._update_pdf_card(),
                                                    core.save_settings(pdf_dir=self.pdf_dir.get())))
        self._update_pdf_card()

        # Cột dữ liệu (thu gọn): tự nhận; mở ra khi cần chỉnh / khi ứng dụng không chắc
        cfgbar = ttk.Frame(tab1)
        cfgbar.pack(fill="x", pady=(px(8), 0))
        self.cfg_open = tk.BooleanVar(value=False)
        self.cfg_btn = ttk.Button(cfgbar, text="⚙  Cột dữ liệu  ▸", style="Ghost.TButton", command=self.toggle_cfg)
        self.cfg_btn.pack(side="left")
        self.cfg_summary = ttk.Label(cfgbar, text="", style="Muted.TLabel")
        self.cfg_summary.pack(side="left", padx=px(4))
        mon = ttk.Frame(cfgbar)
        mon.pack(side="right")
        ttk.Label(mon, text="Tháng gửi", style="Muted.TLabel").pack(side="left", padx=(0, px(6)))
        ttk.Entry(mon, textvariable=self.month, width=9, justify="center", style="Bg.TEntry").pack(side="left")

        self.cfg_card, cfg = card(tab1, pad=12)
        self.phone_warn = ttk.Label(cfg, text="", style="Warn.TLabel", background=C["surface"])
        grid = ttk.Frame(cfg, style="Card.TFrame")
        grid.pack(fill="x")
        self.col_boxes = {}
        fields = (("name", "Tên khách"), ("key", "Mã khách hàng"), ("code", "Số Dropbox"), ("amount", "Số tiền"),
                  ("phone", "Số điện thoại"), ("zalo", "Tên Zalo / tên nhóm"), ("pdf", "File PDF riêng"), ("sheet", "Sheet"))
        for n, (key, label) in enumerate(fields):
            r, c = divmod(n, 4)
            box = ttk.Frame(grid, style="Card.TFrame")
            box.grid(row=r, column=c, sticky="ew", padx=(0, px(14)), pady=(0, px(8)))
            grid.columnconfigure(c, weight=1, uniform="cfg")
            ttk.Label(box, text=label, style="CardMuted.TLabel").pack(anchor="w")
            cb = ttk.Combobox(box, state="readonly", width=22)
            cb.pack(fill="x", pady=(px(2), 0))
            if key == "sheet":
                self.sheet_cb = cb
                cb.bind("<<ComboboxSelected>>", lambda e: getattr(self, "excel_path", None) and self.load_file(
                    self.excel_path, sheet=self.sheet_cb.get()))
            else:
                cb.bind("<<ComboboxSelected>>", lambda e: self.refresh_info())
                self.col_boxes[key] = cb
        ttk.Label(cfg, text="Ứng dụng tự nhận cột. Có cột Số Dropbox thì ghép nhóm Zalo theo mã; "
                            "nhóm có chữ 'Xử lý' là nhóm nội bộ, không bao giờ gửi.",
                  style="CardMuted.TLabel").pack(anchor="w")

        # Thanh công cụ của bảng: chip lọc trạng thái | tìm, Chọn ▾, Ghép Zalo, ⋯
        self.tbl_card, tblf = card(tab1, pad=10)
        self.welcome = self._build_welcome(tab1)  # v1.14: màn hình chào khi chưa chọn file
        self.welcome.pack(fill="both", expand=True, pady=(px(6), 0))
        self._cfg_anchor = self.welcome
        tools = ttk.Frame(tblf, style="Card.TFrame")
        tools.pack(fill="x", pady=(0, px(8)))
        self.status_filter = "all"
        self.chips = {}
        for key, tone in (("all", "neutral"), ("ready", "ok"), ("issue", "warn"), ("sent", "accent")):
            ch = Chip(tools, tone, command=lambda k=key: self.set_status_filter(k))
            ch.pack(side="left", padx=(0, px(6)))
            self.chips[key] = ch
        self.more_btn = ttk.Button(tools, text="⋯", width=3, style="CardGhost.TButton", command=self.more_menu)
        self.more_btn.pack(side="right")
        self.reset_btn = self.more_btn  # v1.12: menu "Đặt lại: Chưa gửi" nằm trong "⋯" (và chuột phải)
        self.match_btn = ttk.Button(tools, text="🔗  Ghép Zalo", command=self.open_match_window)
        self.match_btn.pack(side="right", padx=(px(6), px(2)))
        self.match_label = self.match_btn  # tương thích: số khách cần xác nhận hiện trên nút
        pane = ttk.PanedWindow(tblf, orient="vertical")
        self.cust_table = CheckTable(pane, self.update_count, on_select=self.preview_row, multi=True, toolbar=False)
        self.cust_table.select_button(tools).pack(side="right", padx=px(6))
        self.cust_table.search_entry(tools, width=24).pack(side="right")
        pane.pack(fill="both", expand=True)
        self.cust_table.tree.bind("<Button-3>", self.cust_menu)  # v1.11: chọn mẫu tin riêng cho khách
        pane.add(self.cust_table, weight=1)
        pvf = ttk.Frame(pane, style="Card.TFrame")
        pane.add(pvf, weight=1)
        pvh = ttk.Frame(pvf, style="Card.TFrame")
        pvh.pack(fill="x", pady=(px(6), px(4)))
        ttk.Label(pvh, text="Xem trước", style="CardTitle.TLabel").pack(side="left")
        self.preview_info = ttk.Label(pvh, text="Bấm vào một khách trong bảng để xem tin nhắn sẽ gửi",
                                      style="CardMuted.TLabel")
        self.preview_info.pack(side="left", padx=px(10))
        pvbox = tk.Frame(pvf, bg=C["subtle"], highlightthickness=1, highlightbackground=C["border"])
        pvbox.pack(fill="both", expand=True)
        self.preview_text = tk.Text(pvbox, height=8, wrap="word", font=font(10), background=C["subtle"],
                                    foreground=C["text"], relief="flat", bd=0, padx=px(12), pady=px(8),
                                    state="disabled", highlightthickness=0, spacing1=1, spacing3=1)
        self.preview_text.pack(fill="both", expand=True)
        self._paint_chips()

        def place_sash(e=None):  # bảng ~60%, xem trước ~40% (người dùng kéo vạch ngăn được)
            h = pane.winfo_height()
            if h > px(200) and not getattr(pane, "_placed", False):
                pane._placed = True
                pane.sashpos(0, int(h * 0.58))
        pane.bind("<Configure>", place_sash, add="+")

        # --- v1.8: Thẻ Nhóm Zalo + Thẻ Bạn bè Zalo (dùng chung 1 khối giao diện) ---
        self.group_tab = ZaloListTab(self.nb, self, "nhom")
        self.nb.add(self.group_tab, text="Nhóm Zalo")
        self.tabbar.add("👥  Nhóm Zalo")
        self.friend_tab = ZaloListTab(self.nb, self, "ban")
        self.nb.add(self.friend_tab, text="Bạn bè Zalo")
        self.tabbar.add("🤝  Bạn bè Zalo" + ("" if lic.is_pro() else "  🔒"))
        self.group_table = self.group_tab.table
        self.friend_table = self.friend_tab.table
        self.cust_table.row_filter = self._row_shown
        iconize(self)  # v1.15: emoji -> biểu tượng nét mảnh

    # --- v1.14: thanh tiêu đề + màn hình chào ---
    def _build_header(self):
        import kinh
        h = px(62)
        cv = tk.Canvas(self, height=h, highlightthickness=0, bd=0, bg=C["head_l"])
        cv.pack(side="top", fill="x")
        self._head = cv
        sw = max(self.winfo_screenwidth(), 800)
        self._head_img = kinh.hgradient(sw, h, C["head_l"], C["head_r"], master=self)
        cv.create_image(0, 0, image=self._head_img, anchor="nw")
        cv.create_line(0, h - 1, sw, h - 1, fill="#DCE3F0")
        x, cy = px(20), h // 2
        col = lambda xx: kinh.color_at(C["head_l"], C["head_r"], xx / sw)
        logo = app_logo(40)
        if logo is not None:
            cv.create_image(x - px(3), cy, image=logo, anchor="w")
            x += logo.width() + px(6)
        else:
            self._logo = kinh.rrect(px(34), px(34), px(10), C["accent"], col(x), top="#4A93FF", master=self)
            cv.create_image(x, cy, image=self._logo, anchor="w")
            cv.create_text(x + px(17), cy, text="Z", fill="#FFFFFF", font=font(13, "bold"))
            x += px(34) + px(12)
        tid = cv.create_text(x, cy, text="Gửi tin Zalo", anchor="w", fill=C["text"], font=font(14, "bold"))
        x = cv.bbox(tid)[2] + px(10)
        self._badge_x, self._badge_cy = x, cy
        self._badge_col = col(x)
        x += px(160)  # nhãn bản + số phiên bản (vẽ ở _paint_badge)
        step = Stepper(cv, ["Chọn người nhận", "Soạn & gửi"], current=0, bg=col(x + px(80)))
        cv.create_window(x, cy, window=step, anchor="w")
        right = tk.Frame(cv, bg=C["head_r"])
        ttk.Button(right, text="ⓘ  Hỗ trợ", style="Head.TButton", command=lambda: AboutWindow(self)).pack(side="right")
        self.lic_box = tk.Frame(right, bg=C["head_r"])
        self.lic_box.pack(side="right", padx=px(8))
        rid = cv.create_window(0, cy, window=right, anchor="e")
        cv.bind("<Configure>", lambda e: cv.coords(rid, e.width - px(18), cy), add="+")
        self.edition_badge = None
        self.update_bar = ttk.Frame(self)  # v1.10: thanh "Có phiên bản mới" (ẩn khi không có)

    def _paint_badge(self, pro):
        import kinh
        cv = self._head
        cv.delete("badge")
        txt = "PRO" if pro else "STANDARD"
        fill, fg = (C["gold_soft"], C["gold"]) if pro else ("#FFFFFF", "#4A5566")
        from tkinter import font as tkfont
        w = tkfont.Font(font=font(8, "bold")).measure(txt) + px(18)
        self._badge_img = kinh.rrect(w, px(22), px(11), fill, self._badge_col, border="#E4E2F2" if not pro else "#EFC655",
                                     master=self)
        cv.create_image(self._badge_x, self._badge_cy, image=self._badge_img, anchor="w", tags="badge")
        cv.create_text(self._badge_x + w / 2, self._badge_cy, text=txt, fill=fg, font=font(8, "bold"), tags="badge")
        cv.create_text(self._badge_x + w + px(8), self._badge_cy, text=f"v{APP_VERSION}", anchor="w", fill=C["muted"],
                       font=font(9), tags="badge")
        self._badge_text = txt

    def _build_welcome(self, master):
        import kinh
        small = self.winfo_screenheight() < 900  # laptop 1366x768: thu gọn
        outer, f = card(master, pad=12 if small else 28)
        box = ttk.Frame(f, style="Card.TFrame")
        box.pack(expand=True)  # tự căn giữa theo chiều dọc và ngang
        self._wel_icon = app_logo(56 if small else 80)
        tk.Label(box, image=self._wel_icon, bg=C["surface"]).pack()
        ttk.Label(box, text="Bắt đầu gửi tin cho khách hàng", style="CardTitle.TLabel",
                  font=font(14 if small else 16, "bold")).pack(pady=(px(8 if small else 14), px(4)))
        ttk.Label(box, text="Ba bước đơn giản — ứng dụng tự ghép nhóm Zalo, tự đính kèm hóa đơn và chống gửi trùng.",
                  style="CardMuted.TLabel").pack()
        row = ttk.Frame(box, style="Card.TFrame")
        row.pack(pady=(px(12 if small else 22), 0))
        steps = (("1", "Chọn file Excel", "File khách hàng hoặc file công nợ của kế toán", "Chọn file…",
                  self.open_file, True),
                 ("2", "Chọn thư mục PDF", "Hóa đơn PDF / ảnh đặt tên theo khách hoặc Số Dropbox", "Chọn thư mục…",
                  self.pick_pdf_dir, False),
                 ("3", "Ghép Zalo & gửi", "Kiểm tra lại từng khách rồi bấm Gửi — có chế độ chạy thử", None, None, False))
        self._wel_nums = []
        for n, title, desc, btn, cmd, main in steps:
            t = tile(row, pad=12 if small else 16)
            t.pack(side="left", padx=px(8), fill="y")
            img = kinh.circle(px(28), C["accent"] if main else "#DCE4F2", C["subtle"], master=self)
            self._wel_nums.append(img)
            tk.Label(t, image=img, text=n, compound="center", bg=C["subtle"], fg="#FFFFFF" if main else C["accent_dark"],
                     font=font(10, "bold")).pack(anchor="w")
            ttk.Label(t, text=title, style="TileTitle.TLabel").pack(anchor="w", pady=(px(6 if small else 10), px(2)))
            ttk.Label(t, text=desc, style="TileMuted.TLabel", wraplength=px(210)).pack(anchor="w")
            if btn:
                ttk.Button(t, text=btn, style="TileAccent.TButton" if main else "Tile.TButton",
                           command=cmd).pack(anchor="w", pady=(px(8 if small else 14), 0))
            else:
                ttk.Label(t, text="Sau khi có file sẽ hiện bảng khách", style="TileMuted.TLabel"
                          ).pack(anchor="w", pady=(px(10 if small else 18), px(4)))
        return outer

    def _show_table(self):
        if self.welcome.winfo_manager():
            self.welcome.pack_forget()
        if not self.tbl_card.winfo_manager():
            self.tbl_card.pack(fill="both", expand=True, pady=(px(6), 0))
        self._cfg_anchor = self.tbl_card

    # --- v1.13: các phần giao diện mới của Bước 1 ---
    def toggle_cfg(self, show=None):
        show = (not self.cfg_open.get()) if show is None else show
        self.cfg_open.set(show)
        if show and not self.cfg_card.winfo_ismapped():
            self.cfg_card.pack(fill="x", pady=(px(6), 0), before=self._cfg_anchor)
        elif not show:
            self.cfg_card.pack_forget()
        self.cfg_btn.configure(text="⚙  Cột dữ liệu  " + ("▾" if show else "▸"))
        iconize_widget(self.cfg_btn)

    def _update_cfg_summary(self):
        names = [("Tên", "name"), ("Mã KH", "key"), ("Số Dropbox", "code"), ("Số tiền", "amount"),
                 ("SĐT", "phone"), ("Tên Zalo", "zalo"), ("PDF riêng", "pdf")]
        got = [lab for lab, k in names if self.col(k)]
        self.cfg_summary.configure(text=("Tự nhận: " + " · ".join(got)) if got else "")

    def _update_pdf_card(self):
        d = self.pdf_dir.get()
        if not d:
            self.pdf_title.configure(text="Chưa chọn thư mục PDF")
            self.pdf_label.configure(text="Hóa đơn PDF / ảnh đặt tên theo khách hoặc Số Dropbox")
            return
        try:
            n = sum(1 for f in os.listdir(d) if f.lower().endswith((".pdf", ".jpg", ".jpeg", ".png")))
            sub = f"{n} file PDF / ảnh"
        except OSError:
            sub = "⚠ Không mở được thư mục"
        short = d if len(d) <= 34 else "…" + d[-33:]
        self.pdf_title.configure(text=os.path.basename(os.path.normpath(d)) or d)
        self.pdf_label.configure(text=f"{sub}  ·  {short}")

    def _row_status(self, i):
        if i >= len(self.step1_plans):
            return "issue"
        p = self.step1_plans[i]
        buf = self.get_buffer()
        it = buf.get(buf.key_of(p["t"])) or {}
        if it.get("status") == core.STATUS_SENT:
            return "sent"
        return "issue" if (p["error"] or p.get("warn")) else "ready"

    def _row_shown(self, i):
        if not self._cust_visible(i):
            return False
        return self.status_filter == "all" or self._row_status(i) == self.status_filter

    def set_status_filter(self, key):
        self.status_filter = "all" if key == self.status_filter and key != "all" else key
        self.cust_table.refresh()
        self._paint_chips()

    def _paint_chips(self):
        counts = Counter(self._row_status(i) for i in range(len(self.step1_plans)) if self._cust_visible(i))
        total = sum(counts.values())
        labels = {"all": f"Tất cả  {total}", "ready": f"✓ Sẵn sàng  {counts['ready']}",
                  "issue": f"! Cần xử lý  {counts['issue']}", "sent": f"Đã gửi  {counts['sent']}"}
        for ch in self.chips.values():
            ch.pack_forget()
        for k in ("all", "ready", "issue", "sent"):  # chip trống thì ẩn (trừ "Tất cả" và chip đang lọc)
            ch = self.chips[k]
            ch.configure(text=labels[k])
            ch.set_active(k == self.status_filter)
            if k == "all" or counts[k] or k == self.status_filter:
                ch.pack(side="left", padx=(0, px(6)))

    def more_menu(self):
        m = tk.Menu(self, tearoff=0)
        mr = tk.Menu(m, tearoff=0)
        self._add_reset_items(mr)
        m.add_cascade(label="↺  Đặt lại trạng thái 'Chưa gửi'", menu=mr)
        m.add_command(label="📤  Xuất danh sách cần xử lý (Excel)", command=self.export_issues)
        m.add_separator()
        m.add_checkbutton(label="Hiện cả khách đã hết nợ", variable=self.show_zero,
                          command=lambda: (self.cust_table.refresh(), self._paint_chips()))
        m.add_command(label="⚙  Chỉnh cột dữ liệu", command=lambda: self.toggle_cfg(True))
        m.add_separator()
        m.add_command(label=("📝  Mẫu tin riêng: bấm chuột phải vào khách" if lic.is_pro()
                             else "🔒  Mẫu tin riêng cho từng khách (PRO)"),
                      command=(lambda: None) if lic.is_pro() else (lambda: UpgradeWindow(self)),
                      state="disabled" if lic.is_pro() else "normal")
        popup_below(self.more_btn, m)

    def _set_match_need(self, need):
        if need:
            self.match_btn.configure(text=f"🔗  Ghép Zalo · {need} cần xác nhận", style="Attention.TButton")
        else:
            self.match_btn.configure(text="🔗  Ghép Zalo", style="TButton")
        iconize_widget(self.match_btn)

    def open_file(self):
        path = filedialog.askopenfilename(
            title="Chọn file dữ liệu khách hàng",
            filetypes=[("Excel / CSV", "*.xlsx *.xls *.csv"), ("Tất cả", "*.*")])
        if path:
            self.load_file(path)

    def load_file(self, path, auto=False, sheet=None):
        try:
            df, meta = core.load_table(path, sheet or (core.load_settings().get("excel_sheet")
                                                        if core.load_settings().get("excel_path") == path else None))
        except Exception as e:
            messagebox.showerror("Lỗi đọc file", str(e))
            return
        if df.empty:
            messagebox.showwarning("File trống", "Không có dòng dữ liệu nào (hoặc không tìm thấy dòng tên cột).")
            return
        self.df, self.file_meta = df, meta
        self.sheet_cb["values"] = meta.get("sheets", [])
        self.sheet_cb.set(meta.get("sheet", ""))
        if meta.get("den_ngay"):
            self.den_ngay.set(meta["den_ngay"])
        cols = list(df.columns)
        g = {"phone": core.guess_phone_column(cols), "key": core.guess_key_column(cols),
             "code": core.guess_code_column(cols), "amount": core.guess_amount_column(cols)}
        g["zalo"] = core.guess_zalo_name_column([c for c in cols if c not in (g["phone"], g["code"])])
        g["name"] = core.guess_name_column(cols, exclude=[c for c in (g["zalo"], g["key"]) if c])
        g["pdf"] = core.guess_pdf_column([c for c in cols if c not in g.values() and not core.is_money_column(c)])
        if not g["phone"] and not g["zalo"] and not g["code"] and g["name"]:
            g["zalo"] = g["name"]  # không có SĐT / Số Dropbox: tìm nhóm Zalo theo tên khách
        saved = core.load_settings()
        if saved.get("excel_path") == path:  # khôi phục cột đã chọn lần trước
            for k, v in saved.get("columns", {}).items():
                if k in g and (v in cols or v is None):
                    g[k] = v
        for key in ("phone", "name", "zalo", "pdf", "key", "code", "amount"):
            optional = key != "name"
            cb = self.col_boxes[key]
            cb["values"] = ([NONE] if optional else []) + cols
            cb.set(g.get(key) or (NONE if optional else cols[0]))
        n_debt = sum(1 for i in range(len(df)) if self._cust_visible(i))
        self.file_title.config(text=os.path.basename(path))
        self.file_label.config(text=f"{len(df)} dòng" + (f"  ·  {n_debt} khách còn nợ" if self.col("amount") else "")
                                    + (f"  ·  đến ngày {meta['den_ngay']}" if meta.get("den_ngay") else "")
                                    + ("  ·  mở lại lần trước" if auto else ""))
        self.file_btn.configure(text="Đổi file…", style="TButton")
        iconize_widget(self.file_btn)
        self._show_table()
        self.excel_path = path
        self.status_filter = "all"
        self.cust_table.row_filter = self._row_shown
        self._update_cfg_summary()
        if not (self.col("phone") or self.col("zalo") or self.col("code")):
            self.toggle_cfg(True)  # không nhận ra cột để tìm người nhận -> mở phần Cột dữ liệu
        self.refresh_info(keep_checked=False)
        self.cust_table.set_visible(True)  # tích chọn các dòng đang hiện (file công nợ: chỉ khách còn nợ)
        kids = self.cust_table.tree.get_children()
        if kids:
            self.cust_table.tree.selection_set(kids[0])
            self.preview_row(int(kids[0]))
        core.save_settings(excel_path=path, excel_sheet=meta.get("sheet"))

    def cust_menu(self, event):
        """v1.11 (PRO): chuột phải vào khách -> chọn mẫu tin riêng cho khách này (nhớ theo Mã KH)."""
        iid = self.cust_table.tree.identify_row(event.y)
        if not iid or int(iid) >= len(self.step1_plans):
            return
        if iid not in self.cust_table.tree.selection():
            self.cust_table.tree.selection_set(iid)
        self.preview_row(int(iid))
        t = self.step1_plans[int(iid)]["t"]
        m = tk.Menu(self, tearoff=0)
        self._add_reset_items(m)  # v1.12
        m.add_separator()
        if not lic.is_pro():
            m.add_command(label="🔒 Chọn mẫu tin riêng cho khách này  (PRO)", command=lambda: UpgradeWindow(self))
        elif not t.get("cust_key"):
            m.add_command(label="Cần chọn 'Cột mã KH' để chọn mẫu tin riêng cho từng khách", state="disabled")
        else:
            m.add_command(label=f"Mẫu tin cho: {t['label'] or t['cust_key']}", state="disabled")
            cur = tk.StringVar(value=t.get("tpl_name") or "")
            m.add_radiobutton(label="(Dùng mẫu chung của đợt gửi)", variable=cur, value="",
                              command=lambda: self.set_cust_tpl(t["cust_key"], ""))
            for name in self.tstore.names():
                m.add_radiobutton(label=name, variable=cur, value=name,
                                  command=lambda n=name: self.set_cust_tpl(t["cust_key"], n))
            m._var = cur
        iconize_menu(m)
        m.tk_popup(event.x_root, event.y_root)

    def set_cust_tpl(self, key, name):
        d = core.load_settings().get("cust_tpl", {})
        if name:
            d[core.norm_name(key)] = name
        else:
            d.pop(core.norm_name(key), None)
        core.save_settings(cust_tpl=d)
        self.refresh_info()

    def export_issues(self):
        """v1.11: xuất danh sách khách còn nợ nhưng chưa gửi được / cần kiểm tra -> Excel cho kế toán."""
        if self.df is None or not self.step1_plans:
            messagebox.showinfo("Chưa có dữ liệu", "Hãy chọn file Excel trước.")
            return
        rows = []
        for i, p in enumerate(self.step1_plans):
            if not self._cust_visible(i) or not (p["error"] or p["warn"]):
                continue
            t = p["t"]
            rows.append([t.get("cust_key", ""), t["label"], t.get("code_raw", ""),
                         core.parse_amount(t["row"].get(AMOUNT_FIELD, "")) or None,
                         (t.get("match") or {}).get("zalo") or "", p["error"] or ("⚠ " + p["warn"])])
        if not rows:
            messagebox.showinfo("Không có", "Không có khách nào cần xử lý. 👍")
            return
        path = filedialog.asksaveasfilename(title="Lưu danh sách cần xử lý", defaultextension=".xlsx",
                                            filetypes=[("Excel", "*.xlsx")],
                                            initialfile=f"DanhSachCanXuLy_{datetime.datetime.now():%Y%m%d_%H%M}.xlsx")
        if not path:
            return
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill
            wb = Workbook()
            ws = wb.active
            ws.title = "Cần xử lý"
            ws.append(["Mã khách hàng", "Tên khách hàng", "Số Dropbox", "Số tiền", "Nhóm Zalo (gợi ý)", "Vấn đề"])
            for r in rows:
                ws.append(r)
            for c in ws[1]:
                c.font = Font(bold=True, color="FFFFFF")
                c.fill = PatternFill("solid", fgColor="C0392B")
            for col, w in zip("ABCDEF", (16, 46, 14, 14, 40, 90)):
                ws.column_dimensions[col].width = w
            for r in ws.iter_rows(min_row=2, min_col=4, max_col=4):
                r[0].number_format = "#,##0"
            ws.freeze_panes = "A2"
            ws.auto_filter.ref = ws.dimensions
            wb.save(path)
        except PermissionError:
            messagebox.showerror("Không lưu được", "File đang mở trong Excel. Hãy đóng file rồi thử lại.")
            return
        if messagebox.askyesno("Đã xuất", f"Đã lưu {len(rows)} khách cần xử lý vào:\n{path}\n\nMở file ngay?"):
            try:
                os.startfile(path)
            except Exception:
                pass

    def _cust_visible(self, i):
        """v1.11: có cột số tiền thì mặc định chỉ hiện khách còn nợ (> 0)."""
        ac = self.col("amount") if hasattr(self, "col_boxes") else None
        if self.df is None or not ac or self.show_zero.get() or i >= len(self.df):
            return True
        return (core.parse_amount(self.df.iloc[i][ac]) or 0) > 0

    # --- v1.4: thư mục PDF, bảng thông tin & xem trước ở Bước 1 ---
    def pick_pdf_dir(self):
        d = filedialog.askdirectory(title="Chọn thư mục chứa file PDF của khách hàng",
                                    initialdir=self.pdf_dir.get() or None)
        if d:
            d = os.path.normpath(d)
            self.pdf_dir.set(d)
            core.save_settings(pdf_dir=d)
            self.refresh_info()

    def apply_license_ui(self):
        """v1.9.1: cập nhật NGAY tiêu đề, icon, nút/nhãn bản quyền (không cần khởi động lại)."""
        self.title(app_title())
        set_icon(self)
        for w in self.lic_box.winfo_children():
            w.destroy()
        L = lic.get()
        if hasattr(self, "_badge_x"):
            self._paint_badge(L.is_pro)
        if not L.is_pro:
            b = ttk.Button(self.lic_box, text="⭐  Nâng cấp PRO", style="HeadPro.TButton",
                           command=lambda: UpgradeWindow(self))
            b.pack()
            iconize_widget(b)
            return
        exp = L.info.get("expires")
        days = (exp - datetime.date.today()).days if exp else None
        if days is not None and days <= 15:  # sắp hết hạn: nhắc gia hạn (màu cam, bấm được)
            tk.Button(self.lic_box, text=f"⚠ PRO còn {days} ngày — Gia hạn", fg="#FFFFFF", bg="#E67E22",
                      activebackground="#CA6F1E", activeforeground="#FFFFFF", relief="flat", font=font(9, "bold"),
                      padx=px(10), pady=px(3), bd=0, cursor="hand2", command=lambda: UpgradeWindow(self)).pack()
        else:  # đã là PRO: chỉ là nhãn mờ, không còn mời nâng cấp
            tk.Label(self.lic_box, text=f"PRO · {L.expiry_text()}", bg=C["head_r"], fg=C["muted"],
                     font=font(9)).pack()

    def open_match_window(self):
        if self.df is None:
            messagebox.showinfo("Chưa có file", "Hãy chọn file Excel khách hàng trước.")
            return
        if not self.groups and not self.friends:
            messagebox.showinfo("Chưa có danh sách", "Hãy lấy danh sách nhóm (thẻ 'Nhóm Zalo') và/hoặc bạn bè "
                                                    "(thẻ 'Bạn bè Zalo') từ Zalo trước.")
            return
        GroupMatchWindow(self)

    def get_buffer(self):
        """Bộ nhớ đệm của tháng đang chọn (đổi tháng -> đổi bộ nhớ đệm)."""
        m = self.month.get().strip()
        if self.buffer is None or self.buffer.month != m:
            self.buffer = core.MessageBuffer(m)
        return self.buffer

    # ---- v1.12: Đặt lại "Chưa gửi" cho nhiều khách ----
    def _add_reset_items(self, m):
        n_sel = len(self.cust_table.tree.selection())
        n_chk = len(self.cust_table.checked)
        m.add_command(label=f"↺ Đặt lại các dòng đang chọn trong bảng ({n_sel})",
                      command=lambda: self.reset_customers("sel"))
        m.add_command(label=f"↺ Đặt lại các khách đang tích ☑ ({n_chk})",
                      command=lambda: self.reset_customers("chk"))
        m.add_command(label=f"↺ Đặt lại TOÀN BỘ khách đã gửi (tháng {self.month.get().strip()})",
                      command=lambda: self.reset_customers("all"))

    def reset_menu(self):
        m = tk.Menu(self, tearoff=0)
        self._add_reset_items(m)
        b = self.reset_btn
        m.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height())

    def reset_selected(self):
        self.reset_customers("sel")

    def reset_customers(self, mode):
        """mode: 'sel' = dòng đang chọn (Ctrl/Shift), 'chk' = khách đang tích, 'all' = mọi khách đã gửi trong tháng."""
        plans = self.step1_plans
        if mode == "sel":
            idx = [int(i) for i in self.cust_table.tree.selection()]
            if not idx:
                messagebox.showinfo("Chưa chọn", "Bấm vào tên khách trong bảng trước "
                                                 "(giữ Ctrl hoặc Shift để chọn nhiều dòng).")
                return
        elif mode == "chk":
            idx = sorted(self.cust_table.checked)
            if not idx:
                messagebox.showinfo("Chưa tích", "Chưa tích khách nào ở cột 'Chọn'.")
                return
        else:
            idx = range(len(plans))
        buf = self.get_buffer()
        keys, names = [], []
        for i in idx:
            if i >= len(plans):
                continue
            key = buf.key_of(plans[i]["t"])
            it = buf.get(key) or {}
            if it.get("status") == core.STATUS_SENT and key not in keys:
                keys.append(key)
                names.append(it.get("name") or plans[i]["t"].get("label") or key)
        if not keys:
            messagebox.showinfo("Không có khách đã gửi", "Các khách này đang ở trạng thái Chưa gửi.")
            return
        shown = "\n".join("  • " + n for n in names[:10]) + (f"\n  … và {len(names) - 10} khách khác"
                                                             if len(names) > 10 else "")
        if not messagebox.askyesno("Đặt lại: Chưa gửi",
                                   f"Đặt {len(keys)} khách về 'Chưa gửi' (tháng {self.month.get().strip()})?\n\n"
                                   f"{shown}\n\nLần gửi tới, {len(keys)} khách này sẽ được GỬI LẠI tin nhắn và file.",
                                   icon="warning"):
            return
        buf.reset_many(keys)
        self.refresh_info()

    def current_template(self):
        return core.load_settings().get("template") or DEFAULT_TEMPLATE

    def customer_targets(self, indices):
        pc, nc, zc, fc = self.col("phone"), self.col("name"), self.col("zalo"), self.col("pdf")
        kc, cc, ac = self.col("key"), self.col("code"), self.col("amount")
        cust_tpl = core.load_settings().get("cust_tpl", {}) if lic.is_pro() else {}
        zitems = self.zalo_items()
        ztypes = {}
        for z in zitems:  # tên vừa là nhóm vừa là bạn bè -> coi là nhóm (đằng nào cũng bị coi là trùng)
            ztypes.setdefault(core.norm_name(z["name"]), z["type"])
        out = []
        for i in indices:
            row = self.df.loc[i].to_dict()
            t = {
                "kind": "Khách hàng",
                "label": row.get(nc, "") if nc else "",
                "phone": core.normalize_phone(row.get(pc, "")) if pc else "",
                "raw_phone": row.get(pc, "") if pc else "",
                "search_name": row.get(zc, "").strip() if zc else "",
                "row": row,
                "own_pdf": row.get(fc, "") if fc else "",
            }
            # v1.11: file công nợ — Mã KH làm chìa khóa, {Số tiền} = cột số tiền, ghép theo Số Dropbox
            if kc and row.get(kc, "").strip():
                t["cust_key"] = row[kc].strip()
                t["pdf_manual"] = self.pdfmap.get(t["cust_key"])
                name = cust_tpl.get(core.norm_name(t["cust_key"]))
                if name and name in self.tstore.templates:
                    t["tpl_name"], t["tpl_text"] = name, self.tstore.get(name)
            if ac:
                row = dict(row)
                row.setdefault(AMOUNT_FIELD, row.get(ac, ""))
                t["row"] = row
            if cc:
                t["code_raw"] = row.get(cc, "")
                t["code_parsed"] = core.parse_code(t["code_raw"])
                if not t["label"]:
                    t["label"] = t["code_raw"]
                if not t["search_name"]:
                    t["search_name"] = t["label"] or t["code_raw"] or ""
            if cc and not t["phone"]:
                t["excel_name"] = t["label"] or t["code_raw"]
                if zitems:
                    m = core.match_group(t["label"], [z["name"] for z in zitems], self.gmap, ztypes,
                                         code=t["code_raw"], map_key=t.get("cust_key"))
                else:
                    m = {"status": core.MATCH_NONE, "zalo": None, "candidates": [], "score": None, "type": None,
                         "note": "chưa lấy danh sách nhóm Zalo (thẻ Nhóm Zalo)"}
                t["match"] = m
                if m["status"] in core.MATCH_OK:
                    t["search_name"] = m["zalo"]
                    t["zalo_type"] = m["type"]
            # v1.7: ghép tên trong Excel -> tên nhóm THẬT trên Zalo (mã Dropbox / tên công ty / đã xác nhận)
            elif not t["phone"] and t["search_name"] and zitems:
                m = core.match_group(t["search_name"], [z["name"] for z in zitems], self.gmap, ztypes,
                                     map_key=t.get("cust_key"))
                t["excel_name"] = t["search_name"]
                t["match"] = m
                if m["status"] in core.MATCH_OK:
                    t["search_name"] = m["zalo"]
                    t["zalo_type"] = m["type"]
            out.append(t)
        return out

    def schedule_refresh(self):
        if self._refresh_job:
            self.after_cancel(self._refresh_job)
        self._refresh_job = self.after(300, self.refresh_info)

    def refresh_info(self, keep_checked=True):
        """Tính lại cột File PDF / Nhóm Zalo / Trạng thái cho mọi khách trong file Excel."""
        self._refresh_job = None
        if self.df is None:
            return
        cols = list(self.df.columns)
        if self.col("code"):  # v1.11: file công nợ — chỉ hiện các cột cần thiết (cột bôi vàng + tên để dễ nhìn)
            cols = [c for c in dict.fromkeys((self.col("key"), self.col("name"), self.col("code"), self.col("amount")))
                    if c]
        targets = self.customer_targets(range(len(self.df)))
        plans, _ = build_plans(targets, self.current_template(), self.month.get(), self.pdf_dir.get(), [],
                               bool(self.col("pdf")), self.zalo_items(), self.check_groups.get(),
                               den_ngay=self.den_ngay.get(), internal_kw=self.internal_kw)
        self.step1_plans = plans
        # v1.6: tự soạn sẵn vào bộ nhớ đệm của tháng (khách đã gửi giữ nguyên)
        buf = self.get_buffer()
        if core.is_valid_month(self.month.get()):
            buf.sync(plans)
        rows = []
        for p in plans:
            vals = [p["row"].get(c, "") for c in cols]  # số tiền đã định dạng 5.000.000
            pdf = ", ".join(os.path.basename(f) for f in p["files"]) or ("❌ không thấy" if self.pdf_dir.get() else "—")
            rows.append(vals + [pdf, p["zalo"] or "—", ("❌ " + p["error"]) if p["error"] else
                                (("⚠ " + p["warn"]) if p["warn"] else "✅ Sẵn sàng"),
                                buf.status_text(buf.key_of(p["t"]))]
                        + ([p["t"].get("tpl_name") or "(mẫu chung)"] if lic.is_pro() else []))
        extra = ["📎 File PDF / ảnh", "Nhóm Zalo", "Kiểm tra", "Gửi"] + (["Mẫu tin"] if lic.is_pro() else [])
        widths = {c: 190 for c in cols}
        widths.update({"📎 File PDF / ảnh": 190, "Nhóm Zalo": 200, "Kiểm tra": 220, "Gửi": 200, "Mẫu tin": 130})
        if self.col("code"):
            widths.update({self.col("key"): 110, self.col("code"): 90, self.col("amount"): 110})
        self.cust_table.set_data(cols + extra, rows, keep_checked=keep_checked, widths=widths)
        sel = self.cust_table.tree.selection()
        if sel:
            self.preview_row(int(sel[0]))
        # v1.9: cảnh báo chọn nhầm cột SĐT (không có số điện thoại hợp lệ nào)
        pc = self.col("phone")
        if pc and not any(core.normalize_phone(v) for v in self.df[pc]):
            self.phone_warn.config(text=f"⚠ Cột SĐT '{pc}' không có số điện thoại hợp lệ nào — "
                                        f"nếu file không có SĐT, hãy chọn Cột SĐT = (không dùng).")
            if not self.phone_warn.winfo_ismapped():
                self.phone_warn.pack(anchor="w", pady=(0, px(8)), before=self.phone_warn.master.pack_slaves()[0])
                self.toggle_cfg(True)  # chỉ chiếm chỗ khi có cảnh báo
        else:
            self.phone_warn.pack_forget()
        # v1.7: số khách cần xác nhận ghép nhóm + cột "Khách đã ghép" ở thẻ Nhóm Zalo
        need = sum(1 for i, t in enumerate(targets) if self._cust_visible(i)
                   and t.get("match") and t["match"]["status"] not in core.MATCH_OK)
        self._set_match_need(need)
        self._update_cfg_summary()
        self._paint_chips()
        if self.groups or self.friends:
            self.update_group_table(keep_checked=True)

    def preview_row(self, idx):
        if idx >= len(self.step1_plans):
            return
        p = self.step1_plans[idx]
        buf = self.get_buffer()
        it = buf.get(buf.key_of(p["t"])) or {}
        name = p['t']['label'] or p['t']['search_name']
        if it.get("status") == core.STATUS_SENT:  # đã gửi: hiện đúng nội dung ĐÃ gửi trong bộ nhớ đệm
            self.preview_text.config(state="normal")
            self.preview_text.delete("1.0", "end")
            self.preview_text.insert("1.0", it.get("message", ""))
            self.preview_text.config(state="disabled")
            self.preview_info.config(text=f"{name}   {buf.status_text(buf.key_of(p['t']))}   "
                                          f"📎 {', '.join(it.get('sent_files') or []) or '—'}", foreground=C["muted"])
            return
        show_preview(self.preview_text, p.get("tpl") or self.current_template(), p["row"])
        files = ", ".join(os.path.basename(f) for f in p["files"])
        info = name + (f"   📎 {files}" if files else "") + (f"   📝 {p['t']['tpl_name']}" if p["t"].get("tpl_name") else "")
        if p["error"]:
            info += "   ⚠ " + p["error"]
        elif p.get("warn"):
            info += "   ⚠ " + p["warn"]
        self.preview_info.config(text=info, foreground=C["err"] if p["error"] else (C["warn"] if p.get("warn") else C["ok"]))

    def col(self, key):
        v = self.col_boxes[key].get()
        return None if v in ("", NONE) else v

    # --- nhóm & bạn bè (v1.8) ---
    @property
    def groups(self):
        return self.group_tab.items if hasattr(self, "group_tab") else []

    @property
    def friends(self):
        return self.friend_tab.items if hasattr(self, "friend_tab") else []

    def zalo_items(self):
        """Mọi tên trên Zalo (nhóm + bạn bè). Bạn bè trùng tên được lặp lại để luôn bị coi là 'không rõ ràng'."""
        out = [{"name": g["name"], "type": "nhom"} for g in self.groups
               if not core.is_internal_group(g["name"], self.internal_kw)]  # v1.11: bỏ nhóm nội bộ "Xử lý"
        for f in (self.friends if lic.is_pro() else []):  # ghép với bạn bè: chỉ bản PRO
            out += [{"name": f["name"], "type": "ban"}] * max(1, int(f.get("same_name", 1)))
        return out

    def _load_saved_groups(self):
        self.group_tab.load_saved()
        self.friend_tab.load_saved()

    def matched_customers(self):
        """{tên Zalo (chuẩn hóa): [tên khách trong Excel đã ghép]}"""
        res = {}
        for p in self.step1_plans:
            t = p["t"]
            if t.get("match") and t["match"]["status"] in core.MATCH_OK:
                res.setdefault(core.norm_name(t["search_name"]), []).append(t.get("excel_name") or t["label"])
        return res

    def update_group_table(self, keep_checked=True):
        self.group_tab.update_table(keep_checked)
        self.friend_tab.update_table(keep_checked)

    def _poll(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "update":
                    self._on_update_result(*val[1:])
                    continue
                if kind == "icon_ok":  # v1.15.1: đã làm mới biểu tượng Desktop
                    core.save_settings(icon_set=val)
                    continue
                tab = {"nhom": self.group_tab, "ban": self.friend_tab}[val[0]]
                if kind == "list_status":
                    tab.status.config(text=val[1])
                elif kind == "list_done":
                    tab.set_items(val[1], val[2])
                    tab.fetch_btn.config(state="normal")
                    messagebox.showinfo("Xong", f"Đã lấy {len(val[1])} {tab.cfg['unit']} từ Zalo.")
                elif kind == "list_error":
                    tab.fetch_btn.config(state="normal")
                    tab.status.config(text=f"Lỗi khi lấy danh sách {tab.cfg['unit']}")
                    messagebox.showerror(f"Lỗi lấy danh sách {tab.cfg['unit']}", val[1])
        except queue.Empty:
            pass
        self.after(150, self._poll)

    def update_count(self):
        if hasattr(self, "count_label"):
            n = (len(self.cust_table.checked), len(self.group_table.checked), len(self.friend_table.checked))
            parts = [f"{v} {u}" for v, u in zip(n, ("khách hàng", "nhóm", "bạn bè")) if v]
            self.count_label.config(text=("Đã chọn  " + "  ·  ".join(parts)) if parts else "Chưa chọn người nhận",
                                    font=font(10, "bold") if parts else font(10),
                                    fg=C["text"] if parts else C["muted"])

    # --- sang bước 2 ---
    def open_step2(self):
        targets = []
        if self.df is not None and self.cust_table.checked:
            if not self.col("phone") and not self.col("zalo") and not self.col("code"):
                messagebox.showwarning("Thiếu cột", "Hãy chọn Cột SĐT, Cột tên Zalo / tên nhóm hoặc Cột Số Dropbox.")
                return
            targets = self.customer_targets(sorted(self.cust_table.checked))
        # v1.4: nhóm trùng tên với khách trong Excel -> gộp (chỉ gửi 1 lần, dùng dữ liệu Excel)
        cust_names = {core.norm_name(t["search_name"]) for t in targets if t["search_name"]}
        all_names = [core.norm_name(z["name"]) for z in self.zalo_items()]
        merged = 0
        for kind, label, field, ztype, table, items in (
                ("Nhóm", "nhóm", GROUP_FIELD, "nhom", self.group_table, self.groups),
                ("Bạn bè", "bạn", FRIEND_FIELD, "ban", self.friend_table, self.friends)):
            for i in sorted(table.checked):
                g = items[i]
                k = core.norm_name(g["name"])
                if k in cust_names:
                    merged += 1
                    continue
                cust_names.add(k)
                targets.append({
                    "kind": kind, "label": g["name"], "phone": "", "raw_phone": "",
                    "search_name": g["name"], "row": {field: g["name"]}, "own_pdf": "", "zalo_type": ztype,
                    "duplicate": all_names.count(k) > 1,  # trùng tên (kể cả nhóm trùng tên bạn bè) -> không gửi
                })
        if not targets:
            messagebox.showinfo("Chưa chọn", "Hãy tích chọn ít nhất một khách hàng, một nhóm hoặc một bạn bè.")
            return
        cust_cols = list(self.df.columns) if self.df is not None else []
        if self.df is not None:
            core.save_settings(columns={k: self.col(k) for k in ("phone", "name", "zalo", "pdf")})
        ComposeWindow(self, targets, cust_cols, has_pdf_col=bool(self.col("pdf")), merged=merged)


# ================= BƯỚC 2 =================
class ComposeWindow(tk.Toplevel):
    def __init__(self, app, targets, cust_cols, has_pdf_col, merged=0):
        super().__init__(app)
        self.app = app
        n_c = sum(t["kind"] == "Khách hàng" for t in targets)
        n_g = sum(t["kind"] == "Nhóm" for t in targets)
        n_f = sum(t["kind"] == "Bạn bè" for t in targets)
        self.title(f"Bước 2: Soạn tin nhắn – {n_c} khách hàng, {n_g} nhóm, {n_f} bạn bè"
                   + (f" (đã gộp {merged} trùng với khách Excel)" if merged else "") + f" – v{APP_VERSION}")
        self.has_friends = n_f > 0
        h = min(px(860), self.winfo_screenheight() - 90)  # vừa màn hình laptop
        w = min(px(1240), self.winfo_screenwidth() - 30)
        self.geometry(f"{w}x{h}+10+10")
        set_icon(self)
        self.targets, self.cust_cols, self.has_pdf_col = targets, cust_cols, has_pdf_col
        self.has_groups = n_g > 0
        self.has_custs = n_c > 0
        self.shared_pdfs = []
        self.q = queue.Queue()
        self.stop_flag = threading.Event()
        self.worker = None
        self._build()
        self.after(150, self._poll)
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    def _build(self):
        st = core.load_settings()
        small = self.winfo_screenheight() < 900  # laptop 1366x768
        pro = lic.is_pro()
        ts = self.app.tstore
        n = Counter(t["kind"] for t in self.targets)
        # --- Thanh tiêu đề: bước 2 | số người nhận ---
        import kinh
        hh = px(56)
        head = tk.Canvas(self, height=hh, highlightthickness=0, bd=0, bg=C["head_l"])
        head.pack(fill="x")
        sw = max(self.winfo_screenwidth(), 800)
        self._head_img = kinh.hgradient(sw, hh, C["head_l"], C["head_r"], master=self)
        head.create_image(0, 0, image=self._head_img, anchor="nw")
        head.create_line(0, hh - 1, sw, hh - 1, fill="#DCE3F0")
        step = Stepper(head, ["Chọn người nhận", "Soạn & gửi"], current=1,
                       bg=kinh.color_at(C["head_l"], C["head_r"], px(120) / sw))
        head.create_window(px(20), hh // 2, window=step, anchor="w")
        who = "  ·  ".join(f"{v} {k.lower()}" for k, v in (("Khách hàng", n["Khách hàng"]), ("Nhóm", n["Nhóm"]),
                                                          ("Bạn bè", n["Bạn bè"])) if v)
        wid = head.create_text(0, hh // 2, text=f"Gửi cho  {who}", anchor="e", fill=C["text"], font=font(10, "bold"))
        head.bind("<Configure>", lambda e: head.coords(wid, e.width - px(20), hh // 2), add="+")

        # --- Thanh hành động (dưới cùng) ---
        bottom = tk.Frame(self, bg=C["surface"])
        bottom.pack(side="bottom", fill="x")
        tk.Frame(bottom, height=1, bg=C["border"]).pack(fill="x")
        act = tk.Frame(bottom, bg=C["surface"])
        act.pack(fill="x", padx=px(18), pady=px(9))
        ttk.Button(act, text="←  Bước 1", style="CardGhost.TButton", command=self.on_close).pack(side="left")
        self.send_btn = ttk.Button(act, text="Kiểm tra & gửi  →", style="Accent.TButton", command=self.start_sending)
        self.send_btn.pack(side="right")
        self.stop_btn = ttk.Button(act, text="■  Dừng", command=self.stop_flag.set, state="disabled")
        self.stop_btn.pack(side="right", padx=px(8))
        self.prog_label = tk.Label(act, text=f"0/{len(self.targets)}", bg=C["surface"], fg=C["muted"], font=font(9))
        self.prog_label.pack(side="right", padx=(px(8), px(4)))
        self.progress = ttk.Progressbar(act, maximum=len(self.targets), length=px(260))
        self.progress.pack(side="right")

        body = ttk.Frame(self, padding=(px(18), px(12), px(18), px(10)))
        body.pack(fill="both", expand=True)

        # --- Tùy chọn gửi (thu gọn) + nhật ký ---
        low = ttk.Frame(body)
        low.pack(side="bottom", fill="x", pady=(px(10), 0))
        self.dmin, self.dmax = tk.IntVar(value=st.get("delay_min", 20)), tk.IntVar(value=st.get("delay_max", 45))
        self.dry = tk.BooleanVar(value=False)
        optbar = ttk.Frame(low)
        optbar.pack(fill="x")
        self.opt_btn = ttk.Button(optbar, text="⚙  Tùy chọn gửi  ▸", style="Ghost.TButton", command=self.toggle_opts)
        self.opt_btn.pack(side="left")
        self.opt_summary = ttk.Label(optbar, text="", style="Muted.TLabel")
        self.opt_summary.pack(side="left", padx=px(4))
        self.opt_card, opt = card(low, pad=10)
        ttk.Label(opt, text="Nghỉ giữa 2 lượt (giây): từ", style="Card.TLabel").pack(side="left")
        ttk.Spinbox(opt, from_=3, to=600, textvariable=self.dmin, width=5, command=self._opt_summary
                    ).pack(side="left", padx=px(4))
        ttk.Label(opt, text="đến", style="Card.TLabel").pack(side="left")
        ttk.Spinbox(opt, from_=3, to=900, textvariable=self.dmax, width=5, command=self._opt_summary
                    ).pack(side="left", padx=px(4))
        ttk.Checkbutton(opt, text="Chạy thử (KHÔNG gửi)", variable=self.dry, style="Card.TCheckbutton",
                        command=self._opt_summary).pack(side="left", padx=px(16))
        ttk.Checkbutton(opt, text="Tên phải có trong danh sách nhóm / bạn bè Zalo đã lấy", style="Card.TCheckbutton",
                        variable=self.app.check_groups,
                        command=lambda: (self.update_preview(), self._opt_summary())).pack(side="left")
        for v in (self.dmin, self.dmax):
            v.trace_add("write", lambda *_: self._opt_summary())
        self.log_card, logf = card(low, pad=4)
        self.log_card.pack(fill="x", pady=(px(6), 0))
        self.log_box = tk.Text(logf, height=3 if small else 5, font=("Consolas", 9), state="disabled", relief="flat",
                               bd=0, bg=C["surface"], fg="#3A4554", padx=px(10), pady=px(6), highlightthickness=0)
        self.log_box.pack(fill="both", expand=True)
        self.log_box.config(state="normal")
        self.log_box.insert("end", "Nhật ký gửi sẽ hiện ở đây.")
        self.log_box.config(state="disabled", fg=C["muted"])
        self._log_empty = True

        cols = ttk.Frame(body)
        cols.pack(fill="both", expand=True)
        cols.columnconfigure(0, weight=1, uniform="c")
        cols.columnconfigure(1, weight=1, uniform="c")
        cols.rowconfigure(0, weight=1)

        # --- Cột trái: soạn tin ---
        lo, left = card(cols, pad=12)
        lo.grid(row=0, column=0, sticky="nsew", padx=(0, px(10)))
        r1 = ttk.Frame(left, style="Card.TFrame")
        r1.pack(fill="x")
        ttk.Label(r1, text="Mẫu tin", style="CardMuted.TLabel").pack(side="left")
        self.tpl_cb = ttk.Combobox(r1, state="readonly", width=20)
        self.tpl_cb.pack(side="left", padx=px(8))
        self.tpl_cb.bind("<<ComboboxSelected>>", lambda e: self.choose_template())
        ttk.Button(r1, text="💾 Lưu", command=self.tpl_save, style="Small.TButton").pack(side="left")
        self.tpl_btn = ttk.Button(r1, text="⋯", width=3, style="CardGhost.TButton", command=self.tpl_menu)
        self.tpl_btn.pack(side="left", padx=px(4))
        self.restore_btn = ttk.Button(r1, command=self.reset_template)  # nằm trong menu ⋯, không hiện
        self.dirty_label = ttk.Label(r1, text="", style="Card.TLabel", foreground=C["warn"], font=font(9, "bold"))
        self.dirty_label.pack(side="left", padx=px(6))
        name = st.get("template_name")
        self.tpl_name = name if name in ts.templates else ts.default

        r2 = ttk.Frame(left, style="Card.TFrame")
        r2.pack(fill="x", pady=(px(10), px(8)))
        ttk.Label(r2, text="Tháng", style="CardMuted.TLabel").pack(side="left")
        self.month = self.app.month  # dùng chung với Bước 1
        ttk.Entry(r2, textvariable=self.month, width=9, justify="center").pack(side="left", padx=(px(6), px(14)))
        self._mtrace = self.month.trace_add("write", lambda *_: self.update_preview())
        ttk.Label(r2, text="Đến ngày", style="CardMuted.TLabel").pack(side="left")
        ttk.Entry(r2, textvariable=self.app.den_ngay, width=11, justify="center").pack(side="left", padx=px(6))
        self._dtrace = self.app.den_ngay.trace_add("write", lambda *_: self.update_preview())
        fields = [MONTH_FIELD, DATE_FIELD, AMOUNT_FIELD] + ([ZALO_FIELD] if pro else []) + \
                 ([GROUP_FIELD] if self.has_groups else []) + \
                 ([FRIEND_FIELD] if self.has_friends else []) + \
                 [c for c in (self.cust_cols if self.has_custs else []) if c != MONTH_FIELD]
        self.field_cb = ttk.Combobox(r2, state="readonly", values=fields)  # giữ để tương thích, không hiện
        self.field_cb.current(0)
        fb = ttk.Button(r2, text="{ }  Chèn trường  ▾")
        fm = tk.Menu(fb, tearoff=0)
        for f in fields:
            fm.add_command(label="{" + f + "}", command=lambda f=f: (self.field_cb.set(f), self.insert_field()))
        fb.configure(command=lambda: popup_below(fb, fm))
        fb.pack(side="right")

        tbox = tk.Frame(left, bg=C["surface"], highlightthickness=1, highlightbackground=C["border_strong"],
                        highlightcolor=C["accent"])
        tbox.pack(fill="both", expand=True)
        self.text = tk.Text(tbox, height=8 if small else 12, wrap="word", font=font(10), undo=True, relief="flat",
                            bd=0, padx=px(10), pady=px(8), highlightthickness=0, fg=C["text"],
                            insertbackground=C["accent"], spacing1=1, spacing3=1)
        self.text.pack(fill="both", expand=True)
        self.text.bind("<FocusIn>", lambda e: tbox.configure(highlightbackground=C["accent"]))
        self.text.bind("<FocusOut>", lambda e: tbox.configure(highlightbackground=C["border_strong"]))
        working = st.get("template") if name in ts.templates else None  # bản đang soạn dở lần trước
        self.text.insert("1.0", working or ts.get(self.tpl_name))
        self.text.edit_modified(False)
        self.text.bind("<<Modified>>", self._on_modified)
        ttk.Label(left, text="Chữ trong {…} thay theo từng người nhận · số tiền tự định dạng 5.000.000",
                  style="CardMuted.TLabel").pack(anchor="w", pady=(px(6), 0))

        # --- Cột phải: xem trước + file gửi kèm ---
        ro, right = card(cols, pad=12)
        ro.grid(row=0, column=1, sticky="nsew")
        p1 = ttk.Frame(right, style="Card.TFrame")
        p1.pack(fill="x")
        ttk.Label(p1, text="Xem trước", style="CardTitle.TLabel").pack(side="left")
        ttk.Label(p1, text="chữ đỏ = thay đổi theo từng người", style="CardMuted.TLabel").pack(side="right")
        self.preview_cb = ttk.Combobox(right, state="readonly",
                                       values=[f"{i + 1}. [{t['kind']}] {t['label'] or t['search_name'] or t['raw_phone']}"
                                               for i, t in enumerate(self.targets)])
        self.preview_cb.current(0)
        self.preview_cb.bind("<<ComboboxSelected>>", lambda e: self.update_preview())
        self.preview_cb.pack(fill="x", pady=(px(8), px(6)))
        self.preview_pdf = ttk.Label(right, text="", style="Card.TLabel", wraplength=px(480))
        self.preview_pdf.pack(anchor="w", pady=(0, px(6)))
        pbox = tk.Frame(right, bg=C["subtle"], highlightthickness=1, highlightbackground=C["border"])
        pbox.pack(fill="both", expand=True)
        self.preview = tk.Text(pbox, height=8 if small else 12, wrap="word", font=font(10), background=C["subtle"],
                               state="disabled", relief="flat", bd=0, padx=px(10), pady=px(8), highlightthickness=0,
                               fg=C["text"], spacing1=1, spacing3=1)
        self.preview.pack(fill="both", expand=True)
        att = ttk.Frame(right, style="Card.TFrame")
        att.pack(fill="x", pady=(px(8), 0))
        folder = self.app.pdf_dir.get() or "chưa chọn (Bước 1 → Chọn thư mục…)"
        if len(folder) > 40:
            folder = "…" + folder[-39:]
        ttk.Label(att, text=f"📁  {folder}", style="CardMuted.TLabel").pack(side="left")
        ttk.Button(att, text="–", width=3, style="CardGhost.TButton", command=self.remove_pdf).pack(side="right")
        ttk.Button(att, text="+  File gửi chung", style="CardGhost.TButton", command=self.add_pdf).pack(side="right")
        self.pdf_list = tk.Listbox(right, height=1, relief="flat", bd=0, highlightthickness=1,
                                   highlightbackground=C["border"], bg=C["surface"], fg=C["text"], font=font(9),
                                   selectbackground=C["accent_soft"], selectforeground=C["text"])

        self.refresh_tpl_bar()
        self._opt_summary()
        self.update_preview()
        iconize(self)

    # ----- v1.13: menu mẫu tin, tùy chọn gửi -----
    def tpl_menu(self):
        pro = lic.is_pro()
        m = tk.Menu(self, tearoff=0)
        for txt, cmd, need_pro in (("➕  Tạo mẫu mới từ nội dung đang soạn", self.tpl_new, True),
                                   ("✏  Đổi tên mẫu", self.tpl_rename, True),
                                   ("⭐  Đặt làm mẫu mặc định", self.tpl_default, True),
                                   ("🗑  Xóa mẫu", self.tpl_delete, True)):
            locked = need_pro and not pro
            m.add_command(label=txt.split("  ", 1)[1] + "   🔒 PRO" if locked else txt,
                          command=self.pro_prompt if locked else cmd)
        m.add_separator()
        m.add_command(label=f'↺  Khôi phục nội dung đã lưu của "{self.tpl_name}"', command=self.reset_template)
        popup_below(self.tpl_btn, m)

    def toggle_opts(self):
        if self.opt_card.winfo_ismapped():
            self.opt_card.pack_forget()
            self.opt_btn.configure(text="⚙  Tùy chọn gửi  ▸")
        else:
            self.opt_card.pack(fill="x", pady=(px(6), 0), before=self.log_card)
            self.opt_btn.configure(text="⚙  Tùy chọn gửi  ▾")
        iconize_widget(self.opt_btn)

    def _opt_summary(self):
        try:
            d = f"Nghỉ {int(self.dmin.get())}–{int(self.dmax.get())} giây"
        except (tk.TclError, ValueError):
            d = "Nghỉ ? giây"
        parts = [d, "kiểm tra tên trên Zalo: " + ("bật" if self.app.check_groups.get() else "TẮT")]
        if self.dry.get():
            parts.append("CHẠY THỬ (không gửi thật)")
        self.opt_summary.configure(text="  ·  ".join(parts),
                                   foreground=C["warn"] if (self.dry.get() or not self.app.check_groups.get())
                                   else C["muted"])
        self.send_btn.configure(text=("Chạy thử  →" if self.dry.get() else "Kiểm tra & gửi  →"))
        iconize_widget(self.send_btn)

    # ----- soạn thảo -----
    def insert_field(self):
        f = self.field_cb.get()
        if f:
            self.text.insert("insert", "{" + f + "}")
            self.text.focus_set()

    def pro_prompt(self):
        if messagebox.askyesno("Chức năng PRO", "Quản lý nhiều mẫu tin nhắn thuộc bản PRO.\n"
                                                "Mở cửa sổ Nâng cấp PRO?", parent=self):
            UpgradeWindow(self.app)

    # ----- v1.8: quản lý mẫu tin nhắn -----
    def set_text(self, text):
        self.text.delete("1.0", "end")
        self.text.insert("1.0", text)
        self.update_preview()

    def is_dirty(self):
        return self.template() != self.app.tstore.get(self.tpl_name).strip()

    def refresh_tpl_bar(self):
        ts = self.app.tstore
        self.tpl_cb["values"] = [n + ("  ⭐" if n == ts.default else "") for n in ts.names()]
        self.tpl_cb.set(self.tpl_name + ("  ⭐" if self.tpl_name == ts.default else ""))
        self.restore_btn.config(text=f'↺ Khôi phục mẫu "{self.tpl_name}"')
        self.dirty_label.config(text="● chưa lưu" if self.is_dirty() else "")

    def _ask_save_if_dirty(self):
        """True = được phép tiếp tục."""
        if not self.is_dirty():
            return True
        ans = messagebox.askyesnocancel("Chưa lưu", f'Mẫu "{self.tpl_name}" có sửa đổi chưa lưu.\n'
                                        "Lưu lại trước khi đổi mẫu?", parent=self)
        if ans is None:
            return False
        if ans:
            self.app.tstore.put(self.tpl_name, self.template())
        return True

    def choose_template(self):
        new = self.tpl_cb.get().replace("  ⭐", "")
        if new == self.tpl_name:
            return
        if not self._ask_save_if_dirty():
            self.refresh_tpl_bar()
            return
        self.tpl_name = new
        self.set_text(self.app.tstore.get(new))
        self.refresh_tpl_bar()

    def _ask_name(self, title, initial=""):
        from tkinter import simpledialog
        name = simpledialog.askstring(title, "Tên mẫu tin nhắn:", initialvalue=initial, parent=self)
        name = (name or "").strip()
        if not name:
            return None
        if name in self.app.tstore.templates and name != initial:
            messagebox.showwarning("Trùng tên", f'Đã có mẫu tên "{name}".', parent=self)
            return None
        return name

    def tpl_new(self):
        name = self._ask_name("Tạo mẫu mới")
        if name:
            self.app.tstore.put(name, self.template())  # mẫu mới = nội dung đang soạn
            self.tpl_name = name
            self.refresh_tpl_bar()

    def tpl_save(self):
        self.app.tstore.put(self.tpl_name, self.template())
        self.refresh_tpl_bar()

    def tpl_rename(self):
        name = self._ask_name("Đổi tên mẫu", self.tpl_name)
        if name and name != self.tpl_name:
            self.app.tstore.rename(self.tpl_name, name)
            self.tpl_name = name
            self.refresh_tpl_bar()

    def tpl_delete(self):
        ts = self.app.tstore
        if len(ts.templates) <= 1:
            messagebox.showinfo("Không xóa được", "Phải còn ít nhất 1 mẫu tin nhắn.", parent=self)
            return
        if messagebox.askyesno("Xóa mẫu", f'Xóa mẫu "{self.tpl_name}"?', parent=self):
            ts.delete(self.tpl_name)
            self.tpl_name = ts.default
            self.set_text(ts.get(self.tpl_name))
            self.refresh_tpl_bar()

    def tpl_default(self):
        self.app.tstore.set_default(self.tpl_name)
        self.refresh_tpl_bar()

    def reset_template(self):
        if messagebox.askyesno("Khôi phục", f'Bỏ các sửa đổi chưa lưu và khôi phục nội dung đã lưu của mẫu '
                                            f'"{self.tpl_name}"?', parent=self):
            self.set_text(self.app.tstore.get(self.tpl_name))
            self.refresh_tpl_bar()

    def _on_modified(self, _):
        if self.text.edit_modified():
            self.update_preview()
            self.text.edit_modified(False)

    def template(self):
        return self.text.get("1.0", "end-1c").strip()

    def update_preview(self):
        if not hasattr(self, "log_box"):  # giao diện chưa dựng xong
            return
        idx = max(self.preview_cb.current(), 0)
        tpl = self.template()
        plans, _ = self._plan(tpl, only=[idx])
        p = plans[0]
        show_preview(self.preview, p.get("tpl") or tpl, p["row"])
        names = [os.path.basename(f) for f in p["files"]]
        txt = ("Gửi kèm: " + ", ".join(names)) if names else "Không có file PDF / ảnh gửi kèm"
        if p["t"].get("tpl_name"):
            txt += f"   📝 Khách này dùng mẫu riêng: {p['t']['tpl_name']}"
        if p["error"]:
            txt += "   ⚠ " + p["error"]
        img = ico("warn" if p["error"] else "file", "_o" if p["error"] else "", 16)
        self.preview_pdf._icon_img = img
        self.preview_pdf.config(text=" " + txt, foreground=C["err"] if p["error"] else C["ok"], image=img or "",
                                compound="left")
        core.save_settings(template=tpl, template_name=self.tpl_name)  # nhớ bản đang soạn
        if hasattr(self, "dirty_label"):
            self.dirty_label.config(text="● chưa lưu" if self.is_dirty() else "")

    def add_pdf(self):
        for p in filedialog.askopenfilenames(parent=self, title="Chọn file PDF / ảnh",
                                             filetypes=ATTACH_FILETYPES):
            if p not in self.shared_pdfs:
                self.shared_pdfs.append(p)
                self.pdf_list.insert("end", p)
        if self.shared_pdfs and not self.pdf_list.winfo_ismapped():
            self.pdf_list.configure(height=min(3, len(self.shared_pdfs)))
            self.pdf_list.pack(fill="x", pady=(px(4), 0))
        self.update_preview()

    def remove_pdf(self):
        for i in reversed(self.pdf_list.curselection()):
            self.pdf_list.delete(i)
            del self.shared_pdfs[i]
        if not self.shared_pdfs:
            self.pdf_list.pack_forget()
        self.update_preview()

    # ----- nhật ký / tiến độ -----
    def log(self, msg):
        self.q.put(("log", msg))

    def _poll(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "log":
                    self.log_box.config(state="normal")
                    if getattr(self, "_log_empty", False):
                        self.log_box.delete("1.0", "end")
                        self.log_box.config(fg="#3A4554")
                        self._log_empty = False
                    self.log_box.insert("end", f"[{datetime.datetime.now():%H:%M:%S}] {val}\n")
                    self.log_box.see("end")
                    self.log_box.config(state="disabled")
                elif kind == "progress":
                    self.progress["value"] = val
                    self.prog_label.config(text=f"{val}/{len(self.targets)}")
                elif kind == "done":
                    self.send_btn.config(state="normal")
                    self.stop_btn.config(state="disabled")
                    self.app.refresh_info()  # cập nhật cột "Gửi" ở Bước 1
                    messagebox.showinfo("Hoàn tất", val, parent=self)
        except queue.Empty:
            pass
        try:
            if self.winfo_exists():
                self.after(150, self._poll)
        except tk.TclError:
            pass

    # ----- chuẩn bị -----
    def _plan(self, tpl, only=None):
        app = self.app
        plans, unmatched = build_plans(self.targets, tpl, app.month.get(), app.pdf_dir.get(), self.shared_pdfs,
                                       self.has_pdf_col, app.zalo_items(), app.check_groups.get(), only=only,
                                       den_ngay=app.den_ngay.get(), internal_kw=app.internal_kw)
        if only is None:  # v1.6: đối chiếu bộ nhớ đệm
            buf = app.get_buffer()
            buf.sync(plans)
            for p in plans:
                p["key"] = buf.key_of(p["t"])
                it = buf.get(p["key"]) or {}
                if it.get("status") == core.STATUS_SENT:
                    p["already_sent"] = True
                    p["error"] = f"Đã gửi lúc {it.get('sent_at', '')} (muốn gửi lại: Bước 1 → ⋯ → Đặt lại 'Chưa gửi')"
                else:
                    p["msg"] = it.get("message", p["msg"])  # gửi đúng nội dung trong bộ nhớ đệm
        return plans, unmatched

    def start_sending(self):
        if self.app.busy.is_set():
            messagebox.showinfo("Đang bận", "Ứng dụng đang dùng Zalo (lấy nhóm hoặc gửi tin). Hãy đợi xong.", parent=self)
            return
        tpl = self.template()
        if not tpl and not self.shared_pdfs and not self.app.pdf_dir.get().strip():
            messagebox.showwarning("Thiếu nội dung", "Hãy nhập nội dung tin nhắn hoặc chọn file PDF.", parent=self)
            return
        try:
            dmin, dmax = sorted((int(self.dmin.get()), int(self.dmax.get())))
        except (tk.TclError, ValueError):
            messagebox.showwarning("Sai thời gian", "Thời gian nghỉ phải là số.", parent=self)
            return
        if not core.is_valid_month(self.month.get()):
            messagebox.showwarning("Sai tháng", "Ô Tháng phải có dạng MM/YYYY, ví dụ 10/2026.", parent=self)
            return
        core.save_settings(template=tpl, delay_min=dmin, delay_max=dmax)
        plans, unmatched = self._plan(tpl)
        dry = self.dry.get()

        def go():
            self.stop_flag.clear()
            self.send_btn.config(state="disabled")
            self.stop_btn.config(state="normal")
            self.app.busy.set()
            self.worker = threading.Thread(target=self._run, args=(plans, dmin, dmax, dry), daemon=True)
            self.worker.start()

        PrecheckWindow(self, plans, unmatched, dry, go)

    # ----- gửi -----
    def _run(self, plans, dmin, dmax, dry):
        report = None
        ok = fail = 0
        sender = None
        try:
            from zalo_web import ZaloWebSender
            os.makedirs(datadir.path("ket_qua"), exist_ok=True)
            report = datadir.path("ket_qua", f"ket_qua_{datetime.datetime.now():%Y%m%d_%H%M%S}.csv")
            sender = ZaloWebSender(log=self.log)
            self.log(f"Phiên bản v{APP_VERSION} — đang mở Zalo Web bằng Google Chrome...")
            sender.start()
            if not sender.wait_for_login(should_stop=self.stop_flag.is_set):
                raise RuntimeError("Đã dừng.")
            self.log("Đã đăng nhập Zalo.")
            with open(report, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(["Thời gian", "Loại", "Tên", "SĐT", "Tên tìm trên Zalo", "Tin nhắn",
                            "PDF đã gửi", "Kết quả", "Ghi chú"])
                for i, p in enumerate(plans, 1):
                    if self.stop_flag.is_set():
                        self.log("⏹ Người dùng đã dừng.")
                        break
                    t = p["t"]
                    who = t["label"] or t["search_name"] or t["raw_phone"]
                    status, note, sent_files, tried = "THẤT BẠI", p["error"], [], False
                    if not p["error"]:
                        tried = True
                        try:
                            if t["phone"]:
                                sender.open_chat_by_phone(t["phone"])
                            else:
                                sender.open_chat_by_name(t["search_name"], kind=t.get("zalo_type"))
                            for path in p["files"]:
                                if not os.path.isfile(path):
                                    raise RuntimeError(f"File không còn tồn tại: {os.path.basename(path)}")
                            if dry:
                                if p["msg"]:
                                    sender.send_text(p["msg"], dry_run=True)  # dán + kiểm tra rồi xóa
                                status = "CHẠY THỬ OK"
                            else:
                                if p["msg"]:
                                    sender.send_text(p["msg"])  # chỉ gửi khi nội dung khớp từng dòng
                                status = "ĐÃ GỬI"
                                for path in p["files"]:
                                    try:
                                        if core.is_image(path):  # v1.12: ảnh gửi dạng ảnh xem trực tiếp
                                            sender.send_image(path)
                                        else:
                                            sender.send_file(path)
                                        sent_files.append(os.path.basename(path))
                                    except Exception as e:
                                        status = "GỬI THIẾU PDF"
                                        note = f"Lỗi gửi {os.path.basename(path)}: {str(e).splitlines()[0][:150]}"
                                        break
                        except Exception as e:
                            note = str(e).splitlines()[0][:200] if str(e) else type(e).__name__
                    # v1.6: ghi trạng thái vào bộ nhớ đệm ngay sau mỗi người nhận
                    if not dry and p.get("key") and not p.get("already_sent"):
                        if status in ("ĐÃ GỬI", "GỬI THIẾU PDF"):
                            self.app.buffer.mark_sent(p["key"], sent_files,
                                                      note if status == "GỬI THIẾU PDF" else "")
                        elif tried:
                            self.app.buffer.mark_error(p["key"], note)
                    if status in ("ĐÃ GỬI", "CHẠY THỬ OK"):
                        ok += 1
                        extra = f" + {len(sent_files)} file" if sent_files else ""
                        if dry and p["files"]:
                            extra = f" ({len(p['files'])} file sẵn sàng)"
                        self.log(f"✅ {i}. [{t['kind']}] {who}: {status}{extra}")
                    else:
                        fail += 1
                        self.log(f"❌ {i}. [{t['kind']}] {who}: {status} — {note}")
                    w.writerow([f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}", t["kind"], t["label"], t["phone"],
                                t["search_name"], p["msg"], "; ".join(sent_files), status, note])
                    f.flush()
                    self.q.put(("progress", i))
                    # v1.5: chỉ nghỉ khi đã thực sự gửi (hoặc chạy thử mở được chat)
                    if i < len(plans) and tried and status != "THẤT BẠI":
                        wait = random.randint(dmin, dmax)
                        self.log(f"   nghỉ {wait}s...")
                        for _ in range(wait * 10):
                            if self.stop_flag.is_set():
                                break
                            time.sleep(0.1)
            summary = f"Thành công: {ok}, thất bại: {fail}.\nBáo cáo: {report}"
        except Exception as e:
            summary = f"Lỗi: {e}\nThành công: {ok}, thất bại: {fail}."
            self.log(summary)
        finally:
            try:
                if sender:
                    sender.close()
            except Exception:
                pass
            self.app.busy.clear()
        self.q.put(("done", summary))

    def on_close(self):
        if self.worker and self.worker.is_alive():
            if not messagebox.askyesno("Đang gửi", "Đang gửi tin. Dừng và đóng?", parent=self):
                return
            self.stop_flag.set()
        try:
            self.month.trace_remove("write", self._mtrace)
            self.app.den_ngay.trace_remove("write", self._dtrace)
        except Exception:
            pass
        self.destroy()
        self.app.refresh_info()  # cập nhật lại bảng & xem trước ở Bước 1 theo mẫu tin mới


class GroupMatchWindow(tk.Toplevel):
    """v1.7: Ghép 'tên khách trong Excel' với 'nhóm Zalo'. Trường hợp không chắc chắn -> người dùng xác nhận,
    ứng dụng ghi nhớ vĩnh viễn (ghep_nhom.json) để lần sau không hỏi lại."""

    LABELS = {core.MATCH_CONFIRMED: "✅ Bạn đã xác nhận", core.MATCH_CODE: "✅ Tự động",
              core.MATCH_NAME: "✅ Tự động", core.MATCH_SUGGEST: "⚠ Gợi ý — chờ xác nhận",
              core.MATCH_AMBIGUOUS: "⚠ Cần bạn chọn", core.MATCH_NONE: "❌ Chưa có nhóm"}

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title(f"Ghép khách hàng (Excel) với nhóm / bạn bè Zalo – v{APP_VERSION}")
        self.geometry(f"{min(px(1180), self.winfo_screenwidth() - 40)}x{min(px(720), self.winfo_screenheight() - 90)}+15+10")
        set_icon(self)
        items = app.zalo_items()
        self.all_names = [z["name"] for z in items]          # có lặp lại tên trùng
        self.types = {}
        for z in items:
            self.types.setdefault(core.norm_name(z["name"]), set()).add(z["type"])
        self.uniq_names = list(dict.fromkeys(self.all_names))
        head = tk.Frame(self, bg=C["surface"])
        head.pack(fill="x")
        hin = tk.Frame(head, bg=C["surface"])
        hin.pack(fill="x", padx=px(18), pady=px(12))
        tk.Label(hin, text="🔗  Ghép khách hàng với nhóm / bạn bè Zalo", bg=C["surface"], fg=C["text"],
                 font=font(12, "bold")).pack(anchor="w")
        self.summary = tk.Label(hin, bg=C["surface"], fg=C["muted"], font=font(10))
        self.summary.pack(anchor="w", pady=(px(2), 0))
        hsep(self)
        # thanh dưới: Đóng
        bottom = tk.Frame(self, bg=C["surface"])
        bottom.pack(side="bottom", fill="x")
        tk.Frame(bottom, height=1, bg=C["border"]).pack(fill="x")
        bin_ = tk.Frame(bottom, bg=C["surface"])
        bin_.pack(fill="x", padx=px(18), pady=px(9))
        tk.Label(bin_, text="Lựa chọn được ghi nhớ, lần sau không hỏi lại.", bg=C["surface"], fg=C["muted"],
                 font=font(9)).pack(side="left")
        ttk.Button(bin_, text="Xong", style="Accent.TButton", command=self.close).pack(side="right")

        body = ttk.Frame(self, padding=(px(18), px(12), px(18), px(10)))
        body.pack(fill="both", expand=True)
        # ô chỉnh cho khách đang chọn (dưới bảng)
        eo, edit = card(body, pad=12)
        eo.pack(side="bottom", fill="x", pady=(px(10), 0))
        self.cur_label = ttk.Label(edit, text="Bấm vào một dòng ở bảng trên để chọn nhóm cho khách đó",
                                   style="CardTitle.TLabel")
        self.cur_label.pack(anchor="w")
        row = ttk.Frame(edit, style="Card.TFrame")
        row.pack(fill="x", pady=(px(8), px(4)))
        ttk.Label(row, text="Nhóm / bạn bè", style="CardMuted.TLabel", width=13).pack(side="left")
        self.combo = ttk.Combobox(row, width=60)
        self.combo.pack(side="left", fill="x", expand=True, padx=(0, px(8)))
        add_placeholder(self.combo, "Gõ để tìm…")
        self.combo.bind("<KeyRelease>", self.on_type)
        ttk.Button(row, text="↺  Bỏ xác nhận", style="CardGhost.TButton", command=self.forget_current
                   ).pack(side="right")
        ttk.Button(row, text="✓  Xác nhận", style="Accent.TButton", command=self.confirm_current
                   ).pack(side="right", padx=(0, px(6)))
        prow = ttk.Frame(edit, style="Card.TFrame")  # v1.11: chọn file PDF bằng tay khi không tự ghép được
        prow.pack(fill="x")
        ttk.Label(prow, text="File PDF / ảnh", style="CardMuted.TLabel", width=13).pack(side="left")
        self.pdf_label = ttk.Label(prow, text="—", style="Card.TLabel", foreground=C["accent_dark"])
        self.pdf_label.pack(side="left")
        ttk.Button(prow, text="✕  Bỏ file chọn tay", style="CardGhost.TButton", command=self.clear_pdf
                   ).pack(side="right")
        ttk.Button(prow, text="📎  Chọn file…", command=self.pick_pdf).pack(side="right", padx=(0, px(6)))
        ttk.Label(edit, text="[Nhóm] = nhóm Zalo · [Bạn bè] = chat riêng · danh sách xếp theo độ giống tên khách",
                  style="CardMuted.TLabel").pack(anchor="w", pady=(px(6), 0))

        to, tbl = card(body, pad=10)
        to.pack(fill="both", expand=True)
        bar = ttk.Frame(tbl, style="Card.TFrame")
        bar.pack(fill="x", pady=(0, px(8)))
        self.only_need = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text="Chỉ hiện dòng cần xử lý", variable=self.only_need, style="Card.TCheckbutton",
                        command=self.reload).pack(side="left")
        ttk.Button(bar, text="✓  Xác nhận tất cả gợi ý", command=self.confirm_all).pack(side="right")
        box = ttk.Frame(tbl, style="Card.TFrame")
        box.pack(fill="both", expand=True)
        cols = ("excel", "zalo", "status", "pdf")
        self.tree = ttk.Treeview(box, columns=cols, show="headings", selectmode="browse")
        for c, t, w in (("excel", "Khách trong Excel", 300), ("zalo", "Nhóm / bạn bè Zalo", 300),
                        ("status", "Trạng thái", 300), ("pdf", "File PDF / ảnh", 230)):
            self.tree.heading(c, text=t, anchor="w")
            self.tree.column(c, width=px(w), anchor="w")
        self.tree.tag_configure("ok", foreground=C["ok"])
        self.tree.tag_configure("need", foreground=C["warn"])
        self.tree.tag_configure("none", foreground=C["err"])
        ysb = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=ysb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        ysb.pack(side="left", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.on_select())
        iconize(self)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.reload()

    def lab(self, name):
        ts = self.types.get(core.norm_name(name), set())
        tag = "[Nhóm + Bạn bè]" if len(ts) > 1 else ("[Bạn bè]" if "ban" in ts else "[Nhóm]")
        return f"{tag} {name}"

    @staticmethod
    def unlab(text):
        return re.sub(r"^\s*\[(Nhóm \+ Bạn bè|Nhóm|Bạn bè)\]\s*", "", text or "").strip()

    @staticmethod
    def mkey(t):
        return t.get("cust_key") or t["excel_name"]  # v1.11: ghi nhớ theo Mã khách hàng nếu có

    def show_name(self, t):
        return f"{t.get('code_raw') or '—'}  ·  {t['label']}" if "code_raw" in t else t["excel_name"]

    def reload(self, select=None):
        app = self.app
        plans = app.step1_plans
        self.rows = [(i, t, plans[i] if i < len(plans) else None)
                     for i, t in enumerate(app.customer_targets(range(len(app.df))))
                     if t.get("match") and app._cust_visible(i)]
        self.targets = [t for _, t, _ in self.rows]
        self.tree.delete(*self.tree.get_children())
        need = pdf_need = 0
        for k, (i, t, p) in enumerate(self.rows):
            m = t["match"]
            ok = m["status"] in core.MATCH_OK
            pdf_err = bool(p and ("PDF" in p["error"]) and app.pdf_dir.get())
            warn = m.get("warn_name")
            need += not ok
            pdf_need += ok and pdf_err
            if self.only_need.get() and ok and not pdf_err and not warn and str(k) != select:
                continue
            zalo = self.lab(m["zalo"]) if m["zalo"] else \
                ("— " + str(len(m["candidates"])) + " ứng viên" if m["candidates"] else "—")
            tag = "ok" if ok and not pdf_err else ("none" if m["status"] == core.MATCH_NONE else "need")
            st = f"{self.LABELS[m['status']]} ({m['note']})" + (f" ⚠ {warn}" if warn else "")
            pdf = (", ".join(os.path.basename(f) for f in p["files"]) if p and p["files"] else
                   ("❌ chưa có" if pdf_err else "—")) + (" (chọn tay)" if t.get("pdf_manual") else "")
            self.tree.insert("", "end", iid=str(k), tags=(tag,), values=(self.show_name(t), zalo, st, pdf))
        self.summary.config(text=f"{len(self.rows)} khách  ·  ✓ đã ghép nhóm: {len(self.rows) - need}  ·  "
                                 f"! cần xác nhận nhóm: {need}" + (f"  ·  thiếu PDF: {pdf_need}" if pdf_need else ""))
        if select and self.tree.exists(select):
            self.tree.selection_set(select)
            self.tree.see(select)

    def current(self):
        sel = self.tree.selection()
        return (int(sel[0]), self.targets[int(sel[0])]) if sel else (None, None)

    def on_select(self):
        i, t = self.current()
        if t is None:
            return
        m = t["match"]
        self.cur_label.config(text=f"{self.show_name(t)}   →   {self.LABELS[m['status']]} ({m['note']})")
        p = self.rows[i][2]
        self.pdf_label.config(text=(", ".join(os.path.basename(f) for f in p["files"]) if p and p["files"] else "—")
                              + (" (chọn tay)" if t.get("pdf_manual") else ""))
        ranked = list(dict.fromkeys(m["candidates"] + sorted(
            self.uniq_names, key=lambda g: -core.name_similarity(t["excel_name"], g))))
        self.ranked = [self.lab(g) for g in ranked]
        self.combo["values"] = self.ranked
        self.combo.set(self.lab(m["zalo"]) if m["zalo"] else (self.ranked[0] if self.ranked else ""))
        self.combo._placeholder_update()

    def on_type(self, event):
        if event.keysym in ("Up", "Down", "Return", "Escape"):
            return
        q = core.strip_accents(self.combo.get())
        base = getattr(self, "ranked", [self.lab(g) for g in self.uniq_names])
        self.combo["values"] = [g for g in base if q in core.strip_accents(g)] if q else base

    def confirm_current(self):
        i, t = self.current()
        if t is None:
            messagebox.showinfo("Chưa chọn", "Bấm vào một dòng trong bảng trước.", parent=self)
            return
        name = self.unlab(self.combo.get())
        exact = [g for g in self.all_names if core.norm_name(g) == core.norm_name(name)]
        if len(exact) != 1:
            messagebox.showwarning("Không hợp lệ", "Hãy chọn ĐÚNG một nhóm / bạn bè có trong danh sách."
                                   + (" (Trên Zalo có nhiều nhóm / bạn bè trùng tên này — không thể phân biệt "
                                      "khi gửi. Hãy đổi tên gợi nhớ trên Zalo cho khác nhau.)"
                                      if len(exact) > 1 else ""), parent=self)
            return
        kind = next(iter(self.types.get(core.norm_name(exact[0]), {"nhom"})))
        self.app.gmap.confirm(self.mkey(t), exact[0], kind)
        self.after_change(str(i))

    def forget_current(self):
        i, t = self.current()
        if t is not None:
            self.app.gmap.forget(self.mkey(t))
            self.after_change(str(i))

    def confirm_all(self):
        sug = [t for t in self.targets if t["match"]["status"] == core.MATCH_SUGGEST]
        if not sug:
            messagebox.showinfo("Không có gợi ý", "Không có dòng nào ở trạng thái Gợi ý.", parent=self)
            return
        lines = "\n".join(f"• {self.show_name(t)}  →  {self.lab(t['match']['zalo'])}" for t in sug[:15])
        more = f"\n… và {len(sug) - 15} dòng khác" if len(sug) > 15 else ""
        if messagebox.askyesno("Xác nhận tất cả gợi ý", f"Xác nhận {len(sug)} gợi ý sau?\n\n{lines}{more}",
                               parent=self):
            for t in sug:
                self.app.gmap.confirm(self.mkey(t), t["match"]["zalo"], t["match"].get("type") or "nhom")
            self.after_change()

    def pick_pdf(self):
        i, t = self.current()
        if t is None:
            messagebox.showinfo("Chưa chọn", "Bấm vào một dòng trong bảng trước.", parent=self)
            return
        folder = self.app.pdf_dir.get()
        if not folder:
            messagebox.showinfo("Chưa có thư mục PDF", "Hãy bấm 'Chọn thư mục PDF' ở Bước 1 trước.", parent=self)
            return
        files = filedialog.askopenfilenames(parent=self, title=f"Chọn file PDF / ảnh cho {self.show_name(t)}",
                                            initialdir=folder, filetypes=ATTACH_FILETYPES[:-1])
        if not files:
            return
        if any(os.path.normcase(os.path.dirname(os.path.abspath(f))) != os.path.normcase(os.path.abspath(folder))
               for f in files):
            messagebox.showwarning("Sai thư mục", "Chỉ chọn file nằm trong thư mục PDF đã chọn ở Bước 1.", parent=self)
            return
        self.app.pdfmap.set(self.mkey(t), [os.path.basename(f) for f in files])
        self.after_change(str(i))

    def clear_pdf(self):
        i, t = self.current()
        if t is not None:
            self.app.pdfmap.set(self.mkey(t), [])
            self.after_change(str(i))

    def after_change(self, select=None):
        self.app.refresh_info()
        self.reload(select)
        self.on_select()

    def close(self):
        self.destroy()
        self.app.refresh_info()


def restart_app():
    """Khởi động lại ứng dụng (sau khi kích hoạt / hủy kích hoạt Key)."""
    import subprocess
    exe = sys.executable
    pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")
    if sys.platform.startswith("win") and os.path.isfile(pyw):
        exe = pyw
    return subprocess.Popen([exe, os.path.join(BASE_DIR, "app.py")], cwd=BASE_DIR)


ICON_REV = "1.15"  # đổi số này mỗi khi vẽ lại biểu tượng ứng dụng -> đường dẫn mới, Windows phải đọc hình mới


def desktop_icon_file(pro):
    """v1.15.1: chép icon sang tên CÓ SỐ PHIÊN BẢN trong thư mục dữ liệu (đường dẫn mới -> Windows không dùng hình
    cũ trong bộ nhớ đệm). Trả về đường dẫn file .ico dùng cho lối tắt Desktop."""
    import shutil
    src = os.path.join(BASE_DIR, "icon_pro.ico" if pro else "icon.ico")
    folder = datadir.path("bieu_tuong_desktop")
    os.makedirs(folder, exist_ok=True)
    dst = os.path.join(folder, f"{'icon_pro' if pro else 'icon'}_{ICON_REV}.ico")
    if not os.path.isfile(dst) or os.path.getsize(dst) != os.path.getsize(src):
        shutil.copyfile(src, dst)
    return dst


def notify_shell_icons():
    """Báo Windows làm mới biểu tượng (SHChangeNotify SHCNE_ASSOCCHANGED) — Desktop đổi hình ngay."""
    try:
        import ctypes
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0x0000, None, None)
    except Exception:
        pass
    try:
        subprocess.run(["ie4uinit.exe", "-show"], creationflags=0x08000000, timeout=20,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def update_desktop_icon(pro):
    """Đổi icon của biểu tượng 'Gửi tin Zalo' trên Desktop (chỉ Windows). Trả về True nếu tạo lối tắt thành công."""
    if not sys.platform.startswith("win"):
        return False
    try:
        import cai_dat
        pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        ok, _ = cai_dat.create_shortcut(pyw if os.path.isfile(pyw) else sys.executable, icon=desktop_icon_file(pro))
    except Exception:
        ok = False
    if ok:
        notify_shell_icons()
    return bool(ok)


def open_mail(subject, body=""):
    import urllib.parse
    import webbrowser
    q = urllib.parse.urlencode({"subject": subject, "body": body}, quote_via=urllib.parse.quote)
    try:
        webbrowser.open(f"mailto:{AUTHOR_EMAIL}?{q}")
    except Exception:
        pass


class UpdateWindow(tk.Toplevel):
    """v1.10: tải bản mới (kiểm SHA-256) rồi giao cho cap_nhat.py cài sau khi ứng dụng đóng."""

    def __init__(self, app, data):
        super().__init__(app)
        self.app, self.data = app, data
        self.title(f"Cập nhật lên v{data['version']}")
        set_icon(self)
        self.transient(app)
        dialog_head(self, f"Cập nhật v{APP_VERSION}  →  v{data['version']}", "Có gì mới trong bản này:", "⬇")
        b = dialog_foot(self)
        ttk.Button(b, text="Hủy", command=self.on_cancel).pack(side="right")
        f = ttk.Frame(self, padding=(px(20), px(12)))
        f.pack(fill="both", expand=True)
        outer, inner = card(f, pad=0)
        outer.pack(fill="x")
        notes = tk.Text(inner, height=8, width=70, wrap="word", font=font(10), background=C["surface"], relief="flat",
                        bd=0, padx=px(12), pady=px(8), highlightthickness=0, fg=C["text"])
        notes.insert("1.0", data.get("notes") or "(không có ghi chú)")
        notes.config(state="disabled")
        notes.pack(fill="x")
        ttk.Label(f, text="Dữ liệu của bạn (Key PRO, mẫu tin, ghép nhóm, đã gửi...) được GIỮ NGUYÊN. "
                          "Bản cũ được sao lưu, nếu bản mới lỗi sẽ tự quay về.", style="Muted.TLabel",
                  wraplength=px(560)).pack(anchor="w", pady=(px(10), 0))
        self.bar = ttk.Progressbar(f, length=px(560))
        self.bar.pack(fill="x", pady=(px(12), px(6)))
        self.msg = ttk.Label(f, text="Đang tải bản mới từ GitHub...", font=font(10, "bold"))
        self.msg.pack(anchor="w")
        self.cancel = threading.Event()
        self.protocol("WM_DELETE_WINDOW", self.on_cancel)
        iconize(self)
        self.grab_set()
        self.app.busy.set()
        threading.Thread(target=self.work, daemon=True).start()

    def on_cancel(self):
        self.cancel.set()
        self.app.busy.clear()
        self.destroy()

    def work(self):
        import updater

        def prog(done, total):
            self.app.after(0, lambda: self._prog(done, total))
        try:
            zp = updater.download(self.data, prog, self.cancel.is_set)
            self.app.after(0, lambda: self.install(zp))
        except Exception as e:
            err = str(e).splitlines()[0] if str(e) else type(e).__name__
            self.app.after(0, lambda: self.fail(err))

    def _prog(self, done, total):
        if not self.winfo_exists():
            return
        if total:
            self.bar["maximum"] = total
            self.bar["value"] = done
            self.msg.config(text=f"Đang tải... {done / 1e6:.1f} / {total / 1e6:.1f} MB")
        else:
            self.msg.config(text=f"Đang tải... {done / 1e6:.1f} MB")

    def fail(self, err):
        self.app.busy.clear()
        if self.winfo_exists():
            self.msg.config(text="❌ " + err, foreground=C["err"])

    def install(self, zp):
        import updater
        self.msg.config(text="✅ Đã tải và kiểm tra chữ ký. Ứng dụng sẽ đóng để cài bản mới rồi tự mở lại...",
                        foreground=C["ok"])
        self.update()
        try:
            updater.launch_installer(zp, self.data["version"])
        except Exception as e:
            self.fail(f"Không chạy được trình cài: {e}")
            return
        self.app.after(1200, self.app.destroy)


class UpgradeWindow(tk.Toplevel):
    """⭐ Nâng cấp PRO: hiện Mã máy, nhập Key để mở khóa."""

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        L = lic.get()
        self.title("Nâng cấp lên bản PRO")  # cửa sổ tự co giãn theo nội dung (không cắt chữ)
        set_icon(self)
        self.transient(app)
        if L.is_pro:
            dialog_head(self, "Bạn đang dùng bản PRO", f"Hạn dùng: {L.expiry_text()}", "✅")
        else:
            hin, _ = dialog_head(self, "Nâng cấp lên bản PRO", "Bản PRO mở khóa thêm:", "⭐")
            for feat in lic.PRO_FEATURES:
                tk.Label(hin, text="✓  " + feat, bg=C["surface"], fg=C["text"], font=font(10)).pack(anchor="w")
        bot = dialog_foot(self)
        ttk.Button(bot, text="Đóng", command=self.destroy).pack(side="right")
        tk.Label(bot, text=f"Tác giả {AUTHOR} · {AUTHOR_EMAIL}", bg=C["surface"], fg=C["muted"],
                 font=font(9)).pack(side="left")
        f = ttk.Frame(self, padding=(px(20), px(14)))
        f.pack(fill="both", expand=True)
        mo, mf = card(f, pad=14)
        mo.pack(fill="x")
        ttk.Label(mf, text="Bước 1 · Gửi Mã máy này cho tác giả để nhận Key", style="CardMuted.TLabel").pack(anchor="w")
        mr = ttk.Frame(mf, style="Card.TFrame")
        mr.pack(fill="x", pady=(px(6), 0))
        self.code = lic.machine_code()
        ttk.Label(mr, text=self.code, style="Card.TLabel", font=("Consolas", 16, "bold"),
                  foreground=C["accent_dark"]).pack(side="left")
        ttk.Button(mr, text="✉  Gửi email xin Key", command=lambda: open_mail(
            f"Xin Key PRO – Gửi tin Zalo – Mã máy {self.code}",
            f"Xin chào anh Trung,\n\nTôi muốn nâng cấp bản PRO.\nMã máy: {self.code}\nTên / đơn vị: \n"
            f"Thời hạn mong muốn: \n")).pack(side="right")
        ttk.Button(mr, text="📋  Sao chép", command=self.copy_code).pack(side="right", padx=px(6))
        ko, kf = card(f, pad=14)
        ko.pack(fill="x", pady=(px(10), 0))
        ttk.Label(kf, text="Bước 2 · Dán Key nhận được vào đây rồi bấm Kích hoạt", style="CardMuted.TLabel"
                  ).pack(anchor="w")
        kbox = tk.Frame(kf, bg=C["surface"], highlightthickness=1, highlightbackground=C["border_strong"])
        kbox.pack(fill="x", pady=(px(6), 0))
        self.key = tk.Text(kbox, height=4, font=("Consolas", 10), wrap="char", relief="flat", bd=0,
                           padx=px(8), pady=px(6), highlightthickness=0)
        self.key.pack(fill="x")
        row = ttk.Frame(kf, style="Card.TFrame")
        row.pack(fill="x", pady=(px(10), 0))
        ttk.Button(row, text="🔑  Kích hoạt", style="Accent.TButton", command=self.activate).pack(side="left")
        if L.is_pro:
            ttk.Button(row, text="Hủy kích hoạt (về Standard)", style="CardGhost.TButton",
                       command=self.deactivate).pack(side="right")
        self.msg = ttk.Label(f, text="", font=font(10, "bold"), wraplength=px(660))
        self.msg.pack(anchor="w", pady=(px(10), 0))
        iconize(self)
        self.grab_set()

    def copy_code(self):
        self.clipboard_clear()
        self.clipboard_append(self.code)
        self.msg.config(text="📋 Đã sao chép mã máy. Hãy gửi mã này cho tác giả.", foreground=C["ok"])

    def activate(self):
        key = self.key.get("1.0", "end").strip()
        if not key:
            self.msg.config(text="Hãy dán Key vào ô trên.", foreground=C["err"])
            return
        info = lic.get().activate(key)
        if not info["ok"]:
            self.msg.config(text="❌ " + info["reason"], foreground=C["err"])
            return
        update_desktop_icon(True)
        self.app.apply_license_ui()  # nút vàng biến mất ngay, tiêu đề + icon đổi sang PRO
        exp = info["expires"].strftime("%d/%m/%Y") if info["expires"] else "Vĩnh viễn"
        messagebox.showinfo("Kích hoạt thành công", f"✅ Đã kích hoạt bản PRO (hạn dùng: {exp}).\n"
                            "Ứng dụng sẽ khởi động lại để mở khóa thẻ Bạn bè và các chức năng PRO.", parent=self)
        self.restart()

    def deactivate(self):
        if messagebox.askyesno("Hủy kích hoạt", "Xóa Key trên máy này và quay về bản Standard?", parent=self):
            lic.get().deactivate()
            update_desktop_icon(False)
            self.app.apply_license_ui()
            self.restart()

    def restart(self):
        app = self.app
        manual = "Hãy TẮT rồi MỞ LẠI ứng dụng để dùng đầy đủ chức năng."
        if app.busy.is_set():
            messagebox.showinfo("Đang bận", "Ứng dụng đang gửi tin / lấy danh sách.\n" + manual, parent=self)
            self.destroy()
            return
        try:
            proc = restart_app()
        except Exception as e:
            messagebox.showwarning("Chưa tự mở lại được", f"Không tự khởi động lại được ({e}).\n" + manual, parent=self)
            self.destroy()
            return
        self.destroy()

        def check(n=0):  # chỉ đóng cửa sổ cũ khi bản mới đã mở được
            code = proc.poll() if proc else 0
            if code is not None and code != 0:
                messagebox.showwarning("Chưa tự mở lại được", "Ứng dụng mới không mở được.\n" + manual, parent=app)
            elif code is None and n < 3:
                app.after(700, lambda: check(n + 1))
            else:
                app.destroy()
        app.after(700, check)


class AboutWindow(tk.Toplevel):
    def copy_email(self):
        self.clipboard_clear()
        self.clipboard_append(AUTHOR_EMAIL)
        self.copied.config(text="📋 Đã sao chép email.")

    @staticmethod
    def open_data():
        try:
            os.startfile(datadir.DATA_DIR)  # Windows
        except Exception:
            messagebox.showinfo("Thư mục dữ liệu", datadir.DATA_DIR)

    """ℹ Giới thiệu: bản đang dùng, phiên bản, mã máy, chức năng."""

    def __init__(self, app):
        super().__init__(app)
        L = lic.get()
        self.title("Giới thiệu")
        set_icon(self)
        self.transient(app)
        hin, _ = dialog_head(self, APP_NAME, f"Bản {L.edition} · phiên bản v{APP_VERSION}"
                             + (f" · PRO {L.expiry_text()}" if L.is_pro else ""))
        bot = dialog_foot(self)
        ttk.Button(bot, text="Đóng", command=self.destroy).pack(side="right")
        if not L.is_pro:
            ttk.Button(bot, text="⭐  Nâng cấp PRO", style="Pro.TButton",
                       command=lambda: (self.destroy(), UpgradeWindow(app))).pack(side="left")
        else:
            ttk.Button(bot, text="🔑  Gia hạn / Quản lý Key",
                       command=lambda: (self.destroy(), UpgradeWindow(app))).pack(side="left")
        ttk.Button(bot, text="🔄  Kiểm tra cập nhật",
                   command=lambda: app.check_update(silent=False, parent=self)).pack(side="left", padx=px(8))
        ttk.Button(bot, text="📂  Thư mục dữ liệu", command=self.open_data).pack(side="left")
        f = ttk.Frame(self, padding=(px(20), px(14)))
        f.pack(fill="both", expand=True)
        # tác giả & hỗ trợ
        ao, au = card(f, pad=14)
        ao.pack(fill="x")
        ttk.Label(au, text="Tác giả & hỗ trợ", style="CardMuted.TLabel").pack(anchor="w")
        ttk.Label(au, text=AUTHOR, style="CardTitle.TLabel", font=font(12, "bold")).pack(anchor="w", pady=(px(4), 0))
        er = ttk.Frame(au, style="Card.TFrame")
        er.pack(fill="x", pady=(px(4), 0))
        ttk.Label(er, text=f"✉  {AUTHOR_EMAIL}", style="Card.TLabel").pack(side="left")
        ttk.Button(er, text="Gửi email hỗ trợ", style="Accent.TButton", command=lambda: open_mail(
            f"Hỗ trợ Gửi tin Zalo – {L.edition} v{APP_VERSION} – Mã máy {lic.machine_code()}",
            "Xin chào anh Trung,\n\nTôi cần hỗ trợ: ")).pack(side="right")
        ttk.Button(er, text="📋  Sao chép email", command=self.copy_email).pack(side="right", padx=px(6))
        self.copied = ttk.Label(au, text="", style="Card.TLabel", foreground=C["ok"])
        self.copied.pack(anchor="w")
        # thông tin máy & chức năng
        io, inf = card(f, pad=14)
        io.pack(fill="x", pady=(px(10), 0))
        ttk.Label(inf, text=f"Mã máy:  {lic.machine_code()}", style="Card.TLabel", font=("Consolas", 10)
                  ).pack(anchor="w")
        ttk.Label(inf, text="Chức năng bản PRO", style="CardMuted.TLabel").pack(anchor="w", pady=(px(10), px(2)))
        for feat in lic.PRO_FEATURES:
            ttk.Label(inf, text=("✓  " if L.is_pro else "🔒  ") + feat, style="Card.TLabel").pack(anchor="w")
        ttk.Label(f, text=f"Dữ liệu (Key, mẫu tin, ghép nhóm, đã gửi, báo cáo, đăng nhập Zalo) lưu tại: {datadir.DATA_DIR}",
                  style="Muted.TLabel", wraplength=px(620)).pack(anchor="w", pady=(px(10), 0))
        ttk.Label(f, text=f"Lịch sử thay đổi: NHAT_KY_PHIEN_BAN.md  ·  © {datetime.date.today().year} {AUTHOR}",
                  style="Muted.TLabel").pack(anchor="w", pady=(px(2), 0))
        iconize(self)


class PrecheckWindow(tk.Toplevel):
    """v1.3: Bảng kiểm tra trước khi gửi — mỗi người nhận một dòng."""

    def __init__(self, parent, plans, unmatched, dry, on_ok):
        super().__init__(parent)
        self.title(f"Kiểm tra trước khi gửi – v{APP_VERSION}")
        w = min(px(1250), self.winfo_screenwidth() - 40)
        self.geometry(f"{w}x{min(px(640), self.winfo_screenheight() - 90)}+10+10")
        set_icon(self)
        self.transient(parent)
        self.on_ok = on_ok
        ready = [p for p in plans if not p["error"]]
        n_sent = sum(1 for p in plans if p.get("already_sent"))
        n_pdf = sum(len(p["files"]) for p in ready)

        hin, _ = dialog_head(self, "Kiểm tra lần cuối trước khi gửi")
        row = tk.Frame(hin, bg=C["surface"])
        row.pack(anchor="w", pady=(px(8), 0))
        mode = Chip(row, "accent" if dry else "err")
        mode.configure(text="CHẠY THỬ — không gửi thật" if dry else "GỬI THẬT")
        mode.set_active(True)
        mode.pack(side="left", padx=(0, px(10)))
        for tone, txt in (("ok", f"✓ Sẵn sàng  {len(ready)}  (kèm {n_pdf} file)"), ("neutral", f"Đã gửi trước đó  {n_sent}"),
                          ("err", f"✕ Bỏ qua do lỗi  {len(plans) - len(ready) - n_sent}")):
            Chip(row, tone).configure(text=txt)
            row.winfo_children()[-1].pack(side="left", padx=(0, px(6)))
        if unmatched:
            more = f" … và {len(unmatched) - 8} file khác" if len(unmatched) > 8 else ""
            tk.Label(hin, bg=C["surface"], fg=C["warn"], wraplength=px(1000), justify="left", font=font(9),
                     text=f"⚠ {len(unmatched)} file PDF trong thư mục không khớp với người nhận nào (có thể đặt sai tên, "
                          f"hoặc khách này không được chọn): " + ", ".join(unmatched[:8]) + more
                     ).pack(anchor="w", pady=(px(8), 0))
        bot = dialog_foot(self)
        b = ttk.Button(bot, text=f"{'Bắt đầu chạy thử' if dry else 'Bắt đầu gửi'}  ({len(ready)})  →",
                       style="Accent.TButton", command=self.ok)
        b.pack(side="right")
        ttk.Button(bot, text="Quay lại sửa", command=self.destroy).pack(side="right", padx=px(8))
        tk.Label(bot, text="Dòng lỗi được xếp lên đầu. Người nhận có lỗi sẽ được bỏ qua, không gửi.",
                 bg=C["surface"], fg=C["muted"], font=font(9)).pack(side="left")
        if not ready:
            b.config(state="disabled")

        wrap = ttk.Frame(self, padding=(px(20), px(12)))
        wrap.pack(fill="both", expand=True)
        outer, box = card(wrap, pad=8)
        outer.pack(fill="both", expand=True)
        cols = ("stt", "who", "zalo", "pdf", "data", "status")
        tree = ttk.Treeview(box, columns=cols, show="headings")
        for c, t, w in (("stt", "#", 35), ("who", "Người nhận", 230), ("zalo", "Nhóm Zalo", 200),
                        ("pdf", "File PDF", 190), ("data", "Dữ liệu trong tin", 150), ("status", "Trạng thái", 420)):
            tree.heading(c, text=t, anchor="w")
            tree.column(c, width=px(w), minwidth=px(w) // 2, anchor="w", stretch=(c == "status"))
        tree.tag_configure("bad", foreground=C["err"])
        tree.tag_configure("ok", foreground=C["ok"])
        tree.tag_configure("sent", foreground=C["muted"])
        # dòng lỗi lên trước để dễ thấy
        order = lambda x: (0 if x[1]["error"] and not x[1].get("already_sent") else 2 if x[1].get("already_sent") else 1)
        for i, p in sorted(enumerate(plans, 1), key=order):
            t = p["t"]
            tag = "sent" if p.get("already_sent") else ("bad" if p["error"] else "ok")
            status = ("⏭ " + p["error"]) if p.get("already_sent") else \
                (("❌ Bỏ qua: " + p["error"]) if p["error"] else "✅ Sẵn sàng")
            tree.insert("", "end", tags=(tag,), values=(
                i, t["label"] or t["search_name"] or t["raw_phone"], p["zalo"],
                ", ".join(os.path.basename(f) for f in p["files"]) or "—", p["data"],
                status))
        ysb = ttk.Scrollbar(box, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=ysb.set)
        tree.pack(side="left", fill="both", expand=True)
        ysb.pack(side="left", fill="y")
        iconize(self)
        self.grab_set()

    def ok(self):
        self.grab_release()
        self.destroy()
        self.on_ok()


def main():
    try:
        if sys.platform.startswith("win"):
            import ctypes
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(1)  # chữ nét trên màn hình độ phân giải cao
            except Exception:
                pass
        datadir.migrate_old_data()  # v1.9.1: chép dữ liệu cũ (nếu có) sang thư mục dữ liệu cố định
        App().mainloop()
    except Exception:
        err = traceback.format_exc()
        with open(datadir.path("loi.txt"), "w", encoding="utf-8") as f:
            f.write(err)
        try:
            messagebox.showerror("Lỗi", f"Ứng dụng gặp lỗi:\n{err[-800:]}\n\nChi tiết lưu ở file loi.txt")
        except Exception:
            print(err)


if __name__ == "__main__":
    main()
