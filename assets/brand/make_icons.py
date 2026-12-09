"""Crop and size the Munin logo the same way as Hugin's icons, plus a desktop app icon.

Run from the repo root: uv run --project engine python assets/brand/make_icons.py
"""

from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).parent
SRC = HERE / "munin-original.jpeg"
BG = (11, 12, 14)
# Emblem bounds in the original (bird, circle and book, without the name), found with a brightness threshold.
EMBLEM = (81, 191, 797, 716)


def square_around_emblem(im: Image.Image, margin: float) -> Image.Image:
    """Square crop centred on the emblem; pads with the background colour if it runs past the edges."""
    x0, y0, x1, y1 = EMBLEM
    side = round(max(x1 - x0, y1 - y0) * (1 + 2 * margin))
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    left, top = round(cx - side / 2), round(cy - side / 2)
    canvas = Image.new("RGB", (side, side), BG)
    canvas.paste(im, (-left, -top))
    return canvas


def app_icon(im: Image.Image, size: int = 1024) -> Image.Image:
    """macOS-style tile: rounded square on a transparent canvas. Also fine in the Windows taskbar."""
    inset = round(size * 100 / 1024)  # Apple's icon grid: 824 px tile on a 1024 px canvas
    tile = size - 2 * inset
    radius = round(tile * 0.225)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    mask = Image.new("L", (tile, tile), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, tile - 1, tile - 1), radius, fill=255)
    art = square_around_emblem(im, 0.1).resize((tile, tile), Image.LANCZOS)
    out.paste(art, (inset, inset), mask)
    return out


def mark_for_paper(im: Image.Image, ink=(42, 43, 49)) -> Image.Image:
    """Emblem as dark ink on transparent background, for white PDF pages."""
    x0, y0, x1, y1 = EMBLEM
    gray = im.crop((x0 - 4, y0 - 4, x1 + 4, y1 + 4)).convert("L")
    alpha = gray.point(lambda v: 0 if v < 40 else min(255, (v - 40) * 2))
    out = Image.new("RGBA", gray.size, ink + (0,))
    out.putalpha(alpha)
    return out


def main() -> None:
    im = Image.open(SRC).convert("RGB")
    icon = square_around_emblem(im, 0.03)
    maskable = square_around_emblem(im, 0.22)  # keeps the emblem inside the 80% safe zone
    for name, img, size in [
        ("icon-512.png", icon, 512),
        ("icon-192.png", icon, 192),
        ("apple-touch-icon.png", icon, 180),
        ("favicon-32.png", icon, 32),
        ("icon-maskable-512.png", maskable, 512),
    ]:
        img.resize((size, size), Image.LANCZOS).save(HERE / name, optimize=True)
    icon.resize((48, 48), Image.LANCZOS).save(HERE / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])
    w, _ = im.size
    im.crop((0, 140, w, 1010)).save(HERE / "logo-full.png", optimize=True)
    app_icon(im).save(HERE / "app-icon-1024.png", optimize=True)
    mark = mark_for_paper(im)
    mark.thumbnail((360, 360), Image.LANCZOS)
    mark.save(HERE.parent.parent / "engine/src/munin_engine/assets/logo-paper.png", optimize=True)


if __name__ == "__main__":
    main()
