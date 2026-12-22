"""v1.15: Vẽ biểu tượng ứng dụng mới (kính mềm) + bộ biểu tượng nét mảnh trong ứng dụng.

Chỉ chạy trên máy tác giả (cần Pillow). Ứng dụng chỉ dùng các file PNG/ICO đã vẽ sẵn:
  icon.ico / icon.png / icon_pro.ico / icon_pro.png   và   bieu_tuong/<tên>_<cỡ>.png (+ _w trắng, _a xanh)
Chạy:  python tao_bieu_tuong.py [--mau]   (--mau: chỉ xuất ảnh xem trước vào thư mục hiện hành)
"""
import math
import os
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
S = 1024  # cỡ vẽ biểu tượng ứng dụng


# ---------------------------------------------------------------- tiện ích
def lerp(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(len(a)))


def diag_gradient(size, c1, c2, angle=135):
    """Chuyển màu theo đường chéo (c1 góc trên trái -> c2 góc dưới phải)."""
    w, h = size
    g = Image.new("RGB", (256, 1))
    for x in range(256):
        g.putpixel((x, 0), lerp(c1, c2, x / 255))
    g = g.resize((w * 2, h * 2), Image.BILINEAR).rotate(-(angle - 90), resample=Image.BICUBIC)
    left, top = (g.width - w) // 2, (g.height - h) // 2
    return g.crop((left, top, left + w, top + h))


def squircle_mask(size, radius_ratio=0.235, inset=0):
    m = Image.new("L", (size, size), 0)
    ImageDraw.Draw(m).rounded_rectangle([inset, inset, size - 1 - inset, size - 1 - inset],
                                        radius=int(size * radius_ratio), fill=255)
    return m


def plane_polys(cx, cy, s):
    """Máy bay giấy (hướng lên phải). s = cỡ. Trả về (cánh sáng, cánh tối, nếp gấp)."""
    pts = lambda arr: [(cx + x * s, cy + y * s) for x, y in arr]
    tip, left, tail, fold = (0.42, -0.40), (-0.46, 0.02), (0.02, 0.44), (-0.04, 0.10)
    return (pts([tip, left, fold]), pts([tip, fold, tail]), pts([fold, (-0.02, 0.30), (0.08, 0.20)]))


def soft_shadow(mask, offset=(0, 18), blur=28, alpha=90):
    sh = Image.new("RGBA", mask.size, (20, 30, 80, 0))
    a = mask.point(lambda v: v * alpha // 255)
    sh.putalpha(a)
    sh = sh.filter(ImageFilter.GaussianBlur(blur))
    out = Image.new("RGBA", mask.size, (0, 0, 0, 0))
    out.paste(sh, offset, sh)
    return out


def glass_highlight(size, mask):
    """Vệt sáng kính: elip trắng mờ phía trên, cắt theo hình nền."""
    hl = Image.new("L", (size, size), 0)
    ImageDraw.Draw(hl).ellipse([-size * 0.25, -size * 0.62, size * 1.05, size * 0.46], fill=70)
    hl = hl.filter(ImageFilter.GaussianBlur(size * 0.02))
    hl = ImageChops.multiply(hl, mask)
    layer = Image.new("RGBA", (size, size), (255, 255, 255, 0))
    layer.putalpha(hl)
    return layer


# ---------------------------------------------------------------- 3 mẫu biểu tượng ứng dụng
def app_icon(variant="A", pro=False):
    sz = S
    canvas = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    m = squircle_mask(sz, inset=int(sz * 0.06))
    canvas.alpha_composite(soft_shadow(m, offset=(0, int(sz * 0.02)), blur=int(sz * 0.03), alpha=70))
    if variant == "C":  # nền trắng kính, máy bay chuyển màu
        bg = Image.new("RGBA", (sz, sz), (250, 251, 255, 255))
        tint = diag_gradient((sz, sz), (232, 242, 255), (241, 235, 255))
        bg = Image.composite(tint.convert("RGBA"), bg, m)
    else:
        bg = diag_gradient((sz, sz), (38, 128, 255), (124, 92, 255)).convert("RGBA")
    base = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    base.paste(bg, (0, 0), m)
    canvas.alpha_composite(base)
    d = ImageDraw.Draw(canvas)
    cx, cy = sz / 2, sz / 2
    if variant == "A":  # máy bay trắng lớn, bóng đổ nhẹ
        p1, p2, p3 = plane_polys(cx - sz * 0.01, cy + sz * 0.01, sz * 0.66)
        pm = Image.new("L", (sz, sz), 0)
        ImageDraw.Draw(pm).polygon(p1 + p2, fill=255)
        canvas.alpha_composite(soft_shadow(pm, offset=(0, int(sz * 0.018)), blur=int(sz * 0.02), alpha=80))
        d.polygon(p1, fill=(255, 255, 255, 255))
        d.polygon(p2, fill=(222, 230, 255, 255))
        d.polygon(p3, fill=(200, 212, 250, 255))
    elif variant == "B":  # bong bóng kính mờ + máy bay xanh
        bb = [sz * 0.20, sz * 0.22, sz * 0.80, sz * 0.70]
        bm = Image.new("L", (sz, sz), 0)
        bd = ImageDraw.Draw(bm)
        bd.rounded_rectangle(bb, radius=int(sz * 0.16), fill=255)
        bd.polygon([(sz * 0.30, sz * 0.64), (sz * 0.25, sz * 0.82), (sz * 0.46, sz * 0.68)], fill=255)
        canvas.alpha_composite(soft_shadow(bm, offset=(0, int(sz * 0.015)), blur=int(sz * 0.02), alpha=70))
        bubble = Image.new("RGBA", (sz, sz), (255, 255, 255, 235))
        bl = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
        bl.paste(bubble, (0, 0), bm)
        canvas.alpha_composite(bl)
        p1, p2, p3 = plane_polys(cx, cy - sz * 0.045, sz * 0.40)
        d.polygon(p1, fill=(30, 118, 255, 255))
        d.polygon(p2, fill=(92, 84, 240, 255))
        d.polygon(p3, fill=(70, 70, 210, 255))
    else:  # C: máy bay chuyển màu xanh -> tím trên nền sáng
        p1, p2, p3 = plane_polys(cx - sz * 0.01, cy + sz * 0.01, sz * 0.62)
        pm = Image.new("L", (sz, sz), 0)
        ImageDraw.Draw(pm).polygon(p1, fill=255)
        pm2 = Image.new("L", (sz, sz), 0)
        ImageDraw.Draw(pm2).polygon(p2 + p3, fill=255)
        canvas.alpha_composite(soft_shadow(Image.composite(pm, pm2, pm), offset=(0, int(sz * 0.02)),
                                           blur=int(sz * 0.025), alpha=90))
        g1 = diag_gradient((sz, sz), (40, 135, 255), (110, 95, 255)).convert("RGBA")
        g2 = diag_gradient((sz, sz), (28, 92, 220), (88, 66, 210)).convert("RGBA")
        canvas.paste(g1, (0, 0), pm)
        canvas.paste(g2, (0, 0), pm2)
        # viền sáng mảnh quanh nền
        ImageDraw.Draw(canvas).rounded_rectangle([sz * 0.06, sz * 0.06, sz * 0.94 - 1, sz * 0.94 - 1],
                                                 radius=int(sz * 0.235), outline=(255, 255, 255, 200),
                                                 width=int(sz * 0.006))
    if variant != "C":
        canvas.alpha_composite(glass_highlight(sz, m))
        ImageDraw.Draw(canvas).rounded_rectangle([sz * 0.06, sz * 0.06, sz * 0.94 - 1, sz * 0.94 - 1],
                                                 radius=int(sz * 0.235), outline=(255, 255, 255, 70),
                                                 width=int(sz * 0.008))
    if pro:
        canvas = add_pro_badge(canvas)
    return canvas


def add_pro_badge(img):
    """Huy hiệu vàng ánh kim (ngôi sao) ở góc dưới phải."""
    sz = img.width
    r = sz * 0.17
    cx, cy = sz * 0.80, sz * 0.80
    lay = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    cm = Image.new("L", (sz, sz), 0)
    ImageDraw.Draw(cm).ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    lay.alpha_composite(soft_shadow(cm, offset=(0, int(sz * 0.012)), blur=int(sz * 0.015), alpha=110))
    gold = diag_gradient((sz, sz), (255, 226, 120), (232, 150, 20)).convert("RGBA")
    g = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    g.paste(gold, (0, 0), cm)
    lay.alpha_composite(g)
    d = ImageDraw.Draw(lay)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 255, 255, 255), width=int(sz * 0.018))
    star = []
    for k in range(10):
        a = -math.pi / 2 + k * math.pi / 5
        rr = r * (0.58 if k % 2 == 0 else 0.25)
        star.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    d.polygon(star, fill=(255, 255, 255, 255))
    out = img.copy()
    out.alpha_composite(lay)
    return out


# ---------------------------------------------------------------- bộ biểu tượng nét mảnh (lưới 24)
def _icon_draw(name, size, color, scale=8):
    """Vẽ biểu tượng `name` trên lưới 24×24 (phóng `scale` lần để khử răng cưa) -> ảnh size×size."""
    N = 24 * scale
    img = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    w = int(1.8 * scale)
    col = color + (255,)
    P = lambda *pts: [(x * scale, y * scale) for x, y in pts]

    def line(*pts, width=w):
        pts = P(*pts)
        d.line(pts, fill=col, width=width, joint="curve")
        for x, y in (pts[0], pts[-1]):
            d.ellipse([x - width / 2, y - width / 2, x + width / 2, y + width / 2], fill=col)

    def rrect(x0, y0, x1, y1, r, fill=False):
        d.rounded_rectangle(P((x0, y0), (x1, y1)), radius=r * scale, outline=None if fill else col,
                            fill=col if fill else None, width=w)

    def circle(cx, cy, r, fill=False):
        d.ellipse(P((cx - r, cy - r), (cx + r, cy + r)), outline=None if fill else col,
                  fill=col if fill else None, width=w)

    def arc(cx, cy, r, a0, a1):
        d.arc(P((cx - r, cy - r), (cx + r, cy + r)), a0, a1, fill=col, width=w)

    if name == "file":          # tài liệu có góc gấp + dòng kẻ
        line((14, 3), (6.5, 3), (5, 4.5), (5, 19.5), (6.5, 21), (17.5, 21), (19, 19.5), (19, 8), (14, 3))
        line((14, 3), (14, 8), (19, 8))
        line((8.5, 13), (15.5, 13))
        line((8.5, 16.5), (13, 16.5))
    elif name == "folder":
        line((3, 7), (3, 18), (4.5, 19.5), (19.5, 19.5), (21, 18), (21, 9.5), (19.5, 8), (12, 8), (10, 5.5),
             (4.5, 5.5), (3, 7))
    elif name == "gear":        # bánh răng 6 răng, gọn ở cỡ nhỏ
        circle(12, 12, 2.8)
        for k in range(6):
            a = k * math.pi / 3 + math.pi / 6
            line((12 + 6.4 * math.cos(a), 12 + 6.4 * math.sin(a)), (12 + 9 * math.cos(a), 12 + 9 * math.sin(a)),
                 width=int(2.6 * scale))
        circle(12, 12, 6.6)
    elif name == "link":
        d.rounded_rectangle(P((2.5, 8.5), (13, 15.5)), radius=3.5 * scale, outline=col, width=w)
        d.rounded_rectangle(P((11, 8.5), (21.5, 15.5)), radius=3.5 * scale, outline=col, width=w)
        d.rectangle(P((10.2, 9.6), (13.8, 14.4)), fill=(0, 0, 0, 0))
        line((8.5, 12), (15.5, 12))
    elif name == "search":
        circle(10.5, 10.5, 6.5)
        line((15.5, 15.5), (20.5, 20.5))
    elif name == "more":
        for x in (5.5, 12, 18.5):
            circle(x, 12, 1.6, fill=True)
    elif name == "help":
        circle(12, 12, 9)
        arc(12, 9.6, 2.8, 180, 360)
        line((14.8, 9.6), (14.6, 10.6), (12, 12.6), (12, 14))
        circle(12, 17, 1.1, fill=True)
    elif name == "star":
        pts = []
        for k in range(10):
            a = -math.pi / 2 + k * math.pi / 5
            r = 9 if k % 2 == 0 else 4.1
            pts.append((12 + r * math.cos(a), 12.6 + r * math.sin(a)))
        line(*(pts + [pts[0]]))
    elif name == "user":
        circle(12, 8, 4)
        arc(12, 21, 7.5, 200, 340)
    elif name == "users":
        circle(9, 8.5, 3.5)
        arc(9, 20.5, 6.5, 200, 340)
        arc(16, 8.5, 3.2, 290, 110)
        arc(16, 20, 6, 250, 340)
    elif name == "friends":     # hai bong bóng chat chồng nhau
        line((4, 13), (4, 6.5), (5.5, 5), (14.5, 5), (16, 6.5), (16, 11.5), (14.5, 13), (8, 13), (5, 15.5), (5, 13))
        line((18.5, 9.5), (20, 11), (20, 17.5), (19, 17.5), (19, 19.5), (16.5, 17.5), (11, 17.5), (9.5, 16))
    elif name == "send":        # máy bay giấy nét
        line((21, 3), (3, 10.5), (10, 13.5), (13.5, 21), (21, 3))
        line((21, 3), (10, 13.5))
    elif name == "export":
        line((12, 15), (12, 3.5))
        line((7.5, 8), (12, 3.5), (16.5, 8))
        line((4, 13), (4, 19), (5.5, 20.5), (18.5, 20.5), (20, 19), (20, 13))
    elif name == "close":
        line((6.5, 6.5), (17.5, 17.5))
        line((17.5, 6.5), (6.5, 17.5))
    elif name == "download":
        line((12, 3.5), (12, 14.5))
        line((7.5, 10), (12, 14.5), (16.5, 10))
        line((4, 15), (4, 19), (5.5, 20.5), (18.5, 20.5), (20, 19), (20, 15))
    elif name == "refresh":
        arc(12, 12, 7.5, 210, 520)
        line((4.2, 5.5), (5.6, 8.4), (8.6, 7.4))
    elif name == "lock":
        rrect(5, 10.5, 19, 20.5, 2.2)
        arc(12, 10.5, 4.3, 180, 360)
        line((7.7, 10.5), (7.7, 9.8))
        line((16.3, 10.5), (16.3, 9.8))
        circle(12, 15.2, 1.2, fill=True)
    elif name == "mail":
        rrect(3, 5.5, 21, 18.5, 2.2)
        line((3.8, 7), (12, 13), (20.2, 7))
    elif name == "copy":
        rrect(8.5, 8.5, 20, 20, 2.2)
        line((15.5, 8.5), (15.5, 5.5), (14, 4), (5.5, 4), (4, 5.5), (4, 14), (5.5, 15.5), (8.5, 15.5))
    elif name == "plus":
        line((12, 5), (12, 19))
        line((5, 12), (19, 12))
    elif name == "minus":
        line((5, 12), (19, 12))
    elif name == "stop":
        rrect(6.5, 6.5, 17.5, 17.5, 2, fill=True)
    elif name == "arrow_right":
        line((4.5, 12), (19, 12))
        line((13.5, 6.5), (19, 12), (13.5, 17.5))
    elif name == "arrow_left":
        line((19.5, 12), (5, 12))
        line((10.5, 6.5), (5, 12), (10.5, 17.5))
    elif name == "check":
        line((4.5, 12.5), (9.5, 17.5), (19.5, 6.5))
    elif name == "filter":
        line((4, 7), (20, 7))
        line((7, 12), (17, 12))
        line((10, 17), (14, 17))
    elif name == "sliders":
        line((4, 7), (20, 7)); circle(9, 7, 2.2, fill=True)
        line((4, 12), (20, 12)); circle(15, 12, 2.2, fill=True)
        line((4, 17), (20, 17)); circle(8, 17, 2.2, fill=True)
    elif name == "eye":         # mắt hình hạt hạnh nhân
        top = [(3 + 18 * t / 20, 12 - 6 * math.sin(math.pi * t / 20)) for t in range(21)]
        bot = [(3 + 18 * t / 20, 12 + 6 * math.sin(math.pi * t / 20)) for t in range(21)]
        line(*top)
        line(*bot)
        circle(12, 12, 2.8)
    elif name == "save":
        line((5, 4), (16, 4), (20, 8), (20, 19), (18.5, 20.5), (5.5, 20.5), (4, 19), (4, 5.5), (5, 4))
        rrect(8, 13.5, 16, 20.5, 1)
        line((8, 4), (8, 8.5), (14, 8.5), (14, 4))
    elif name == "braces":
        line((9, 4), (7.5, 4), (6.5, 5), (6.5, 10), (5, 12), (6.5, 14), (6.5, 19), (7.5, 20), (9, 20))
        line((15, 4), (16.5, 4), (17.5, 5), (17.5, 10), (19, 12), (17.5, 14), (17.5, 19), (16.5, 20), (15, 20))
    elif name == "chevron_down":
        line((6.5, 9.5), (12, 15), (17.5, 9.5))
    elif name == "chevron_right":
        line((9.5, 6.5), (15, 12), (9.5, 17.5))
    elif name == "info":
        circle(12, 12, 9)
        line((12, 11), (12, 16.5))
        circle(12, 7.8, 1.1, fill=True)
    elif name == "warn":
        line((12, 3.8), (21, 19.5), (3, 19.5), (12, 3.8))
        line((12, 9.5), (12, 14))
        circle(12, 16.9, 1.1, fill=True)
    elif name == "image":
        rrect(3, 5, 21, 19, 2.2)
        circle(8.5, 10, 1.7)
        line((3.8, 17.5), (9.5, 12.5), (13, 15.5), (16, 13), (20.2, 16.8))
    elif name == "sparkle":     # biểu tượng màn hình chào
        for (cx, cy, r) in ((12, 12, 8),):
            pts = [(cx, cy - r), (cx + r * 0.25, cy - r * 0.25), (cx + r, cy), (cx + r * 0.25, cy + r * 0.25),
                   (cx, cy + r), (cx - r * 0.25, cy + r * 0.25), (cx - r, cy), (cx - r * 0.25, cy - r * 0.25)]
            line(*(pts + [pts[0]]))
    else:
        raise KeyError(name)
    return img.resize((size, size), Image.LANCZOS)


ICONS = ["file", "folder", "gear", "link", "search", "more", "help", "star", "user", "users", "friends", "send",
         "export", "download", "refresh", "lock", "mail", "copy", "plus", "minus", "stop", "arrow_right", "arrow_left", "check",
         "sliders", "eye", "save", "braces", "chevron_down", "chevron_right", "info", "warn", "image", "sparkle", "close"]
TONES = {"": (95, 107, 126), "_w": (255, 255, 255), "_a": (0, 82, 204), "_g": (138, 90, 0), "_o": (180, 83, 9)}
TONE_FILE = {"": "xam", "_w": "trang", "_a": "xanh", "_g": "vang", "_o": "cam"}
SIZES = (16, 20, 24, 32)


def export_sprites(out_dir):
    """Mỗi (màu, cỡ) là 1 ảnh ghép ngang theo thứ tự ICONS -> bieu_tuong/<màu>_<cỡ>.png (ứng dụng tự cắt)."""
    os.makedirs(out_dir, exist_ok=True)
    for suf, col in TONES.items():
        for size in SIZES:
            sheet = Image.new("RGBA", (size * len(ICONS), size), (0, 0, 0, 0))
            for k, name in enumerate(ICONS):
                sheet.alpha_composite(_icon_draw(name, size, col), (k * size, 0))
            sheet.save(os.path.join(out_dir, f"{TONE_FILE[suf]}_{size}.png"), optimize=True)
    with open(os.path.join(out_dir, "danh_sach.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(ICONS) + "\n")


def export_icons(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    for name in ICONS:
        for size in (16, 20, 24, 32):
            for suf, col in TONES.items():
                _icon_draw(name, size, col).save(os.path.join(out_dir, f"{name}{suf}_{size}.png"))


def export_app_icons(variant="A"):
    for pro, base in ((False, "icon"), (True, "icon_pro")):
        img = app_icon(variant, pro=pro)
        img.resize((256, 256), Image.LANCZOS).save(os.path.join(HERE, base + ".png"))
        img.resize((256, 256), Image.LANCZOS).save(
            os.path.join(HERE, base + ".ico"),
            sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)])


def preview(out):
    """Ảnh xem trước: 3 mẫu biểu tượng ứng dụng (nhiều cỡ, nền sáng/tối) + bộ biểu tượng nhỏ."""
    from PIL import ImageFont
    W, H = 1600, 1180
    sheet = Image.new("RGB", (W, H), (238, 242, 250))
    d = ImageDraw.Draw(sheet)

    def fnt(sz, bold=False):
        for n in (("Inter-Bold.ttf", "DejaVuSans-Bold.ttf") if bold else ("Inter-Regular.ttf", "DejaVuSans.ttf")):
            try:
                return ImageFont.truetype(n, sz)
            except OSError:
                pass
        return ImageFont.load_default()
    d.text((40, 28), "Biểu tượng ứng dụng — 3 mẫu", font=fnt(30, True), fill=(28, 36, 48))
    for i, (v, title) in enumerate((("A", "A · Kính xanh tím, máy bay trắng"), ("B", "B · Bong bóng kính + máy bay xanh"),
                                    ("C", "C · Nền sáng, máy bay chuyển màu"))):
        x0 = 40 + i * 520
        d.rounded_rectangle([x0, 80, x0 + 490, 560], radius=24, fill=(255, 255, 255))
        d.text((x0 + 20, 96), title, font=fnt(20, True), fill=(28, 36, 48))
        big = app_icon(v).resize((220, 220), Image.LANCZOS)
        sheet.paste(big, (x0 + 20, 140), big)
        pro = app_icon(v, pro=True).resize((150, 150), Image.LANCZOS)
        sheet.paste(pro, (x0 + 280, 140), pro)
        d.text((x0 + 300, 296), "bản PRO", font=fnt(16), fill=(107, 118, 134))
        # cỡ nhỏ trên nền sáng & tối (thanh tác vụ)
        d.rounded_rectangle([x0 + 20, 390, x0 + 470, 450], radius=12, fill=(243, 245, 249))
        d.rounded_rectangle([x0 + 20, 465, x0 + 470, 525], radius=12, fill=(32, 34, 40))
        xx = x0 + 34
        for s in (16, 24, 32, 48):
            ic = app_icon(v).resize((s, s), Image.LANCZOS)
            sheet.paste(ic, (xx, 420 - s // 2), ic)
            sheet.paste(ic, (xx, 495 - s // 2), ic)
            xx += s + 40
        d.text((x0 + 300, 410), "16 · 24 · 32 · 48 px", font=fnt(15), fill=(107, 118, 134))
    d.text((40, 600), "Bộ biểu tượng nhỏ trong ứng dụng (nét mảnh, 24 px — xám / xanh / trắng trên nút xanh)",
           font=fnt(24, True), fill=(28, 36, 48))
    d.rounded_rectangle([40, 650, W - 40, H - 40], radius=24, fill=(255, 255, 255))
    labels = {"close": "đóng", "download": "tải về", "file": "file Excel", "folder": "thư mục", "gear": "cài đặt", "link": "ghép", "search": "tìm",
              "more": "thêm", "help": "hỗ trợ", "star": "PRO", "user": "khách", "users": "nhóm", "friends": "bạn bè",
              "send": "gửi", "export": "xuất", "refresh": "làm mới", "lock": "khóa", "mail": "thư", "copy": "sao chép",
              "plus": "thêm", "minus": "bớt", "stop": "dừng", "arrow_right": "tiếp", "arrow_left": "quay lại",
              "check": "xong", "sliders": "tùy chọn", "eye": "xem", "save": "lưu", "braces": "trường",
              "chevron_down": "mở", "chevron_right": "sang", "info": "thông tin", "warn": "cảnh báo",
              "image": "ảnh", "sparkle": "chào"}
    cols = 11
    for k, name in enumerate(ICONS):
        r, c = divmod(k, cols)
        x, y = 70 + c * 138, 680 + r * 150
        ic = _icon_draw(name, 32, TONES[""])
        sheet.paste(ic, (x + 34, y), ic)
        ica = _icon_draw(name, 24, TONES["_a"])
        sheet.paste(ica, (x + 18, y + 48), ica)
        d.rounded_rectangle([x + 52, y + 44, x + 88, y + 76], radius=10, fill=(10, 108, 255))
        icw = _icon_draw(name, 20, TONES["_w"])
        sheet.paste(icw, (x + 60, y + 50), icw)
        d.text((x + 50 - len(labels[name]) * 4, y + 88), labels[name], font=fnt(15), fill=(107, 118, 134))
    sheet.save(out)


if __name__ == "__main__":
    if "--mau" in sys.argv:
        preview(os.path.join(os.getcwd(), "mau_bieu_tuong.png"))
        print("Đã xuất mau_bieu_tuong.png")
    else:
        v = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--kieu=")), "A")
        export_app_icons(v)
        export_sprites(os.path.join(HERE, "bieu_tuong"))
        print("Đã xuất icon.ico/png, icon_pro.ico/png và thư mục bieu_tuong/")
