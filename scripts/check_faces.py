"""Detect dark backlit faces on kept album photos and compare face sharpness across burst siblings.

Usage (run inside an album folder after build_plan.py):
    python3 check_faces.py
    python3 check_faces.py --all-items   # scan items.json even before build_plan.py

Uses macOS Vision framework (via pyobjc) when available, otherwise falls back cleanly to OpenCV
Haar frontal face cascades.

Writes:
  - face_report.json  (backlit-face EXTRA_TUNE suggestions + softer-face burst sibling alerts)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

import cv2
import numpy as np
from PIL import Image


def _iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ix0, iy0 = max(a[0], b[0]), max(a[1], b[1])
    ix1, iy1 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0)
    if inter <= 0:
        return 0.0
    area_a = max(1e-9, (a[2] - a[0]) * (a[3] - a[1]))
    area_b = max(1e-9, (b[2] - b[0]) * (b[3] - b[1]))
    return inter / (area_a + area_b - inter)


def _nms_boxes(boxes: list[tuple[float, float, float, float]], iou_thr: float = 0.35) -> list[tuple[float, float, float, float]]:
    if len(boxes) <= 1:
        return boxes
    ordered = sorted(boxes, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]), reverse=True)
    kept: list[tuple[float, float, float, float]] = []
    for box in ordered:
        if all(_iou(box, k) < iou_thr for k in kept):
            kept.append(box)
    return kept


def _detect_faces_vision(img_path: str) -> list[tuple[float, float, float, float]] | None:
    """Try macOS Vision VNDetectFaceRectanglesRequest when running on macOS with pyobjc."""
    if sys.platform != "darwin":
        return None
    try:
        import Vision  # type: ignore
        from Foundation import NSURL  # type: ignore

        url = NSURL.fileURLWithPath_(os.path.abspath(img_path))
        req = Vision.VNDetectFaceRectanglesRequest.alloc().init()
        handler = Vision.VNImageRequestHandler.alloc().initWithURL_options_(url, None)
        ok, _ = handler.performRequests_error_([req], None)
        if not ok:
            return None
        boxes: list[tuple[float, float, float, float]] = []
        for obs in (req.results() or []):
            bb = obs.boundingBox()
            # Vision coordinates have origin at bottom-left -> convert to top-left normalized [0..1]
            x0 = max(0.0, float(bb.origin.x))
            y1 = min(1.0, 1.0 - float(bb.origin.y))
            x1 = min(1.0, x0 + float(bb.size.width))
            y0 = max(0.0, y1 - float(bb.size.height))
            if (x1 - x0) >= 0.03 and (y1 - y0) >= 0.03:
                boxes.append((x0, y0, x1, y1))
        return _nms_boxes(boxes)
    except Exception:
        return None


_HAAR_CASCADES: list[cv2.CascadeClassifier] | None = None


def _get_haar_cascades() -> list[cv2.CascadeClassifier]:
    global _HAAR_CASCADES
    if _HAAR_CASCADES is not None:
        return _HAAR_CASCADES
    out: list[cv2.CascadeClassifier] = []
    base = getattr(cv2.data, "haarcascades", "")
    for name in ("haarcascade_frontalface_default.xml", "haarcascade_frontalface_alt2.xml"):
        path = os.path.join(base, name)
        if os.path.exists(path):
            clf = cv2.CascadeClassifier(path)
            if not clf.empty():
                out.append(clf)
    _HAAR_CASCADES = out
    return out


def _detect_faces_opencv(gray: np.ndarray) -> list[tuple[float, float, float, float]]:
    """Detect faces on grayscale image via OpenCV Haar cascades, returning normalized (x0, y0, x1, y1)."""
    h, w = gray.shape[:2]
    if h < 40 or w < 40:
        return []
    eq = cv2.equalizeHist(gray)
    min_side = max(24, int(min(w, h) * 0.055))
    raw: list[tuple[float, float, float, float]] = []
    for clf in _get_haar_cascades():
        rects = clf.detectMultiScale(eq, scaleFactor=1.12, minNeighbors=5, minSize=(min_side, min_side))
        for x, y, rw, rh in rects:
            raw.append((x / w, y / h, (x + rw) / w, (y + rh) / h))
    return _nms_boxes(raw)


def analyze_photo_faces(
    img_path: str,
    override_boxes: list[tuple[float, float, float, float]] | None = None,
) -> dict[str, Any]:
    """Detect faces and compute face luminance, surrounding frame luminance, and face sharpness."""
    im = Image.open(img_path).convert("RGB")
    arr = np.asarray(im, dtype=np.uint8)
    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
    h, w = gray.shape[:2]

    if override_boxes is not None:
        boxes = list(override_boxes)
        backend = "override"
    else:
        v_boxes = _detect_faces_vision(img_path)
        if v_boxes is not None:
            boxes = v_boxes
            backend = "vision"
        else:
            boxes = _detect_faces_opencv(gray)
            backend = "opencv_haar"

    frame_lum = float(gray.mean())
    if not boxes:
        return {
            "backend": backend,
            "faces": 0,
            "boxes": [],
            "frame_lum": round(frame_lum, 1),
            "face_lum": None,
            "face_sharp": None,
            "backlit": False,
        }

    face_mask = np.zeros((h, w), dtype=bool)
    face_lums: list[float] = []
    face_sharps: list[float] = []
    for x0, y0, x1, y1 in boxes:
        px0, py0 = max(0, int(round(x0 * w))), max(0, int(round(y0 * h)))
        px1, py1 = min(w, int(round(x1 * w))), min(h, int(round(y1 * h)))
        if px1 - px0 < 6 or py1 - py0 < 6:
            continue
        face_mask[py0:py1, px0:px1] = True
        crop = gray[py0:py1, px0:px1].astype(np.float32)
        # Focus luminance on central 70% of each face box (skin/eyes, avoiding hair/bright halo)
        ch, cw = crop.shape
        mx, my = max(1, int(cw * 0.15)), max(1, int(ch * 0.15))
        inner = crop[my : max(my + 1, ch - my), mx : max(mx + 1, cw - mx)]
        face_lums.append(float(inner.mean()))
        lap = cv2.Laplacian(crop, cv2.CV_32F)
        face_sharps.append(float(lap.var()))

    if not face_lums:
        return {
            "backend": backend,
            "faces": 0,
            "boxes": [],
            "frame_lum": round(frame_lum, 1),
            "face_lum": None,
            "face_sharp": None,
            "backlit": False,
        }

    bg_pixels = gray[~face_mask]
    surround_lum = float(bg_pixels.mean()) if bg_pixels.size > 0 else frame_lum
    face_lum = float(np.mean(face_lums))
    face_sharp = float(np.mean(face_sharps))
    lum_gap = surround_lum - face_lum
    backlit = (face_lum < 90.0) and (lum_gap > 35.0)

    res: dict[str, Any] = {
        "backend": backend,
        "faces": len(boxes),
        "boxes": [[round(v, 3) for v in b] for b in boxes],
        "frame_lum": round(surround_lum, 1),
        "face_lum": round(face_lum, 1),
        "lum_gap": round(lum_gap, 1),
        "face_sharp": round(face_sharp, 1),
        "backlit": backlit,
    }
    if backlit:
        ux0 = max(0.0, min(b[0] for b in boxes) - 0.08)
        uy0 = max(0.0, min(b[1] for b in boxes) - 0.08)
        ux1 = min(1.0, max(b[2] for b in boxes) + 0.08)
        uy1 = min(1.0, max(b[3] for b in boxes) + 0.10)
        shadows = int(min(130, max(55, round((95.0 - face_lum) * 1.4 + lum_gap * 0.45))))
        res["suggested_extra_tune"] = {
            "shadows": shadows,
            "region": [round(ux0, 2), round(uy0, 2), round(ux1, 2), round(uy1, 2)],
        }
    return res


def _load_existing_extra_tune() -> dict[int, Any]:
    if not os.path.exists("album_config.py"):
        return {}
    try:
        ns: dict[str, Any] = {}
        exec(open("album_config.py", encoding="utf-8").read(), ns)
        return dict(ns.get("EXTRA_TUNE") or {})
    except Exception:
        return {}


def run_check(all_items: bool = False) -> dict[str, Any]:
    """Scan kept album photos for backlit faces & sharper burst-sibling faces; write face_report.json."""
    if not all_items and os.path.exists("plan.json"):
        plan = json.load(open("plan.json", encoding="utf-8"))
        all_photos = plan.get("photos") or []
        targets = [p for p in all_photos if p.get("keep") and not p.get("is_video")]
    elif os.path.exists("items.json"):
        all_photos = json.load(open("items.json", encoding="utf-8"))
        targets = [p for p in all_photos if not p.get("is_video")]
    else:
        sys.exit("Neither plan.json nor items.json found in the current folder.")

    by_n = {int(p["n"]): p for p in all_photos if "n" in p}
    existing_tune = _load_existing_extra_tune()

    cache: dict[int, dict[str, Any]] = {}

    def _inspect(n: int) -> dict[str, Any] | None:
        if n in cache:
            return cache[n]
        tp = f"thumbs/{n:03d}.jpg"
        if not os.path.exists(tp):
            return None
        info = analyze_photo_faces(tp)
        cache[n] = info
        return info

    backlit_list: list[dict[str, Any]] = []
    softer_list: list[dict[str, Any]] = []
    scanned = 0
    with_faces = 0

    for p in targets:
        n = int(p["n"])
        info = _inspect(n)
        if not info:
            continue
        scanned += 1
        if info["faces"] <= 0:
            continue
        with_faces += 1

        if info["backlit"]:
            backlit_list.append(
                {
                    "n": n,
                    "page": p.get("page"),
                    "place": p.get("place", ""),
                    "scene": p.get("scene", ""),
                    "faces": info["faces"],
                    "face_lum": info["face_lum"],
                    "frame_lum": info["frame_lum"],
                    "lum_gap": info["lum_gap"],
                    "already_tuned": n in existing_tune,
                    "suggested_extra_tune": info["suggested_extra_tune"],
                }
            )

        # Compare face sharpness against other takes in the same burst
        members = [int(x) for x in (p.get("burst_members") or []) if str(x).lstrip("-").isdigit() and int(x) != n]
        if members and info["face_sharp"] is not None:
            kept_sharp = float(info["face_sharp"])
            best_sib = None
            best_sib_sharp = kept_sharp
            for sib_n in members:
                sib_p = by_n.get(sib_n)
                if not sib_p or sib_p.get("keep"):
                    continue
                s_info = _inspect(sib_n)
                if not s_info or s_info["faces"] <= 0 or s_info["face_sharp"] is None:
                    continue
                ss = float(s_info["face_sharp"])
                if ss >= max(40.0, kept_sharp * 1.35) and ss > best_sib_sharp:
                    best_sib = sib_n
                    best_sib_sharp = ss
            if best_sib is not None:
                softer_list.append(
                    {
                        "n": n,
                        "page": p.get("page"),
                        "better_n": best_sib,
                        "burst_id": p.get("burst_id", ""),
                        "face_sharp": round(kept_sharp, 1),
                        "sibling_face_sharp": round(best_sib_sharp, 1),
                        "ratio": round(best_sib_sharp / max(1.0, kept_sharp), 2),
                    }
                )

    report = {
        "scanned": scanned,
        "with_faces": with_faces,
        "backlit_count": len(backlit_list),
        "softer_burst_count": len(softer_list),
        "backlit": backlit_list,
        "softer_than_burst": softer_list,
    }
    json.dump(report, open("face_report.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return report


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Check kept album photos for backlit faces and softer burst-take faces.")
    ap.add_argument("--all-items", action="store_true", help="Scan all still photos in items.json instead of kept photos in plan.json")
    args = ap.parse_args(argv)

    rep = run_check(all_items=args.all_items)
    print(
        f"face check: scanned {rep['scanned']} photos ({rep['with_faces']} with detected faces) -> "
        f"{rep['backlit_count']} backlit-face suggestion(s), {rep['softer_burst_count']} sharper burst-sibling alert(s)"
    )
    if rep["backlit"]:
        print("\nSuggested EXTRA_TUNE entries for backlit faces (paste into album_config.py):")
        for b in rep["backlit"]:
            st = b["suggested_extra_tune"]
            reg = tuple(st["region"])
            tag = " [already in EXTRA_TUNE]" if b["already_tuned"] else ""
            print(
                f"    {b['n']}: {{\"shadows\": {st['shadows']}, \"region\": {reg}}},  "
                f"# face lum {b['face_lum']} vs bg {b['frame_lum']} ({b['faces']} face(s)){tag}"
            )
    if rep["softer_than_burst"]:
        print("\nKept photos with noticeably sharper faces in another burst take:")
        for s in rep["softer_than_burst"]:
            print(
                f"    #{s['n']} (burst {s['burst_id']}): face sharpness {s['face_sharp']} vs "
                f"#{s['better_n']} ({s['sibling_face_sharp']}, {s['ratio']}x sharper)"
            )


if __name__ == "__main__":
    main()
