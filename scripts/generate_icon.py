#!/usr/bin/env python3
"""Generate a clean modern macOS `.icns` icon for OwlBox.app using Pillow + iconutil."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw


def draw_owlbox_icon(size: int = 1024) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Outer macOS rounded square (squircle-ish margin)
    pad = int(size * 0.08)
    radius = int(size * 0.22)
    draw.rounded_rectangle(
        [pad, pad, size - pad, size - pad],
        radius=radius,
        fill=(20, 26, 38, 255),
        outline=(56, 189, 248, 230),
        width=max(2, int(size * 0.018)),
    )

    # Subtle inner card / terminal box
    inner_pad = int(size * 0.20)
    inner_r = int(size * 0.11)
    draw.rounded_rectangle(
        [inner_pad, int(size * 0.26), size - inner_pad, size - inner_pad],
        radius=inner_r,
        fill=(30, 41, 59, 255),
        outline=(94, 234, 212, 160),
        width=max(2, int(size * 0.012)),
    )

    # Minimalist owl ears on top of the box
    ear_w = int(size * 0.10)
    ear_h = int(size * 0.09)
    draw.polygon(
        [
            (int(size * 0.26), int(size * 0.28)),
            (int(size * 0.22), int(size * 0.28) - ear_h),
            (int(size * 0.26) + ear_w, int(size * 0.26)),
        ],
        fill=(56, 189, 248, 255),
    )
    draw.polygon(
        [
            (int(size * 0.74), int(size * 0.28)),
            (int(size * 0.78), int(size * 0.28) - ear_h),
            (int(size * 0.74) - ear_w, int(size * 0.26)),
        ],
        fill=(56, 189, 248, 255),
    )

    # Glowing owl eyes inside the terminal box
    eye_y = int(size * 0.48)
    eye_r = int(size * 0.095)
    pupil_r = int(size * 0.044)
    for cx in (int(size * 0.37), int(size * 0.63)):
        draw.ellipse([cx - eye_r, eye_y - eye_r, cx + eye_r, eye_y + eye_r], fill=(224, 242, 254, 255))
        draw.ellipse([cx - pupil_r, eye_y - pupil_r, cx + pupil_r, eye_y + pupil_r], fill=(14, 165, 233, 255))

    # Stylized beak / chevron prompt `>` below eyes
    beak_top = int(size * 0.56)
    draw.polygon(
        [
            (int(size * 0.46), beak_top),
            (int(size * 0.54), beak_top),
            (int(size * 0.50), beak_top + int(size * 0.065)),
        ],
        fill=(251, 191, 36, 255),
    )

    # Terminal prompt line at bottom of box (`>_`)
    bar_y = int(size * 0.69)
    stroke = max(3, int(size * 0.022))
    draw.line(
        [(int(size * 0.32), bar_y - int(size * 0.03)), (int(size * 0.36), bar_y), (int(size * 0.32), bar_y + int(size * 0.03))],
        fill=(94, 234, 212, 255),
        width=stroke,
        joint="curve",
    )
    draw.line(
        [(int(size * 0.41), bar_y + int(size * 0.025)), (int(size * 0.68), bar_y + int(size * 0.025))],
        fill=(148, 163, 184, 220),
        width=max(2, int(size * 0.016)),
    )

    return img


def build_icns(output_icns: Path) -> None:
    iconset = output_icns.with_suffix(".iconset")
    if iconset.exists():
        shutil.rmtree(iconset)
    iconset.mkdir(parents=True, exist_ok=True)

    master = draw_owlbox_icon(1024)
    sizes = [16, 32, 128, 256, 512]
    for s in sizes:
        master.resize((s, s), Image.Resampling.LANCZOS).save(iconset / f"icon_{s}x{s}.png")
        master.resize((s * 2, s * 2), Image.Resampling.LANCZOS).save(iconset / f"icon_{s}x{s}@2x.png")

    subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(output_icns)], check=True)
    shutil.rmtree(iconset)


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("icon.icns")
    build_icns(out)
    print(f"Generated {out}")
