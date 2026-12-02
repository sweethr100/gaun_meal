#!/usr/bin/env python3
"""가운고 급식 PWA 아이콘 생성 (Pillow 도형 드로잉, 이모지 폰트 의존 없음).

    python3 scripts/make_icons.py
    -> icons/icon-192.png, icon-512.png, icon-maskable-512.png, apple-touch-icon.png
"""

import os

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICON_DIR = os.path.join(ROOT, "icons")

BG_TOP = (255, 186, 73)
BG_BOTTOM = (255, 138, 76)
BOX = (86, 66, 68)          # 도시락 통
BOX_EDGE = (48, 34, 36)
RICE = (255, 253, 245)
NORI = (36, 62, 52)
EGG_YOLK = (255, 190, 56)
EGG_WHITE = (255, 252, 240)
BROCCOLI = (76, 160, 78)
TOMATO = (226, 74, 63)

S = 1024  # 크게 그린 뒤 축소


def rounded(draw, box, radius, fill=None, outline=None, width=0):
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def draw_icon(safe_ratio: float = 1.0) -> Image.Image:
    """safe_ratio: 1.0 = 꽉 찬 아이콘, 0.78 = maskable 안전영역용 여백."""
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # 배경 그라데이션 (위 밝은 주황 -> 아래 주황)
    bg = Image.new("RGB", (1, S))
    bd = ImageDraw.Draw(bg)
    for y in range(S):
        t = y / (S - 1)
        bd.point((0, y), tuple(int(BG_TOP[i] + (BG_BOTTOM[i] - BG_TOP[i]) * t) for i in range(3)))
    bg = bg.resize((S, S))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, S, S), radius=int(S * 0.22), fill=255)
    img.paste(bg, (0, 0), mask)

    scale = safe_ratio
    c = S / 2
    half = S * 0.5 * scale * 0.86  # 도시락 절반 크기

    # 접시 그림자
    d.ellipse(
        (c - half * 1.0, c - half * 0.94 + S * 0.015, c + half * 1.0, c + half * 0.98 + S * 0.015),
        fill=(180, 74, 30, 55),
    )

    # 도시락 통
    left, top, right, bottom = c - half, c - half * 0.86, c + half, c + half * 0.9
    rounded(d, (left, top, right, bottom), radius=int(half * 0.16), fill=BOX)
    inner = (left + half * 0.075, top + half * 0.075, right - half * 0.075, bottom - half * 0.075)
    rounded(d, inner, radius=int(half * 0.1), fill=(60, 44, 44))

    # 칸 나누기: 왼쪽 큰 칸(밥), 오른쪽 위(계란말이), 오른쪽 아래(브로콜리·토마토)
    pad = half * 0.1
    ix0, iy0, ix1, iy1 = inner[0] + pad * 0.5, inner[1] + pad * 0.5, inner[2] - pad * 0.5, inner[3] - pad * 0.5
    mid_x = ix0 + (ix1 - ix0) * 0.52
    mid_y = iy0 + (iy1 - iy0) * 0.5
    gap = half * 0.035

    # 밥 (왼쪽 큰 칸)
    rice_box = (ix0, iy0, mid_x - gap / 2, iy1)
    rounded(d, rice_box, radius=int(half * 0.09), fill=RICE)
    # 김
    nori = (
        rice_box[0] + (rice_box[2] - rice_box[0]) * 0.36,
        rice_box[1] + (rice_box[3] - rice_box[1]) * 0.2,
        rice_box[0] + (rice_box[2] - rice_box[0]) * 0.64,
        rice_box[1] + (rice_box[3] - rice_box[1]) * 0.8,
    )
    rounded(d, nori, radius=int(half * 0.02), fill=NORI)
    d.line(((nori[0] + 6, (nori[1] + nori[3]) / 2), (nori[2] - 6, (nori[1] + nori[3]) / 2)),
           fill=(70, 100, 84), width=3)
    # 밥알 몇 톨
    for cx, cy, rr in ((0.22, 0.26, 0.035), (0.78, 0.3, 0.028), (0.26, 0.72, 0.026), (0.74, 0.74, 0.03)):
        x = rice_box[0] + (rice_box[2] - rice_box[0]) * cx
        y = rice_box[1] + (rice_box[3] - rice_box[1]) * cy
        d.ellipse((x - half * rr, y - half * rr * 0.8, x + half * rr, y + half * rr * 0.8),
                  fill=(238, 234, 222))

    # 계란말이 (오른쪽 위) — 노란 두루마리에 결 3줄
    ex0, ey0, ex1, ey1 = mid_x + gap / 2, iy0, ix1, mid_y - gap / 2
    rounded(d, (ex0, ey0, ex1, ey1), radius=int(half * 0.09), fill=EGG_WHITE)
    inset = half * 0.045
    roll = (ex0 + inset, ey0 + inset, ex1 - inset, ey1 - inset)
    rounded(d, roll, radius=int(half * 0.07), fill=EGG_YOLK)
    step = (roll[3] - roll[1]) / 4.2
    for i in (1, 2, 3):
        y = roll[1] + step * i
        d.line(
            ((roll[0] + inset * 0.9, y), (roll[2] - inset * 0.9, y)),
            fill=(236, 164, 34),
            width=max(4, int(half * 0.028)),
        )

    # 브로콜리 + 토마토 (오른쪽 아래)
    bx0, by0, bx1, by1 = mid_x + gap / 2, mid_y + gap / 2, ix1, iy1
    rounded(d, (bx0, by0, bx1, by1), radius=int(half * 0.09), fill=(250, 244, 230))
    cx, cy = (bx0 + bx1) / 2, (by0 + by1) / 2
    stem_w = (bx1 - bx0) * 0.1
    d.rounded_rectangle((cx - stem_w * 0.7, cy, cx + stem_w * 0.7, cy + (by1 - by0) * 0.3),
                        radius=int(stem_w), fill=(126, 168, 96))
    for ox, oy, rr in ((-0.17, -0.12, 0.13), (0.1, -0.18, 0.12), (0.22, 0.02, 0.1), (-0.02, 0.04, 0.11)):
        x, y = cx + (bx1 - bx0) * ox, cy + (by1 - by0) * oy
        r = (bx1 - bx0) * rr
        d.ellipse((x - r, y - r, x + r, y + r), fill=BROCCOLI)
    tx, ty, tr = bx0 + (bx1 - bx0) * 0.83, by1 - (by1 - by0) * 0.2, (bx1 - bx0) * 0.13
    d.ellipse((tx - tr, ty - tr, tx + tr, ty + tr), fill=TOMATO)
    d.ellipse((tx - tr * 0.35, ty - tr * 0.55, tx - tr * 0.05, ty - tr * 0.15), fill=(255, 255, 255, 140))

    return img


def save(img: Image.Image, size: int, name: str) -> None:
    img.resize((size, size), Image.LANCZOS).save(os.path.join(ICON_DIR, name), "PNG", optimize=True)
    print("저장", os.path.join("icons", name))


def main() -> None:
    os.makedirs(ICON_DIR, exist_ok=True)
    full = draw_icon(1.0)
    maskable = draw_icon(0.78)
    save(full, 192, "icon-192.png")
    save(full, 512, "icon-512.png")
    save(maskable, 512, "icon-maskable-512.png")
    save(full, 180, "apple-touch-icon.png")
    save(full, 32, "favicon-32.png")


if __name__ == "__main__":
    main()
