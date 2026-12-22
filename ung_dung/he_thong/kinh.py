"""v1.14: vẽ hình "kính mềm" (bo góc tròn, viền sáng, bóng đổ mềm, ánh bóng) thành ảnh cho Tkinter.

Chỉ dùng tk.PhotoImage (không cần Pillow). Mọi ảnh được trộn sẵn với màu nền phía sau (không dùng trong suốt),
nên hiển thị giống nhau trên mọi máy Windows. Ảnh nhỏ được ttk kéo giãn kiểu 9 ô (giữ nguyên góc bo).
"""
import math
import tkinter as tk

_CACHE = {}


def _rgb(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _hex(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(v)))) for v in rgb)


def _mix(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def _sdf(px_, py_, x0, y0, x1, y1, r):
    """Khoảng cách có dấu từ điểm tới hình chữ nhật bo góc (âm = bên trong)."""
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    hx, hy = (x1 - x0) / 2 - r, (y1 - y0) / 2 - r
    qx, qy = abs(px_ - cx) - hx, abs(py_ - cy) - hy
    out = math.hypot(max(qx, 0), max(qy, 0))
    return out + min(max(qx, qy), 0) - r


def _cov(d):
    return 0.0 if d >= 0.5 else (1.0 if d <= -0.5 else 0.5 - d)


def rrect(w, h, r, fill, bg, border=None, bw=1, shadow=0, shadow_dy=0, shadow_alpha=0.10, shadow_color="#3A4A78",
          top=None, glow=None, master=None):
    """Ảnh w×h: nền `bg`, hình bo góc bán kính r (chừa lề `shadow` cho bóng đổ), màu `fill`
    (có `top` thì chuyển màu từ trên xuống), viền `border` dày bw, `glow` = vạch sáng mảnh phía trên (kính)."""
    key = (w, h, r, fill, bg, border, bw, shadow, shadow_dy, shadow_alpha, shadow_color, top, glow)
    if key in _CACHE:
        return _CACHE[key]
    B, F, BD = _rgb(bg), _rgb(fill), _rgb(border) if border else None
    T, SC, G = (_rgb(top) if top else None), _rgb(shadow_color), (_rgb(glow) if glow else None)
    x0, y0, x1, y1 = shadow, max(0, shadow - shadow_dy), w - shadow, h - shadow - shadow_dy
    if y0 < 0:
        y0 = 0
    rows = []
    for y in range(h):
        row = []
        py_ = y + 0.5
        t = 0 if y1 <= y0 else min(1, max(0, (py_ - y0) / (y1 - y0)))
        f = _mix(T, F, t) if T else F
        for x in range(w):
            px_ = x + 0.5
            c = B
            if shadow:
                ds = _sdf(px_, py_ - shadow_dy, x0, y0, x1, y1, r)
                if ds > -1:
                    a = shadow_alpha * math.exp(-(max(ds, 0) / (shadow * 0.55)) ** 2)
                    c = _mix(c, SC, a)
            d = _sdf(px_, py_, x0, y0, x1, y1, r)
            ca = _cov(d)
            if ca > 0:
                if BD:
                    c = _mix(c, BD, ca)
                    ci = _cov(d + bw)
                    c = _mix(c, f, ci)
                else:
                    c = _mix(c, f, ca)
                if G and ca > 0:  # vạch sáng 1px sát mép trên bên trong (cảm giác kính)
                    di = d + bw
                    if -1.6 < di <= -0.5 and py_ < y0 + r + 1:
                        c = _mix(c, G, 0.55)
            row.append(_hex(c))
        rows.append("{" + " ".join(row) + "}")
    img = tk.PhotoImage(master=master, width=w, height=h)
    img.put(" ".join(rows))
    _CACHE[key] = img
    return img


def circle(d, fill, bg, master=None, border=None):
    return rrect(d, d, d / 2, fill, bg, border=border, master=master)


def hgradient(w, h, left, right, master=None):
    """Dải chuyển màu ngang (vẽ 1 dòng rồi lặp xuống)."""
    key = ("hg", w, h, left, right)
    if key in _CACHE:
        return _CACHE[key]
    L, R = _rgb(left), _rgb(right)
    row = "{" + " ".join(_hex(_mix(L, R, x / max(1, w - 1))) for x in range(w)) + "}"
    img = tk.PhotoImage(master=master, width=w, height=h)
    img.put(row, to=(0, 0, w, h))
    _CACHE[key] = img
    return img


def color_at(left, right, t):
    return _hex(_mix(_rgb(left), _rgb(right), max(0.0, min(1.0, t))))
