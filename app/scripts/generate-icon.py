#!/usr/bin/env python3
"""Generate launcher icons for OCR Arab (Android adaptive, legacy, monochrome, Play Store, web)."""

import math
import os
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
RES_DIR = ROOT / "android" / "app" / "src" / "main" / "res"
ASSETS_DIR = ROOT / "assets"
PUBLIC_DIR = ROOT / "public"

FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Baghdad.ttc",
    "/System/Library/Fonts/Supplemental/DecoTypeNaskh.ttc",
    "/System/Library/Fonts/GeezaPro.ttc",
]

MIPMAP_DENSITIES = {
    "mdpi": (48, 108),
    "hdpi": (72, 162),
    "xhdpi": (96, 216),
    "xxhdpi": (144, 324),
    "xxxhdpi": (192, 432),
}


def find_arabic_font() -> str:
    for candidate in FONT_CANDIDATES:
        if os.path.exists(candidate):
            return candidate
    raise FileNotFoundError("No supported Arabic calligraphy font found on this machine.")


def make_radial_bg(size: int, c_center=(29, 111, 63), c_mid=(20, 83, 45), c_edge=(12, 54, 29)) -> Image.Image:
    """Create a smooth radial emerald background matching --accent (#14532d)."""
    # Compute at 512 and upscale smoothly for speed + zero banding
    work = 512
    img = Image.new("RGBA", (work, work))
    px = img.load()
    cx = cy = work / 2.0
    max_d = math.hypot(cx, cy)
    for y in range(work):
        dy = y - cy
        for x in range(work):
            dx = x - cx
            d = min(1.0, math.hypot(dx, dy) / (max_d * 0.96))
            if d < 0.55:
                t = (d / 0.55) ** 1.4
                r = int(c_center[0] * (1 - t) + c_mid[0] * t)
                g = int(c_center[1] * (1 - t) + c_mid[1] * t)
                b = int(c_center[2] * (1 - t) + c_mid[2] * t)
            else:
                t = ((d - 0.55) / 0.45) ** 1.3
                r = int(c_mid[0] * (1 - t) + c_edge[0] * t)
                g = int(c_mid[1] * (1 - t) + c_edge[1] * t)
                b = int(c_mid[2] * (1 - t) + c_edge[2] * t)
            px[x, y] = (r, g, b, 255)
    return img.resize((size, size), Image.Resampling.BICUBIC)


def draw_rub_el_hizb(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, color, width: int) -> None:
    for angle_deg in (0, 45):
        a = math.radians(angle_deg)
        pts = []
        for k in range(4):
            th = a + math.radians(45 + 90 * k)
            pts.append((cx + r * math.cos(th), cy + r * math.sin(th)))
        pts.append(pts[0])
        draw.line(pts, fill=color, width=width, joint="curve")


def render_background(size: int) -> Image.Image:
    bg = make_radial_bg(size)
    orn = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    od = ImageDraw.Draw(orn)
    # Subtle Rub-el-Hizb geometric linework centered in visible area
    draw_rub_el_hizb(od, size / 2, size / 2, size * 0.295, (234, 193, 98, 26), max(2, int(size * 0.0035)))
    draw_rub_el_hizb(od, size / 2, size / 2, size * 0.252, (234, 193, 98, 18), max(2, int(size * 0.0028)))
    return Image.alpha_composite(bg, orn)


def make_brackets_mask(size: int, margin: int, corner_len: int, stroke: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(mask)
    x0, y0 = margin, margin
    x1, y1 = size - margin, size - margin
    d.rounded_rectangle([x0, y0, x1, y1], radius=radius, outline=255, width=stroke)
    gx0, gx1 = x0 + corner_len, x1 - corner_len
    gy0, gy1 = y0 + corner_len, y1 - corner_len
    d.rectangle([gx0, 0, gx1, size], fill=0)
    d.rectangle([0, gy0, size, gy1], fill=0)
    r_cap = stroke / 2.0
    caps = [
        (gx0, y0 + r_cap), (gx1, y0 + r_cap),
        (gx0, y1 - r_cap), (gx1, y1 - r_cap),
        (x0 + r_cap, gy0), (x0 + r_cap, gy1),
        (x1 - r_cap, gy0), (x1 - r_cap, gy1),
    ]
    for cx, cy in caps:
        d.ellipse([cx - r_cap, cy - r_cap, cx + r_cap, cy + r_cap], fill=255)
    return mask


def apply_vertical_gradient(mask: Image.Image, y0: int, y1: int, c_top, c_bot) -> Image.Image:
    size = mask.size[0]
    grad = Image.new("RGBA", (size, size))
    gd = ImageDraw.Draw(grad)
    span = max(1, y1 - y0)
    for y in range(size):
        t = max(0.0, min(1.0, (y - y0) / span))
        r = int(c_top[0] * (1 - t) + c_bot[0] * t)
        g = int(c_top[1] * (1 - t) + c_bot[1] * t)
        b = int(c_top[2] * (1 - t) + c_bot[2] * t)
        gd.line([(0, y), (size, y)], fill=(r, g, b, 255))
    grad.putalpha(mask)
    return grad


def make_drop_shadow(mask: Image.Image, offset_y: int, blur_radius: float, color, opacity: int) -> Image.Image:
    size = mask.size[0]
    shifted = Image.new("L", (size, size), 0)
    shifted.paste(mask, (0, offset_y))
    blurred = shifted.filter(ImageFilter.GaussianBlur(radius=blur_radius))
    alpha = ImageChops.multiply(blurred, Image.new("L", (size, size), opacity))
    sh = Image.new("RGBA", (size, size), (*color, 255))
    sh.putalpha(alpha)
    return sh


def render_scan_beam(size: int, x0: int, x1: int, y_beam: int, beam_h: int, glow_up: int) -> Image.Image:
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    trail = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    td = ImageDraw.Draw(trail)
    # Upward optical scanner sweep glow
    for i in range(glow_up):
        t = 1.0 - (i / glow_up)
        alpha = int((t ** 2.2) * 95)
        td.line([(x0, y_beam - i), (x1, y_beam - i)], fill=(238, 190, 74, alpha))
    glow_down = max(1, int(glow_up * 0.24))
    for i in range(glow_down):
        t = 1.0 - (i / glow_down)
        alpha = int((t ** 2.0) * 48)
        td.line([(x0, y_beam + i), (x1, y_beam + i)], fill=(238, 190, 74, alpha))

    # Taper ends smoothly
    hmask = Image.new("L", (size, size), 0)
    hd = ImageDraw.Draw(hmask)
    w = max(1, x1 - x0)
    for x in range(x0, x1 + 1):
        u = (x - x0) / w
        edge = min(u / 0.14, (1.0 - u) / 0.14, 1.0)
        hd.line([(x, 0), (x, size)], fill=int(255 * (edge ** 0.75)))
    r, g, b, a = trail.split()
    trail = Image.merge("RGBA", (r, g, b, ImageChops.multiply(a, hmask)))
    layer = Image.alpha_composite(layer, trail)

    # Luminous core beam
    bar = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bar)
    bd.rounded_rectangle(
        [x0, y_beam - beam_h / 2, x1, y_beam + beam_h / 2],
        radius=beam_h / 2,
        fill=(255, 236, 152, 248),
    )
    # Subtle hot highlight in center of beam
    mid_pad = int(w * 0.22)
    bd.rounded_rectangle(
        [x0 + mid_pad, y_beam - beam_h * 0.35, x1 - mid_pad, y_beam + beam_h * 0.35],
        radius=beam_h * 0.35,
        fill=(255, 250, 224, 255),
    )
    bar_glow = bar.filter(ImageFilter.GaussianBlur(radius=beam_h * 1.5))
    layer = Image.alpha_composite(layer, bar_glow)
    layer = Image.alpha_composite(layer, bar)
    return layer


def render_foreground_and_monochrome(size: int, font_path: str):
    """Render adaptive foreground (transparent bg) and Android 13+ monochrome icon on 108dp canvas."""
    # Geometry strictly inside 66/108 (61.1%) safe-zone circle:
    # margin = 0.272 -> box [0.272, 0.728], half-width = 0.228, corner radius = 0.058
    # furthest corner from center = (0.228 - 0.058)*sqrt(2) + 0.058 = 0.298 < 0.3056 (safe zone)
    margin = int(size * 0.272)
    corner_len = int(size * 0.118)
    stroke = int(size * 0.028)
    radius = int(size * 0.058)

    brackets_mask = make_brackets_mask(size, margin, corner_len, stroke, radius)
    brackets = apply_vertical_gradient(
        brackets_mask, margin, size - margin,
        c_top=(249, 221, 132), c_bot=(205, 152, 42),
    )
    brackets_shadow = make_drop_shadow(
        brackets_mask, offset_y=int(size * 0.007), blur_radius=size * 0.011,
        color=(5, 28, 14), opacity=115,
    )

    # Classical Arabic letter ض (Dhad)
    glyph_mask = Image.new("L", (size, size), 0)
    gd = ImageDraw.Draw(glyph_mask)
    font = ImageFont.truetype(font_path, int(size * 0.345))
    bbox = gd.textbbox((0, 0), "ض", font=font)
    gw = bbox[2] - bbox[0]
    gh = bbox[3] - bbox[1]
    tx = (size - gw) / 2.0 - bbox[0]
    ty = (size - gh) / 2.0 - bbox[1] - int(size * 0.024)
    gd.text((tx, ty), "ض", font=font, fill=255)

    glyph = apply_vertical_gradient(
        glyph_mask, int(ty + bbox[1]), int(ty + bbox[3]),
        c_top=(255, 253, 247), c_bot=(236, 228, 205),
    )
    glyph_shadow = make_drop_shadow(
        glyph_mask, offset_y=int(size * 0.010), blur_radius=size * 0.015,
        color=(5, 28, 14), opacity=140,
    )

    beam_x0 = margin + int(size * 0.038)
    beam_x1 = size - margin - int(size * 0.038)
    beam_y = int(size * 0.598)
    beam_h = int(size * 0.0125)
    beam = render_scan_beam(size, beam_x0, beam_x1, beam_y, beam_h, glow_up=int(size * 0.105))

    fg = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    fg = Image.alpha_composite(fg, brackets_shadow)
    fg = Image.alpha_composite(fg, brackets)
    fg = Image.alpha_composite(fg, glyph_shadow)
    fg = Image.alpha_composite(fg, glyph)
    fg = Image.alpha_composite(fg, beam)

    # Monochrome silhouette (pure white on transparent for Android 13+ themed icons)
    mono_mask = ImageChops.lighter(brackets_mask, glyph_mask)
    bar_mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(bar_mask).rounded_rectangle(
        [beam_x0, beam_y - beam_h * 0.65, beam_x1, beam_y + beam_h * 0.65],
        radius=beam_h * 0.65,
        fill=255,
    )
    mono_mask = ImageChops.lighter(mono_mask, bar_mask)
    mono = Image.new("RGBA", (size, size), (255, 255, 255, 255))
    mono.putalpha(mono_mask)

    return fg, mono


def apply_rounded_mask(im: Image.Image, pad_ratio: float = 0.04, radius_ratio: float = 0.21) -> Image.Image:
    s = im.size[0]
    pad = int(round(s * pad_ratio))
    inner = s - 2 * pad
    resized = im.resize((inner, inner), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    canvas.paste(resized, (pad, pad))

    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [pad, pad, s - pad - 1, s - pad - 1],
        radius=int(round(inner * radius_ratio)),
        fill=255,
    )
    canvas.putalpha(mask)
    return canvas


def apply_circle_mask(im: Image.Image, pad_ratio: float = 0.03) -> Image.Image:
    s = im.size[0]
    pad = int(round(s * pad_ratio))
    inner = s - 2 * pad
    resized = im.resize((inner, inner), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    canvas.paste(resized, (pad, pad))

    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).ellipse([pad, pad, s - pad - 1, s - pad - 1], fill=255)
    canvas.putalpha(mask)
    return canvas


def main() -> None:
    font_path = find_arabic_font()
    print(f"Using Arabic font: {font_path}")

    work_size = 2048
    bg = render_background(work_size)
    fg, mono = render_foreground_and_monochrome(work_size, font_path)
    full_adaptive = Image.alpha_composite(bg, fg)

    # Visible 72/108 viewport (exact proportion shown on Android home screens & Play Store)
    crop_pad = int(work_size * (18 / 108))
    visible_square = full_adaptive.crop((crop_pad, crop_pad, work_size - crop_pad, work_size - crop_pad))

    # 1. Master assets (Play Store 512x512 & master 1024x1024)
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    visible_square.resize((1024, 1024), Image.Resampling.LANCZOS).convert("RGB").save(
        ASSETS_DIR / "icon-1024.png", optimize=True
    )
    visible_square.resize((512, 512), Image.Resampling.LANCZOS).convert("RGB").save(
        ASSETS_DIR / "icon-512.png", optimize=True
    )

    # 2. Web favicon (public/icon.png)
    PUBLIC_DIR.mkdir(parents=True, exist_ok=True)
    web_icon = apply_rounded_mask(visible_square.resize((512, 512), Image.Resampling.LANCZOS), pad_ratio=0.0, radius_ratio=0.22)
    web_icon.resize((192, 192), Image.Resampling.LANCZOS).save(PUBLIC_DIR / "icon.png", optimize=True)

    # 3. Android mipmaps (ic_launcher, ic_launcher_round, ic_launcher_foreground, ic_launcher_monochrome)
    # Prepare supersampled legacy masters at 512 before resizing to each density
    legacy_sq_master = apply_rounded_mask(visible_square.resize((512, 512), Image.Resampling.LANCZOS), pad_ratio=0.04, radius_ratio=0.21)
    legacy_rd_master = apply_circle_mask(visible_square.resize((512, 512), Image.Resampling.LANCZOS), pad_ratio=0.03)

    for density, (legacy_px, adaptive_px) in MIPMAP_DENSITIES.items():
        d_dir = RES_DIR / f"mipmap-{density}"
        d_dir.mkdir(parents=True, exist_ok=True)

        legacy_sq_master.resize((legacy_px, legacy_px), Image.Resampling.LANCZOS).save(
            d_dir / "ic_launcher.png", optimize=True
        )
        legacy_rd_master.resize((legacy_px, legacy_px), Image.Resampling.LANCZOS).save(
            d_dir / "ic_launcher_round.png", optimize=True
        )
        fg.resize((adaptive_px, adaptive_px), Image.Resampling.LANCZOS).save(
            d_dir / "ic_launcher_foreground.png", optimize=True
        )
        mono.resize((adaptive_px, adaptive_px), Image.Resampling.LANCZOS).save(
            d_dir / "ic_launcher_monochrome.png", optimize=True
        )
        print(f"  mipmap-{density}: legacy={legacy_px}px, adaptive={adaptive_px}px")

    # 4. Save visual verification sheet in scratch dir if requested via env
    preview_out = os.environ.get("ICON_PREVIEW_OUT")
    if preview_out:
        sheet = Image.new("RGBA", (1240, 420), (242, 240, 236, 255))
        # Master 512
        sheet.paste(visible_square.resize((320, 320), Image.Resampling.LANCZOS), (30, 40))
        # Adaptive squircle/rounded
        sq = apply_rounded_mask(visible_square.resize((512, 512), Image.Resampling.LANCZOS), pad_ratio=0.0, radius_ratio=0.22).resize((180, 180), Image.Resampling.LANCZOS)
        sheet.paste(sq, (390, 50), sq)
        # Adaptive circle
        ci = apply_circle_mask(visible_square.resize((512, 512), Image.Resampling.LANCZOS), pad_ratio=0.0).resize((180, 180), Image.Resampling.LANCZOS)
        sheet.paste(ci, (600, 50), ci)
        # Monochrome Material You themed preview (sage green on dark sage)
        themed_bg = Image.new("RGBA", (512, 512), (212, 232, 214, 255))
        mono_vis = mono.crop((crop_pad, crop_pad, work_size - crop_pad, work_size - crop_pad)).resize((512, 512), Image.Resampling.LANCZOS)
        tinted = Image.new("RGBA", (512, 512), (20, 83, 45, 255))
        tinted.putalpha(mono_vis.split()[3])
        themed = apply_circle_mask(Image.alpha_composite(themed_bg, tinted), pad_ratio=0.0).resize((180, 180), Image.Resampling.LANCZOS)
        sheet.paste(themed, (810, 50), themed)
        # Small 48px & 72px home screen tests
        s72 = sq.resize((72, 72), Image.Resampling.LANCZOS)
        s48 = sq.resize((48, 48), Image.Resampling.LANCZOS)
        c48 = ci.resize((48, 48), Image.Resampling.LANCZOS)
        sheet.paste(s72, (1030, 55), s72)
        sheet.paste(s48, (1030, 155), s48)
        sheet.paste(c48, (1100, 155), c48)

        d = ImageDraw.Draw(sheet)
        d.text((30, 375), "Master 1024/512", fill=(40, 40, 40, 255))
        d.text((390, 245), "Adaptive Rounded", fill=(40, 40, 40, 255))
        d.text((600, 245), "Adaptive Circle", fill=(40, 40, 40, 255))
        d.text((810, 245), "Android 13+ Themed", fill=(40, 40, 40, 255))
        d.text((1030, 245), "72px / 48px", fill=(40, 40, 40, 255))
        sheet.save(preview_out)
        print(f"Preview saved: {preview_out}")


if __name__ == "__main__":
    main()
