"""Tao anh vuong 1080x1080 cho bai dang Vinacotrade.

Bo cuc:
  - Anh minh hoa (Pixabay) tran phia tren, logo trang o goc trai; khong co anh thi dung nen do hoa tiet
  - Khoi do phia duoi: nhan vang (LOGISTICS NEWS / VIETNAM SOURCING), tieu de chu trang, dong lien he
"""
import io
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

ASSETS = Path(__file__).parent / "assets"
W = H = 1080
RED = (200, 16, 30)
RED_DARK = (150, 8, 20)
YELLOW = (255, 190, 20)
WHITE = (255, 255, 255)

PHOTO_BOTTOM = 660
PAD = 60


def _font(name, size):
    return ImageFont.truetype(str(ASSETS / f"Poppins-{name}.ttf"), size)


def _wrap(draw, text, font, max_w):
    lines, cur = [], ""
    for word in text.split():
        test = (cur + " " + word).strip()
        if draw.textlength(test, font=font) <= max_w:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def _fit_headline(draw, text, max_w, max_h):
    for size in range(62, 32, -2):
        f = _font("Bold", size)
        lines = _wrap(draw, text, f, max_w)
        line_h = int(size * 1.22)
        if len(lines) * line_h <= max_h and all(draw.textlength(l, font=f) <= max_w for l in lines):
            return f, lines, line_h
    f = _font("Bold", 34)
    lines = _wrap(draw, text, f, max_w)[:4]
    return f, lines, int(34 * 1.22)


def _download(url):
    try:
        r = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
        return Image.open(io.BytesIO(r.content)).convert("RGB")
    except Exception as e:
        print(f"[!] Khong tai duoc anh: {e}", flush=True)
        return None


def _pattern_bg(w, h):
    """Nen do co soc cheo khi khong co anh."""
    bg = Image.new("RGB", (w, h), RED_DARK)
    d = ImageDraw.Draw(bg)
    for x in range(-h, w, 70):
        d.line([(x, h), (x + h, 0)], fill=(170, 12, 26), width=22)
    return bg


# ---------------------------------------------------------------- icon footer
def _icon(kind, size, color=WHITE):
    """Ve icon trang (ve o 4x roi thu nho cho min). Co the thay bang file assets/icon_<kind>.png."""
    custom = ASSETS / f"icon_{kind}.png"
    if custom.exists():
        ic = Image.open(custom).convert("RGBA")
        return ic.resize((size, size), Image.LANCZOS)
    S = size * 4
    ic = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(ic)
    w = max(4, S // 12)
    if kind == "web":  # qua dia cau
        m = w
        d.ellipse([m, m, S - m, S - m], outline=color, width=w)
        d.ellipse([S * 0.3, m, S * 0.7, S - m], outline=color, width=w)
        d.line([(m, S / 2), (S - m, S / 2)], fill=color, width=w)
        d.line([(S * 0.14, S * 0.3), (S * 0.86, S * 0.3)], fill=color, width=w)
        d.line([(S * 0.14, S * 0.7), (S * 0.86, S * 0.7)], fill=color, width=w)
    elif kind == "whatsapp":  # bong chat + ong nghe
        m = w
        d.ellipse([m, m, S - m, S - m], outline=color, width=w)
        d.polygon([(S * 0.12, S * 0.66), (S * 0.04, S * 0.97), (S * 0.36, S * 0.88)], fill=color)
        cx, cy, r = S * 0.5, S * 0.5, S * 0.2
        d.arc([cx - r, cy - r, cx + r, cy + r], start=100, end=260, fill=color, width=int(w * 1.4))
        d.arc([cx - r, cy - r, cx + r, cy + r], start=95, end=265, fill=color, width=int(w * 0.6))
        for ang in (100, 260):
            import math
            x = cx + r * math.cos(math.radians(ang)) + (S * 0.05 if ang == 100 else S * 0.05)
            y = cy + r * math.sin(math.radians(ang))
            e = S * 0.085
            d.rounded_rectangle([x - e, y - e * 0.75, x + e, y + e * 0.75], radius=e * 0.5, fill=color)
    elif kind == "email":  # phong bi
        m = w
        top, bot = S * 0.2, S * 0.8
        d.rounded_rectangle([m, top, S - m, bot], radius=S // 14, outline=color, width=w)
        d.line([(m + w, top + w), (S / 2, S * 0.55), (S - m - w, top + w)], fill=color, width=w, joint="curve")
    return ic.resize((size, size), Image.LANCZOS)


def _draw_footer(img, d, brand, y_center):
    site = brand["website"].replace("https://", "").replace("http://", "").rstrip("/")
    items = [("web", site), ("whatsapp", brand["whatsapp"]), ("email", brand["email"])]
    size = 27
    while True:
        f = _font("Medium", size)
        ic = int(size * 1.15)
        gap_icon, gap_item = int(size * 0.4), int(size * 1.5)
        total = sum(ic + gap_icon + d.textlength(t, font=f) for _, t in items) + gap_item * (len(items) - 1)
        if total <= W - 2 * PAD or size <= 18:
            break
        size -= 1
    x = (W - total) / 2
    for kind, text in items:
        icon = _icon(kind, ic)
        img.paste(icon, (int(x), int(y_center - ic / 2)), icon)
        x += ic + gap_icon
        d.text((x, y_center), text, font=f, fill=WHITE, anchor="lm")
        x += d.textlength(text, font=f) + gap_item


def build_image(headline, label, brand, photo_url=None):
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)

    # --- anh minh hoa (tran tu tren xuong)
    photo = _download(photo_url) if photo_url else None
    if photo:
        photo = ImageOps.fit(photo, (W, PHOTO_BOTTOM), Image.LANCZOS, centering=(0.5, 0.45))
    else:
        photo = _pattern_bg(W, PHOTO_BOTTOM)
    img.paste(photo, (0, 0))

    # --- lop toi goc trai tren de logo trang luon noi ro
    shade = Image.new("L", (W, PHOTO_BOTTOM), 0)
    sd = ImageDraw.Draw(shade)
    sd.ellipse([-500, -380, 700, 360], fill=125)
    shade = shade.filter(ImageFilter.GaussianBlur(140))
    img.paste(Image.new("RGB", (W, PHOTO_BOTTOM), (0, 0, 0)), (0, 0), shade)

    # --- logo trang goc trai
    logo = Image.open(ASSETS / "logo_white.png").convert("RGBA")
    lw_ = 360
    logo = logo.resize((lw_, int(logo.height * lw_ / logo.width)), Image.LANCZOS)
    img.paste(logo, (44, 44), logo)

    # --- khoi do
    d.rectangle([0, PHOTO_BOTTOM, W, H], fill=RED)
    d.rectangle([0, PHOTO_BOTTOM, W, PHOTO_BOTTOM + 6], fill=YELLOW)

    # nhan vang nam vat ngang mep anh / khoi do
    fl = _font("Bold", 24)
    lw = d.textlength(label, font=fl)
    y = PHOTO_BOTTOM - 20
    d.rounded_rectangle([PAD, y, PAD + lw + 40, y + 48], radius=24, fill=YELLOW)
    d.text((PAD + 20, y + 24), label, font=fl, fill=RED_DARK, anchor="lm")

    # tieu de
    top = y + 74
    bottom_limit = H - 112
    f, lines, line_h = _fit_headline(d, headline, W - 2 * PAD, bottom_limit - top)
    top += max(0, (bottom_limit - top - len(lines) * line_h) // 2 - 6)
    for i, line in enumerate(lines):
        d.text((PAD, top + i * line_h), line, font=f, fill=WHITE)

    # dong lien he (icon + chu)
    d.line([(PAD, H - 92), (W - PAD, H - 92)], fill=(235, 120, 120), width=2)
    _draw_footer(img, d, brand, H - 46)

    out = io.BytesIO()
    img.save(out, "JPEG", quality=92)
    return out.getvalue()
