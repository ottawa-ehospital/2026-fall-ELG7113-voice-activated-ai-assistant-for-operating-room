"""Synthetic imaging. Draws CT-like axial phantoms and a chest X-ray-like image.

These are deliberately fake, so the project has image data to demo without any real patient
imaging. To use real data, drop PNG/JPEG slices into data/images/<study_id>/00.png, 01.png, ...
and add a row to `imaging_studies`.
"""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

SIZE = 320
WATERMARK = "SYNTHETIC - NOT FOR CLINICAL USE"


def _ellipse(cx: float, cy: float, rx: float, ry: float) -> np.ndarray:
    y, x = np.ogrid[:SIZE, :SIZE]
    return ((x - cx) / max(rx, 0.1)) ** 2 + ((y - cy) / max(ry, 0.1)) ** 2 <= 1.0


def _font(size: int):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # very old Pillow
        return ImageFont.load_default()


def _finish(canvas: np.ndarray, seed: int, lines: list[str]) -> Image.Image:
    rng = np.random.default_rng(seed)
    canvas = np.clip(canvas + rng.normal(0, 0.015, canvas.shape), 0, 1)
    img = Image.fromarray((canvas * 255).astype(np.uint8), mode="L")
    img = img.filter(ImageFilter.GaussianBlur(1.1)).convert("RGB")
    draw = ImageDraw.Draw(img)
    small, tiny = _font(13), _font(10)
    for i, line in enumerate(lines):
        draw.text((8, 6 + i * 15), line, fill=(200, 210, 215), font=small)
    draw.text((8, SIZE - 16), WATERMARK, fill=(230, 170, 90), font=tiny)
    draw.text((SIZE - 18, SIZE // 2 - 6), "L", fill=(200, 210, 215), font=small)
    draw.text((8, SIZE // 2 - 6), "R", fill=(200, 210, 215), font=small)
    return img


def _body(canvas: np.ndarray, cx: float, cy: float, rx: float, ry: float) -> None:
    canvas[_ellipse(cx, cy, rx, ry)] = 0.22  # subcutaneous fat
    canvas[_ellipse(cx, cy, rx - 12, ry - 10)] = 0.40  # muscle / soft tissue


def _spine(canvas: np.ndarray, cx: float, y: float) -> None:
    canvas[_ellipse(cx, y, 15, 14)] = 0.92
    canvas[_ellipse(cx, y - 4, 7, 7)] = 0.12  # spinal canal
    canvas[_ellipse(cx - 20, y + 8, 6, 9)] = 0.85
    canvas[_ellipse(cx + 20, y + 8, 6, 9)] = 0.85


def ct_chest(z: float) -> np.ndarray:
    c = np.zeros((SIZE, SIZE))
    cx, cy = SIZE / 2, SIZE / 2 + 6
    _body(c, cx, cy, 138, 100)
    shrink = 1.0 - 0.35 * z
    c[_ellipse(cx - 55, cy - 4, 48 * shrink, 70 * shrink)] = 0.04  # right lung (image left)
    c[_ellipse(cx + 55, cy - 4, 46 * shrink, 68 * shrink)] = 0.04  # left lung
    c[_ellipse(cx + 12, cy + 4, 34, 30)] = 0.55  # heart / mediastinum
    c[_ellipse(cx - 6, cy + 30, 9, 9)] = 0.62  # descending aorta
    _spine(c, cx, cy + 74)
    for ang in np.linspace(0.35, np.pi - 0.35, 7):  # ribs
        for side in (-1, 1):
            rx = cx + side * 126 * np.cos(ang)
            ry = cy - 4 + 88 * np.sin(ang) * -1 + 8
            c[_ellipse(rx, ry, 4, 4)] = 0.85
    if 0.35 <= z <= 0.65:  # a small synthetic nodule that appears only on a few slices
        r = 7 * (1 - abs(z - 0.5) / 0.15)
        c[_ellipse(cx - 62, cy - 14, r, r)] = 0.62
    return c


def ct_abdomen(z: float) -> np.ndarray:
    c = np.zeros((SIZE, SIZE))
    cx, cy = SIZE / 2, SIZE / 2 + 4
    _body(c, cx, cy, 132, 98)
    c[_ellipse(cx - 55, cy - 14, 62 * max(0.0, 1 - z * 1.1), 44 * max(0.0, 1 - z * 1.1))] = 0.58  # liver
    c[_ellipse(cx + 70, cy - 4, 26 * max(0.0, 1 - z * 1.3), 30 * max(0.0, 1 - z * 1.3))] = 0.52  # spleen
    if z < 0.7:
        c[_ellipse(cx - 44, cy + 44, 17, 21)] = 0.62  # kidneys
        c[_ellipse(cx + 44, cy + 44, 17, 21)] = 0.62
    _spine(c, cx, cy + 72)
    c[_ellipse(cx + 6, cy + 46, 8, 8)] = 0.66  # aorta (contrast)
    c[_ellipse(cx - 12, cy + 46, 9, 9)] = 0.58  # IVC
    rng = np.random.default_rng(7)
    for _ in range(9):  # bowel loops with gas
        bx = cx + rng.uniform(-60, 60)
        by = cy + rng.uniform(-30, 30)
        c[_ellipse(bx, by, 15, 13)] = 0.47
        c[_ellipse(bx, by, 6, 5)] = 0.06
    if z > 0.55:  # synthetic sigmoid wall thickening
        r = 14 + 10 * (z - 0.55)
        c[_ellipse(cx - 18, cy + 18, r, r * 0.8)] = 0.6
        c[_ellipse(cx - 18, cy + 18, r * 0.35, r * 0.3)] = 0.08
    return c


def xray_chest() -> np.ndarray:
    c = np.zeros((SIZE, SIZE))
    c[:] = 0.12
    cx = SIZE / 2
    c[_ellipse(cx - 58, 150, 52, 95)] = 0.03  # lungs
    c[_ellipse(cx + 58, 150, 50, 92)] = 0.03
    c[_ellipse(cx + 10, 175, 36, 44)] = 0.5  # heart shadow
    c[_ellipse(cx, 150, 13, 120)] = 0.68  # spine / mediastinum
    for i in range(8):  # ribs
        y = 70 + i * 22
        for side in (-1, 1):
            c[_ellipse(cx + side * 70, y, 62, 6)] = 0.33
    c[_ellipse(cx - 98, 62, 22, 10)] = 0.45  # clavicles
    c[_ellipse(cx + 98, 62, 22, 10)] = 0.45
    return c


def generate_study(out_dir: Path, modality: str, description: str, slice_count: int, seed: int) -> None:
    """Write 00.png .. NN.png into out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for i in range(slice_count):
        z = i / max(slice_count - 1, 1)
        if modality == "XR":
            canvas = xray_chest()
            lines = ["XR CHEST PA"]
        elif "chest" in description.lower():
            canvas = ct_chest(z)
            lines = ["CT CHEST", f"Slice {i + 1}/{slice_count}"]
        else:
            canvas = ct_abdomen(z)
            lines = ["CT ABD/PELVIS", f"Slice {i + 1}/{slice_count}"]
        _finish(canvas, seed + i, lines).save(out_dir / f"{i:02d}.png", optimize=True)
    generate_volume(out_dir, modality, description)


# --- 3D volume ------------------------------------------------------------------------------

VOL_W, VOL_H, VOL_D = 128, 128, 64  # x, y, z voxels (about 1 MB as 8-bit)


def _taper(z: float) -> float:
    """Body outline scale along the long axis, so the 3D model has rounded ends, not flat cut faces."""
    return 0.80 + 0.20 * float(np.sin(np.pi * (0.08 + 0.84 * z)))


def generate_volume(out_dir: Path, modality: str, description: str) -> None:
    """Write volume.bin (D*H*W uint8) + volume.json for CT-like studies. The 2D slices come from the same
    anatomy functions, so the 3D model matches what the PNG viewer shows. X-ray has no volume."""
    import json

    if modality == "XR":
        return
    out_dir.mkdir(parents=True, exist_ok=True)
    chest = "chest" in description.lower()
    vol = np.zeros((VOL_D, VOL_H, VOL_W), dtype=np.uint8)
    rng = np.random.default_rng(11)
    for k in range(VOL_D):
        z = k / (VOL_D - 1)
        canvas = ct_chest(z) if chest else ct_abdomen(z)
        img = Image.fromarray((np.clip(canvas, 0, 1) * 255).astype(np.uint8), mode="L")
        s = _taper(z)
        small = img.resize((int(SIZE * s), int(SIZE * s)), Image.BILINEAR)
        framed = Image.new("L", (SIZE, SIZE), 0)
        framed.paste(small, ((SIZE - small.width) // 2, (SIZE - small.height) // 2))
        arr = np.asarray(framed.resize((VOL_W, VOL_H), Image.BILINEAR), dtype=np.float32)
        vol[k] = np.clip(arr + rng.normal(0, 3, arr.shape), 0, 255).astype(np.uint8)
    (out_dir / "volume.bin").write_bytes(vol.tobytes())
    (out_dir / "volume.json").write_text(json.dumps({"width": VOL_W, "height": VOL_H, "depth": VOL_D}))
