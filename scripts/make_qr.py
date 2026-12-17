"""Prepare QR codes for the Lupa book so they show NO visible frame.

Usage (album folder):  python3 make_qr.py
For every entry in QR_CODES (album_config.py) it reads the source file ("src", from qr-codes/), and writes "file"
(ready/upload/qr_*.jpg):
- trimmed to the code, with a quiet zone of 2 modules (scanners need it)
- recolored: the light part becomes the PAGE BACKGROUND color ("bg" in the entry, default the theme teal
  174,219,214), the code becomes a deep dark color -> no white square, no frame, just the code on the page
- EXIF DateTimeOriginal = the date in the file name + 23:59:SS (unique second per entry), so lupa_layout.py can match
  it to Lupa's renamed upload
- checked: the code must still scan (OpenCV), at full size and at phone-distance size; otherwise the script stops.
In Lupa the QR frame must ALSO get an invisible line: m_folder_frame = {m_width_px: 8, m_frame_opacity: 0}
(width 0 = theme's dark line; '#00FFFFFF' is drawn white). lupa_apply.js does that for frames marked "bleed" (lupa_layout.py marks QR frames).
"""
import re
from datetime import datetime

import cv2
import numpy as np
from PIL import Image

import os
import sys
sys.path.insert(0, os.getcwd())
import album_config as C


def save_with_time(im: Image.Image, out: str, when: datetime, quality: int = 90) -> None:
    """JPEG with EXIF date so Lupa sorts it right."""
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    exif = Image.Exif()
    t = when.strftime("%Y:%m:%d %H:%M:%S")
    exif[0x0132] = t
    exif.get_ifd(0x8769)[0x9003] = t
    im.save(out, "JPEG", quality=quality, subsampling=0, dpi=(300, 300), exif=exif)

TEAL = getattr(C, "QR_DEFAULT_BG", (255, 255, 255))  # page colour under the code when an entry gives no "bg"
DARK = (28, 45, 42)


def is_album_item_url(url: str) -> bool:
    """True if url is a Google Photos album-item deep link that opens the main album instead of the video on Android."""
    return bool(re.search(r"photos\.google\.com/share/[^/]+/photo/", url or ""))


def decode_qr(path: str) -> str:
    """Decode QR payload from an image file (or '' if unreadable)."""
    if not path or not os.path.exists(path):
        return ""
    img = cv2.imread(path)
    if img is None:
        return ""
    img = cv2.copyMakeBorder(img, 40, 40, 40, 40, cv2.BORDER_CONSTANT, value=(255, 255, 255))
    for det in (cv2.QRCodeDetector(), cv2.QRCodeDetectorAruco()):
        val, _, _ = det.detectAndDecode(img)
        if val:
            return val
    return ""


def ensure_src_qr(src: str, target_url: str) -> None:
    """Rebuild source QR image if missing or if its encoded URL is stale (e.g. updated in VIDEO_LINKS)."""
    if not target_url:
        return
    if os.path.exists(src) and decode_qr(src) == target_url:
        return
    script_dir = os.path.dirname(os.path.abspath(__file__))
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)
    import create_qr as CQ
    os.makedirs(os.path.dirname(src) or ".", exist_ok=True)
    tile = CQ.round_tile(CQ.build_qr(target_url))
    jpeg = Image.new("RGB", tile.size, "white")
    jpeg.paste(tile, mask=tile.getchannel("A"))
    jpeg.save(src, format="JPEG", quality=96, subsampling=0, optimize=True)
    if src.lower().endswith((".jpg", ".jpeg")):
        tile.save(os.path.splitext(src)[0] + ".png")


def prepare(src: str, out: str, when: datetime, bg: tuple = TEAL, dark: tuple = DARK) -> str:
    """Write the frameless QR and return what it scans to."""
    # A tinted QR is only safe when its modules remain clearly separated from
    # the page. On darker backgrounds, use a light quiet-zone plate instead of
    # allowing the dots and page tint to merge in print or on a phone camera.
    # The outer Lupa frame remains invisible; this is only the QR's scan-safe
    # quiet zone.
    if (0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2]) < 150:
        bg = (248, 247, 240)
        dark = (20, 24, 22)
    g = np.asarray(Image.open(src).convert("L"))
    ys, xs = np.where(g < 128)
    g = g[ys.min():ys.max() + 1, xs.min():xs.max() + 1]  # tight to the code (drops any caption / old margin)
    pad = round(g.shape[1] / 65 * 2)  # ~2 modules of quiet zone
    g = np.pad(g, pad, constant_values=255).astype(np.float32) / 255
    g = np.clip((g - 0.35) / 0.4, 0, 1)  # any light shade (old card / margin) becomes page background
    rgb = np.array(dark, np.float32) + (np.array(bg, np.float32) - np.array(dark, np.float32)) * g[..., None]
    im = Image.fromarray(rgb.clip(0, 255).astype(np.uint8)).resize((900, 900), Image.LANCZOS)
    save_with_time(im, out, when, quality=95)
    img = cv2.imread(out)
    detectors = [cv2.QRCodeDetector(), cv2.QRCodeDetectorAruco()]
    full = next((r for r in (d.detectAndDecode(img)[0] for d in detectors) if r), "")
    small_img = cv2.copyMakeBorder(cv2.resize(img, (240, 240), interpolation=cv2.INTER_AREA), 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=(255, 255, 255))
    small = next((r for r in (d.detectAndDecode(small_img)[0] for d in detectors) if r), "")
    if not full or full != small:
        raise SystemExit(f"{out}: does not scan reliably ({full!r} / {small!r}) – use a cleaner source file")
    return full


def _img_data_uri(path: str) -> str:
    import base64
    with open(path, "rb") as fh:
        raw = fh.read()
    mime = "image/png" if path.lower().endswith(".png") else "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(raw).decode()}"


def _is_standalone_gphotos(url: str) -> bool:
    return bool(re.search(r"https?://photos\.app\.goo\.gl/", url or "", re.I))


def write_qr_test_sheet(
    entries: list[dict],
    out_path: str = "ready/qr-test-sheet.html",
    lang: str = "he",
    album_title: str = "",
) -> str:
    """Generate a self-contained 1:1 physical print scale (2.5 x 2.5 cm) QR scan-test sheet."""
    from html import escape

    is_he = str(lang).lower() == "he"
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    n_total = len(entries)
    n_bad = sum(1 for e in entries if e["is_album_item"])
    n_safe = n_total - n_bad

    cards_html: list[str] = []
    for idx, e in enumerate(entries, 1):
        img_uri = _img_data_uri(e["file"]) if os.path.exists(e["file"]) else ""
        url = e["url"]
        if e["is_album_item"]:
            badge = (
                "<span class='badge bad'>⚠ קישור אלבום (ייפתח לאלבום באנדרואיד) — נדרש photos.app.goo.gl</span>"
                if is_he
                else "<span class='badge bad'>⚠ album-item link (opens main album on Android)</span>"
            )
        elif _is_standalone_gphotos(url):
            badge = "<span class='badge ok'>✓ standalone photos.app.goo.gl</span>"
        else:
            badge = "<span class='badge ok'>✓ direct link</span>"

        page_lbl = f"עמוד {e['page']}" if is_he else f"Page {e['page']}"
        vid_lbl = (f" · סרטון #{e['video_n']}" if is_he else f" · Video #{e['video_n']}") if e.get("video_n") else ""
        size_note = f"{e['size_cm']:.2g} × {e['size_cm']:.2g} cm" if e.get("size_cm") else "2.5 × 2.5 cm"
        title_txt = e.get("title") or e.get("note") or os.path.basename(e["file"])
        cards_html.append(
            f"<div class='qr-card{' warn' if e['is_album_item'] else ''}'>"
            f"  <div class='qr-box' title='Exact 2.5 × 2.5 cm physical print scale'>"
            f"    <img src='{img_uri}' alt='QR #{idx}'>"
            f"  </div>"
            f"  <div class='qr-info'>"
            f"    <div class='qr-head'><b>{escape(page_lbl)}{escape(vid_lbl)}</b> <span class='sz'>(1:1 test: 2.5×2.5 cm · book: {escape(size_note)})</span></div>"
            f"    <div class='qr-title' dir='auto'>{escape(title_txt)}</div>"
            f"    <div class='qr-badge-row'>{badge}</div>"
            f"    <div class='qr-url'><a href='{escape(url)}' target='_blank' rel='noopener noreferrer'>{escape(url)}</a></div>"
            f"    <label class='qr-check'><input type='checkbox'> {'נסרק ונפתח תקין בטלפון' if is_he else 'Scanned & verified on phone'}</label>"
            f"  </div>"
            f"</div>"
        )

    title_hdr = (
        f"גיליון בדיקת סריקת QR בקנה מידה 1:1 (2.5 × 2.5 ס״מ)"
        if is_he
        else "1:1 Printable QR Scan-Test Sheet (2.5 × 2.5 cm)"
    )
    sub_hdr = (
        "הדפיסו ב-100% (ללא התאמה לעמוד / Fit to page) וסרקו כל קוד בטלפון לפני ההדפסה בפיקאבוק. בדקו שסרגל הכיול למטה מודד בדיוק 10 ס״מ."
        if is_he
        else "Print at 100% / Actual Size (disable Fit-to-Page) and scan every code on a phone before ordering. Verify the ruler below measures exactly 10 cm."
    )
    summary = (
        f"{n_total} קודי QR · {n_safe} תקינים לאנדרואיד · {n_bad} דורשים קישור עצמאי"
        if is_he
        else f"{n_total} QR codes · {n_safe} Android-safe · {n_bad} need standalone link"
    )
    ticks = "".join(f"<span>{cm}</span>" for cm in range(1, 11))

    html = f"""<!doctype html>
<html lang="{'he' if is_he else 'en'}" dir="{'rtl' if is_he else 'ltr'}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title_hdr)}{(' · ' + escape(album_title)) if album_title else ''}</title>
<style>
@page {{ size: A4; margin: 1.2cm; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; padding: 20px; font: 13.5px/1.45 -apple-system, BlinkMacSystemFont, "Segoe UI", Heebo, Arial, sans-serif; color: #111827; background: #f8fafc; }}
.sheet {{ max-width: 19cm; margin: 0 auto; background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 20px 24px; }}
.top {{ display: flex; flex-wrap: wrap; align-items: flex-start; justify-content: space-between; gap: 12px; border-bottom: 1.5px solid #e2e8f0; padding-bottom: 12px; margin-bottom: 14px; }}
h1 {{ margin: 0 0 4px; font-size: 20px; }}
.sub {{ color: #475569; font-size: 12.5px; max-width: 680px; }}
.summary {{ margin-top: 6px; font-weight: 700; font-size: 13px; color: {'#b91c1c' if n_bad else '#047857'}; }}
.print-btn {{ padding: 9px 18px; border-radius: 8px; border: none; background: #047857; color: #fff; font-weight: 700; font-size: 13.5px; cursor: pointer; }}
.print-btn:hover {{ background: #059669; }}
.ruler-wrap {{ margin: 10px 0 18px; }}
.ruler-lbl {{ font-size: 11px; color: #64748b; margin-bottom: 3px; }}
.ruler {{ width: 10cm; height: 0.55cm; border: 1px solid #1e293b; display: grid; grid-template-columns: repeat(10, 1cm); direction: ltr; background: repeating-linear-gradient(90deg, #f1f5f9 0 1cm, #fff 1cm 2cm); }}
.ruler span {{ border-right: 1px solid #475569; font-size: 9px; text-align: right; padding-right: 2px; line-height: 0.52cm; color: #334155; }}
.grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(8.2cm, 1fr)); gap: 12px; }}
.qr-card {{ display: flex; align-items: flex-start; gap: 12px; padding: 10px 12px; border: 1px solid #cbd5e1; border-radius: 8px; background: #fff; break-inside: avoid; page-break-inside: avoid; }}
.qr-card.warn {{ border-color: #f87171; background: #fef2f2; }}
.qr-box {{ width: 2.5cm; height: 2.5cm; min-width: 2.5cm; min-height: 2.5cm; flex: 0 0 2.5cm; border: 0.5pt dashed #cbd5e1; padding: 0; display: flex; align-items: center; justify-content: center; background: #fff; }}
.qr-box img {{ width: 2.5cm; height: 2.5cm; display: block; image-rendering: pixelated; }}
.qr-info {{ min-width: 0; flex: 1; display: flex; flex-direction: column; gap: 3px; }}
.qr-head {{ font-size: 12.5px; }}
.qr-head .sz {{ font-size: 10.5px; color: #64748b; font-weight: 400; }}
.qr-title {{ font-size: 14px; font-weight: 800; color: #0f172a; }}
.qr-badge-row {{ margin: 2px 0; }}
.badge {{ display: inline-block; font-size: 10.5px; font-weight: 700; padding: 1px 7px; border-radius: 999px; }}
.badge.ok {{ background: #dcfce7; color: #166534; }}
.badge.bad {{ background: #fee2e2; color: #991b1b; }}
.qr-url {{ font-size: 10.5px; direction: ltr; text-align: left; word-break: break-all; }}
.qr-url a {{ color: #2563eb; text-decoration: none; }}
.qr-check {{ margin-top: 4px; font-size: 11px; color: #475569; display: inline-flex; align-items: center; gap: 5px; cursor: pointer; }}
@media print {{
  body {{ background: #fff; padding: 0; }}
  .sheet {{ border: none; border-radius: 0; padding: 0; max-width: none; }}
  .no-print {{ display: none !important; }}
  .qr-card {{ border-color: #94a3b8; }}
}}
</style>
</head>
<body>
<div class="sheet">
  <div class="top">
    <div>
      <h1>{escape(title_hdr)}</h1>
      <div class="sub">{escape(sub_hdr)}</div>
      <div class="summary">{escape(summary)}</div>
    </div>
    <button type="button" class="print-btn no-print" onclick="window.print()">🖨 {'הדפס בקנה מידה 100% (1:1)' if is_he else 'Print at 100% scale (1:1)'}</button>
  </div>
  <div class="ruler-wrap">
    <div class="ruler-lbl">{'סרגל כיול הדפסה — חייב למדוד בדיוק 10 ס״מ:' if is_he else 'Print calibration ruler — must measure exactly 10 cm:'}</div>
    <div class="ruler">{ticks}</div>
  </div>
  <div class="grid">
    {''.join(cards_html) if cards_html else '<p>No QR codes configured yet.</p>'}
  </div>
</div>
</body>
</html>
"""
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(html)
    return out_path


def main() -> None:
    """All QR codes in QR_CODES."""
    comp = getattr(C, "COMPANY", "Picabook")
    off = getattr(C, "EDITOR_OFFSET", getattr(C, "LUPA_OFFSET", None))
    if off is None:
        off = 0 if str(comp).lower() == "picabook" else 1
    video_links = {
        int(k): str(v).strip()
        for k, v in (getattr(C, "VIDEO_LINKS", None) or {}).items()
        if str(k).lstrip("-").isdigit() and str(v).strip()
    }
    video_titles = {
        int(k): str(v).strip()
        for k, v in (getattr(C, "VIDEO_TITLES", None) or {}).items()
        if str(k).lstrip("-").isdigit()
    }
    bad_android: list[str] = []
    sheet_entries: list[dict] = []
    for k, q in enumerate(getattr(C, "QR_CODES", [])):
        vn = q.get("video_n")
        vn_int = int(vn) if vn is not None and str(vn).lstrip("-").isdigit() else None
        target_url = (video_links.get(vn_int) if vn_int is not None else "") or (q.get("url") or "").strip()
        if target_url:
            ensure_src_qr(q["src"], target_url)
        m_date = re.search(r"(\d{4})-(\d{2})-(\d{2})", q["src"])
        d = m_date.groups() if m_date else ("2026", "01", "01")
        when = datetime(int(d[0]), int(d[1]), int(d[2]), 23, 59, q.get("t", 30 + k % 30))  # "t": new second for a re-made file
        url = prepare(q["src"], q["file"], when, tuple(q.get("bg", TEAL)), tuple(q.get("dark", DARK)))  # "dark": darker dots on a dark page
        page_disp = q["page"] + off
        label = (video_titles.get(vn_int) if vn_int is not None and vn_int in video_titles else "") or str(q.get("title_he") or q.get("title") or "").strip()
        is_bad = is_album_item_url(url)
        print(f"{q['file']}  page {page_disp} ({comp})  ->  {url}")
        sheet_entries.append({
            "file": q["file"],
            "page": page_disp,
            "video_n": vn_int,
            "title": label,
            "note": q.get("note", ""),
            "size_cm": float(q.get("s", 2.5)),
            "url": url,
            "is_album_item": is_bad,
        })
        if is_bad:
            bad_android.append(f"  page {page_disp} ({label or q['file']}): {url}")
    if sheet_entries:
        sheet_path = write_qr_test_sheet(
            sheet_entries,
            out_path="ready/qr-test-sheet.html",
            lang=getattr(C, "LANG", "he"),
            album_title=getattr(C, "ALBUM_TITLE", ""),
        )
        print(f"Wrote 1:1 QR scan-test sheet (2.5 × 2.5 cm) -> {sheet_path}")
    if bad_android:
        print(
            "\nWARNING: These QR codes use album-item links (photos.google.com/share/.../photo/...), which open the\n"
            "main album instead of the video on Android! Once video selection is final, open each video in Google Photos\n"
            "-> Share -> Create link -> Create link -> Copy, put the standalone photos.app.goo.gl/... link in\n"
            "VIDEO_LINKS (or QR_CODES['url']) in album_config.py, and re-run make_qr.py:\n"
            + "\n".join(bad_android)
        )


if __name__ == "__main__":
    main()
