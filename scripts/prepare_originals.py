"""Download the full-size originals of every kept photo and apply its print tuning.

Usage (album folder, after build_plan.py + layout_pages.py):  python3 prepare_originals.py
Writes ready/photos/<page>_<photo#>.jpg (quality 95, sRGB) — page first so a folder upload keeps book order —
and ready/photos/index.json. Originals are cached in originals/ so re-runs only re-tune.
Tuning = brightness / contrast / saturation in percent from plan.json (same values as the HTML preview).
"""
import json
import math
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image, ImageEnhance, ImageOps, UnidentifiedImageError
import sys

try:
    import pillow_heif  # type: ignore
    pillow_heif.register_heif_opener()
except Exception:
    pass

sys.path.insert(0, os.getcwd())
try:
    from album_config import EXTRA_TUNE  # {photo#: {"shadows": 0-120, optional "bright"/"contrast"/"sat" overrides}} from review
except ImportError:
    EXTRA_TUNE = {}
try:
    from album_config import APPROVED_CROPS  # ONLY crops explicitly approved by the user (never SUGGESTED_CROPS!)
except ImportError:
    APPROVED_CROPS = {}


def _crop_box(val) -> tuple[float, float, float, float] | None:
    if not val:
        return None
    box = val.get("box") if isinstance(val, dict) else val
    if not isinstance(box, (list, tuple)) or len(box) != 4:
        return None
    x0, y0, x1, y1 = (float(v) for v in box)
    if 0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0 and (x1 - x0) >= 0.05 and (y1 - y0) >= 0.05:
        return (x0, y0, x1, y1)
    return None


def lift_shadows(im: Image.Image, amount: float, region: tuple | None = None) -> Image.Image:
    """Dodge: brighten shaded areas only (faces in shade), optionally only inside a soft region
    (x0, y0, x1, y1 as fractions of the photo), leaving sky, cliffs and highlights alone. amount 0-100."""
    from PIL import ImageFilter
    a = np.asarray(im, dtype=np.float32) / 255
    lum = a @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    shade = np.clip(1 - lum / 0.5, 0, 1) ** 0.8  # 1 in deep shade, 0 from mid-tones up
    if region:
        h, w = lum.shape
        m = Image.new("L", (w, h), 0)
        from PIL import ImageDraw
        x0, y0, x1, y1 = region
        ImageDraw.Draw(m).ellipse([x0 * w, y0 * h, x1 * w, y1 * h], fill=255)
        m = m.filter(ImageFilter.GaussianBlur(radius=0.06 * w))
        shade = shade * (np.asarray(m, dtype=np.float32) / 255)
    shade = np.asarray(Image.fromarray((shade * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(radius=3)), dtype=np.float32) / 255
    gain = 1 + (amount / 100) * 1.2 * shade
    out = np.clip(a * gain[..., None], 0, 1)
    return Image.fromarray((out * 255).astype(np.uint8))


def level(im: Image.Image, deg: float) -> Image.Image:
    """Rotate by deg and crop the largest centred rectangle of the original aspect with no empty corners."""
    w, h = im.size
    r = math.radians(abs(deg))
    k = 1 / (math.cos(r) + max(w / h, h / w) * math.sin(r))  # scale that keeps the corners inside
    out = im.rotate(deg, resample=Image.BICUBIC, expand=False)
    cw, ch = w * k, h * k
    return out.crop((round((w - cw) / 2), round((h - ch) / 2), round((w + cw) / 2), round((h + ch) / 2)))


def _is_heif_bytes(path: str) -> bool:
    """Detect ISO BMFF HEIC/HEIF/AVIF magic header even when saved with a .jpg extension."""
    try:
        with open(path, "rb") as f:
            hdr = f.read(32)
        return len(hdr) >= 12 and hdr[4:8] == b"ftyp" and any(
            brand in hdr[8:28] for brand in (b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1", b"heim", b"heis")
        )
    except OSError:
        return False


def open_image_rgb(src: str) -> tuple[Image.Image, bool]:
    """Open original photo as orientation-corrected RGB, auto-converting iPhone HEIC/HEIF via pillow_heif or macOS sips."""
    try:
        with Image.open(src) as raw:
            return ImageOps.exif_transpose(raw).convert("RGB"), False
    except (UnidentifiedImageError, OSError):
        pass

    # Fallback for iPhone HEIC/HEIF originals when pillow_heif is not installed
    conv = os.path.splitext(src)[0] + "_converted.jpg"
    if not (os.path.exists(conv) and os.path.getsize(conv) > 10_000):
        sips = shutil.which("sips")
        heif_conv = shutil.which("heif-convert")
        if sips:
            res = subprocess.run([sips, "-s", "format", "jpeg", "-s", "formatOptions", "98", src, "--out", conv],
                                 capture_output=True, text=True, timeout=120)
            if res.returncode != 0 or not os.path.exists(conv):
                raise RuntimeError(f"sips failed to convert HEIC original {src}: {res.stderr.strip()}")
        elif heif_conv:
            res = subprocess.run([heif_conv, "-q", "98", src, conv], capture_output=True, text=True, timeout=120)
            if res.returncode != 0 or not os.path.exists(conv):
                raise RuntimeError(f"heif-convert failed on {src}: {res.stderr.strip()}")
        else:
            kind = "HEIC/HEIF" if _is_heif_bytes(src) else "unsupported format"
            raise RuntimeError(f"Cannot decode {kind} image {src} — install pillow-heif or run on macOS (sips)")
    with Image.open(conv) as raw:
        return ImageOps.exif_transpose(raw).convert("RGB"), True


def fetch(p: dict) -> str:
    """Original file (=d keeps full resolution)."""
    path = f"originals/{p['n']:03d}.jpg"
    if not os.path.exists(path) or os.path.getsize(path) < 50_000:
        subprocess.run(["curl", "-sL", "-o", path, p["url"] + "=d"], timeout=300)
    return path


def tune(p: dict, src: str) -> tuple[str, bool]:
    """Apply the plan's tuning and save the print file; returns (out_path, was_heic_converted)."""
    im, converted = open_image_rgb(src)
    extra = EXTRA_TUNE.get(p["n"], {})
    if extra.get("rotate"):  # straighten (degrees, + = counter-clockwise), then trim the tilted edges, same aspect
        im = level(im, extra["rotate"])
    crop = _crop_box(APPROVED_CROPS.get(p["n"]) or p.get("approved_crop"))
    if crop:  # apply ONLY user-approved crops (never SUGGESTED_CROPS)
        x0, y0, x1, y1 = crop
        w, h = im.size
        im = im.crop((round(x0 * w), round(y0 * h), round(x1 * w), round(y1 * h)))
    t = {**p["tune"], **{k: v for k, v in extra.items() if k in ("bright", "contrast", "sat")}}  # review overrides
    if extra.get("shadows"):  # lift shade first, so the contrast step doesn't push faces back down
        im = lift_shadows(im, extra["shadows"], extra.get("region"))
    im = ImageEnhance.Brightness(im).enhance(1 + t["bright"] / 100)
    im = ImageEnhance.Contrast(im).enhance(1 + t["contrast"] / 100)
    im = ImageEnhance.Color(im).enhance(1 + t["sat"] / 100)
    out = f"ready/photos/{p['page'] or 0:03d}_{p['n']:03d}.jpg"  # page 0 = cover only
    im.save(out, "JPEG", quality=95, subsampling=0)
    return out, converted


def main() -> None:
    """All kept photos, in parallel."""
    os.makedirs("originals", exist_ok=True)
    os.makedirs("ready/photos", exist_ok=True)
    plan = json.load(open("plan.json"))
    keep = [p for p in plan["photos"] if p["keep"]]
    if "--only" in sys.argv:
        only = {int(x) for x in sys.argv[sys.argv.index("--only") + 1].split(",")}
        keep = [p for p in keep if p["n"] in only]
    with ThreadPoolExecutor(8) as ex:
        srcs = list(ex.map(fetch, keep))
    with ThreadPoolExecutor(6) as ex:
        results = list(ex.map(lambda a: tune(*a), zip(keep, srcs)))
    outs = [r[0] for r in results]
    heic_count = sum(1 for r in results if r[1])
    old = {i["n"]: i for i in json.load(open("ready/photos/index.json"))} if os.path.exists("ready/photos/index.json") else {}
    for p, o in zip(keep, outs):
        with Image.open(o) as im_o:
            old[p["n"]] = {"n": p["n"], "page": p["page"], "file": o, "w": im_o.width, "h": im_o.height}
    index = sorted(old.values(), key=lambda i: (i["page"] or 0, i["n"]))
    json.dump(index, open("ready/photos/index.json", "w"), indent=1)
    small = [i for i in index if max(i["w"], i["h"]) < 2000]
    heic_note = f" ({heic_count} HEIC converted)" if heic_count else ""
    print(f"{len(index)} print files in ready/photos{heic_note}; low-resolution originals: {[(i['n'], i['w'], i['h']) for i in small]}")


if __name__ == "__main__":
    main()
