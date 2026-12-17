"""Fetch photos & videos for an album from Google Photos (shared album link OR signed-in date-range pulls).

Usage (run inside a new or existing album folder, or pass --dest / [dest_dir]):
  1) Shared album link (public, no sign-in):
       python3 fetch_album.py "https://photos.app.goo.gl/XXXX" [dest_dir]
       python3 fetch_album.py "https://photos.app.goo.gl/XXXX" --starred favs.json
       python3 fetch_album.py "https://photos.app.goo.gl/XXXX" --favorites-link "https://photos.app.goo.gl/FAVS"
       python3 fetch_album.py "https://photos.app.goo.gl/XXXX" --sync    # append new items without renumbering
       python3 fetch_album.py "https://photos.app.goo.gl/XXXX" --fresh   # force a clean renumber from scratch

  2) Date-range intake from 1 or 2 signed-in Google Photos accounts (no Drive folders needed):
       # Pull JSON manifests in Chrome using scripts/gphotos_pull.js (Partner Sharing or 2 accounts):
       python3 fetch_album.py --sources sources/me.json sources/wife.json --start 2026-07-10 --end 2026-07-24
       python3 fetch_album.py --from-dir sources/ --start 2026-07-10 --end 2026-07-24
       # Re-running in an existing album folder automatically syncs stably (preserves #n, appends new as max_n+1..)!

  3) Rescue any false-positive item from quarantine:
       python3 fetch_album.py --rescue Q002 Q007

Writes:
  - items.json                (numbered 1..N by camera time on initial fetch; preserved stably on --sync)
  - raw_items.json            (raw metadata archive for reference)
  - dedup_report.json         (cross-phone / cross-account duplicate resolution log keeping higher-res originals)
  - quarantined.json          (unrelated WhatsApp / screenshot / off-trip GPS items held safely out of review)
  - thumbs/NNN.jpg            (600 px previews)
  - thumbs_quarantined/qNNN.jpg (previews for quarantined items)
  - sheets/sheet_AAA-BBB.jpg  (20 numbered photos per sheet with ★ Starred, Video & warning badges; sheet_new_* on sync)
  - sheets/quarantined_01.jpg (quick-glance contact sheet of filtered WhatsApp/off-trip items)
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/128 Safari/537.36"


def load_font(size: int = 30) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Cross-platform bold sans font (macOS + Linux fallback)."""
    candidates = [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/Library/Fonts/Arial Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def curl(url: str, data: str | None = None, cookies: str | None = None) -> str:
    """GET/POST with curl (avoids macOS Python SSL cert issues)."""
    cmd = ["curl", "-sL", "-A", UA]
    if cookies:
        cmd += ["-b", cookies]
    if data is not None:
        cmd += ["-H", "Content-Type: application/x-www-form-urlencoded;charset=UTF-8", "--data", data]
    cmd.append(url)
    return subprocess.run(cmd, capture_output=True, text=True, timeout=120).stdout


def resolve(url: str) -> str:
    """photos.app.goo.gl short links open an interstitial page; find the real share URL inside it."""
    if "photos.google.com/share" in url:
        return url
    loc = subprocess.run(
        ["curl", "-s", "-o", "/dev/null", "-w", "%{redirect_url}", "-A", "curl/8", url],
        capture_output=True,
        text=True,
        timeout=60,
    ).stdout.strip()
    m = re.match(r"https://photos\.google\.com/share/\S+", loc)
    if not m:
        sys.exit(
            "Could not resolve the short link — open it in the browser and paste the full photos.google.com/share/... URL"
        )
    return m.group(0).replace("\\u0026", "&").replace("&amp;", "&")


def _find_ext_dict(x: list[Any]) -> dict[str, Any]:
    """Locate the metadata extension dict on a Google Photos RPC item (position varies: 9 in snAcKc, 15 in lcxiM)."""
    for el in reversed(x):
        if isinstance(el, dict):
            return el
    return {}


def items_from_share(url: str) -> tuple[list[dict[str, Any]], str, str]:
    """All album items from a shared album URL (first 300 in ds:1, rest via snAcKc RPC)."""
    html = curl(url + ("&" if "?" in url else "?") + "hl=en")
    m = re.search(r"AF_initDataCallback\(\{key: 'ds:1'.*?data:(.*?), sideChannel: \{\}\}\);", html, re.S)
    if not m:
        sys.exit("Could not parse shared album page — check that the share link is valid and accessible.")
    d = json.loads(m.group(1))
    raw_items, tok, album, key = list(d[1]), d[2], d[3][0], d[3][19]
    fsid = re.search(r'"FdrFJe":"([^"]+)"', html).group(1)
    bl = re.search(r'"cfb2h":"([^"]+)"', html).group(1)
    while tok:
        req = [[["snAcKc", json.dumps([album, tok, None, key]), None, "generic"]]]
        body = urllib.parse.urlencode({"f.req": json.dumps(req)})
        rpc = (
            f"https://photos.google.com/_/PhotosUi/data/batchexecute?rpcids=snAcKc&source-path=/share/{album}"
            f"&f.sid={fsid}&bl={bl}&hl=en&_reqid=123456&rt=c"
        )
        line = next(l for l in curl(rpc, body).split("\n") if "wrb.fr" in l)
        p = json.loads(json.loads(line)[0][2])
        raw_items += p[1] or []
        tok = p[2]
    print(f"album {album[:12]}…: {len(raw_items)} items")
    json.dump({"url": url, "album": album, "key": key, "items": raw_items}, open("raw_items.json", "w"))

    normalized: list[dict[str, Any]] = []
    for x in raw_items:
        meta = _find_ext_dict(x)
        vid = meta.get("76647426")
        is_vid = bool(vid)
        dur = round(vid[0] / 1000, 1) if (is_vid and isinstance(vid, list) and vid and vid[0]) else 0.0
        video_url = (
            vid[13][0]
            if (is_vid and isinstance(vid, list) and len(vid) > 13 and isinstance(vid[13], list) and vid[13])
            else ""
        )
        fav_raw = meta.get("163238866")
        gp_starred = bool(isinstance(fav_raw, list) and fav_raw and fav_raw[0])
        file_size = (
            int(x[1][9][0])
            if (len(x) > 1 and isinstance(x[1], list) and len(x[1]) > 9 and isinstance(x[1][9], list) and x[1][9])
            else 0
        )
        share_url = f"https://photos.google.com/share/{album}/photo/{x[0]}?key={key}" if album and key else ""
        normalized.append(
            {
                "id": str(x[0]),
                "dedup_key": str(x[3]) if len(x) > 3 and x[3] else "",
                "url": str(x[1][0]),
                "w": int(x[1][1] or 0),
                "h": int(x[1][2] or 0),
                "file_size": file_size,
                "ts": int(x[2] or 0),
                "tz": int(x[4] or 0),
                "is_video": is_vid,
                "video_dur_s": dur,
                "video_url": video_url,
                "gp_starred": gp_starred,
                "gp_starred_by": ["shared"] if gp_starred else [],
                "is_owned": True,
                "account": "shared",
                "source": "shared_album",
                "share_url": share_url,
            }
        )
    return normalized, album, key


def local_dt_str(ts_ms: int, tz_ms: int) -> str:
    """Format local camera timestamp YYYY-MM-DD HH:MM."""
    return (datetime.fromtimestamp(ts_ms / 1000, timezone.utc) + timedelta(milliseconds=tz_ms or 0)).strftime(
        "%Y-%m-%d %H:%M"
    )


def load_source_manifests(
    paths: list[str], start_date: str = "", end_date: str = ""
) -> list[dict[str, Any]]:
    """Load one or more JSON exports produced by scripts/gphotos_pull.js (or raw item lists)."""
    all_items: list[dict[str, Any]] = []
    source_meta: list[dict[str, Any]] = []
    for path in paths:
        doc = json.load(open(path, encoding="utf-8"))
        default_acct = os.path.splitext(os.path.basename(path))[0]
        if isinstance(doc, list):
            raw_list = doc
            acct_label = default_acct
        elif isinstance(doc, dict):
            raw_list = doc.get("items") or []
            acct_label = str(doc.get("account") or default_acct)
        else:
            continue
        kept_here = 0
        for it in raw_list:
            if not isinstance(it, dict) or not it.get("id") or not it.get("url"):
                continue
            ts = int(it.get("ts") or 0)
            tz = int(it.get("tz") or 0)
            loc_date = it.get("local_date") or (local_dt_str(ts, tz)[:10] if ts else "")
            if start_date and loc_date and loc_date < start_date:
                continue
            if end_date and loc_date and loc_date > end_date:
                continue
            acct = str(it.get("account") or acct_label)
            if it.get("partner_saved") and acct == acct_label:
                # Item came into this library via Partner Sharing auto-save
                source_tag = "partner_saved"
            else:
                source_tag = str(it.get("source") or "library")
            starred = bool(it.get("gp_starred"))
            starred_by = list(it.get("gp_starred_by") or ([acct] if starred else []))
            row: dict[str, Any] = {
                "id": str(it["id"]),
                "dedup_key": str(it.get("dedup_key") or ""),
                "url": str(it["url"]),
                "w": int(it.get("w") or 0),
                "h": int(it.get("h") or 0),
                "file_size": int(it.get("file_size") or 0),
                "ts": ts,
                "tz": tz,
                "creation_ts": int(it.get("creation_ts") or 0),
                "is_video": bool(it.get("is_video")),
                "video_dur_s": round(float(it.get("video_dur_s") or 0.0), 1),
                "video_url": str(it.get("video_url") or ""),
                "gp_starred": starred,
                "gp_starred_by": starred_by,
                "is_owned": bool(it.get("is_owned", True)),
                "account": acct,
                "source": source_tag,
                "share_url": str(it.get("share_url") or ""),
            }
            if it.get("description"):
                row["description"] = str(it["description"])
            if it.get("filename"):
                row["filename"] = str(it["filename"])
            if it.get("is_live_photo"):
                row["is_live_photo"] = True
            if "exif_checked" in it:
                row["exif_checked"] = bool(it["exif_checked"])
            if "has_camera_exif" in it:
                row["has_camera_exif"] = bool(it["has_camera_exif"])
            if it.get("camera_model"):
                row["camera_model"] = str(it["camera_model"])
            if it.get("upload_source"):
                row["upload_source"] = str(it["upload_source"])
            if it.get("upload_os"):
                row["upload_os"] = str(it["upload_os"])
            if it.get("geo"):
                row["geo"] = it["geo"]
            if it.get("local_path"):
                row["local_path"] = str(it["local_path"])
            if it.get("local_video_path"):
                row["local_video_path"] = str(it["local_video_path"])
            all_items.append(row)
            kept_here += 1
        source_meta.append({"file": os.path.basename(path), "account": acct_label, "items_in_range": kept_here})
        print(f"source {os.path.basename(path)} ({acct_label}): {kept_here} items in range")
    json.dump(
        {"kind": "gphotos_sources", "start_date": start_date, "end_date": end_date, "sources": source_meta, "items": all_items},
        open("raw_items.json", "w", encoding="utf-8"),
        ensure_ascii=False,
    )
    return all_items


def apply_starred_file(items: list[dict[str, Any]], starred_path: str) -> int:
    """Attach gp_starred=True from a gphotosPull.pullFavorites() JSON or plain list of IDs/dedup_keys."""
    doc = json.load(open(starred_path, encoding="utf-8"))
    ids: set[str] = set()
    dkeys: set[str] = set()
    acct = "favorites"
    if isinstance(doc, list):
        ids.update(str(x) for x in doc)
    elif isinstance(doc, dict):
        acct = str(doc.get("account") or doc.get("account_email") or "favorites")
        ids.update(str(x) for x in (doc.get("starred_ids") or []))
        dkeys.update(str(x) for x in (doc.get("starred_dedup_keys") or []))
        for it in doc.get("items") or []:
            if isinstance(it, dict):
                if it.get("id"):
                    ids.add(str(it["id"]))
                if it.get("dedup_key"):
                    dkeys.add(str(it["dedup_key"]))
    matched = 0
    for r in items:
        if r["id"] in ids or (r.get("dedup_key") and r["dedup_key"] in dkeys):
            r["gp_starred"] = True
            by = list(r.get("gp_starred_by") or [])
            if acct not in by:
                by.append(acct)
            r["gp_starred_by"] = by
            matched += 1
    return matched


def _item_quality_rank(r: dict[str, Any]) -> tuple:
    """Rank key for picking the best original among duplicate copies of the SAME shot (higher = better)."""
    pixels = int(r.get("w") or 0) * int(r.get("h") or 0)
    fsize = int(r.get("file_size") or 0)
    is_owned = 1 if r.get("is_owned", True) and r.get("source") != "partner_saved" else 0
    sharp = float(r.get("sharp") or 0.0)
    has_geo = 1 if (r.get("geo") and r["geo"].get("lat") is not None) else 0
    has_cam = 1 if r.get("has_camera_exif") else 0
    # Prefer meaningfully higher pixel resolution first (bucketed at 5% granularity via log)
    res_bucket = int(math.log(max(pixels, 1)) / math.log(1.05))
    return (res_bucket, pixels, fsize, is_owned, has_geo, has_cam, round(sharp, 1))


def _merge_dup_into(winner: dict[str, Any], loser: dict[str, Any], match_kind: str, dist_info: str = "") -> dict[str, Any]:
    """Merge loser duplicate metadata into winner (union ★ stars, preserve GPS/description/EXIF/accounts)."""
    # Union gp_starred & gp_starred_by
    if loser.get("gp_starred"):
        winner["gp_starred"] = True
    by = list(dict.fromkeys(list(winner.get("gp_starred_by") or []) + list(loser.get("gp_starred_by") or [])))
    if by:
        winner["gp_starred_by"] = by
    # Track all source accounts that held this shot
    accts = list(dict.fromkeys(list(winner.get("accounts") or [winner.get("account", "")]) + [loser.get("account", "")]))
    accts = [a for a in accts if a]
    if len(accts) > 1:
        winner["accounts"] = accts
    # Preserve GPS / EXIF / filename / links if winner lacks them
    if (not winner.get("geo") or winner["geo"].get("lat") is None) and loser.get("geo"):
        winner["geo"] = loser["geo"]
    if not winner.get("has_camera_exif") and loser.get("has_camera_exif"):
        winner["has_camera_exif"] = True
        winner["exif_checked"] = True
        if loser.get("camera_model"):
            winner["camera_model"] = loser["camera_model"]
    if not winner.get("filename") and loser.get("filename"):
        winner["filename"] = loser["filename"]
    if not winner.get("is_live_photo") and loser.get("is_live_photo"):
        winner["is_live_photo"] = True
    if not winner.get("description") and loser.get("description"):
        winner["description"] = loser["description"]
    if not winner.get("video_url") and loser.get("video_url"):
        winner["video_url"] = loser["video_url"]
    if not winner.get("share_url") and loser.get("share_url"):
        winner["share_url"] = loser["share_url"]

    record = {
        "dropped_id": loser["id"],
        "dropped_account": loser.get("account", ""),
        "dropped_res": f"{loser.get('w', 0)}x{loser.get('h', 0)}",
        "kept_id": winner["id"],
        "kept_account": winner.get("account", ""),
        "kept_res": f"{winner.get('w', 0)}x{winner.get('h', 0)}",
        "match": match_kind,
        "detail": dist_info,
        "transferred_star": bool(loser.get("gp_starred")),
    }
    winner.setdefault("merged_dups", []).append(record)
    return record


def dedup_exact_keys(items: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Pass 1: Merge exact duplicates sharing the same mediaKey (id) or Google dedup_key before downloading."""
    by_id: dict[str, dict[str, Any]] = {}
    by_dedup: dict[str, dict[str, Any]] = {}
    log: list[dict[str, Any]] = []

    for it in items:
        existing = by_id.get(it["id"])
        match_kind = "media_key"
        if existing is None and it.get("dedup_key"):
            existing = by_dedup.get(it["dedup_key"])
            match_kind = "dedup_key"
        if existing is None:
            by_id[it["id"]] = it
            if it.get("dedup_key"):
                by_dedup[it["dedup_key"]] = it
            continue

        if _item_quality_rank(it) > _item_quality_rank(existing):
            rec = _merge_dup_into(it, existing, match_kind)
            log.append(rec)
            # Replace references in maps
            by_id[existing["id"]] = it
            by_id[it["id"]] = it
            if existing.get("dedup_key"):
                by_dedup[existing["dedup_key"]] = it
            if it.get("dedup_key"):
                by_dedup[it["dedup_key"]] = it
        else:
            rec = _merge_dup_into(existing, it, match_kind)
            log.append(rec)
            by_id[it["id"]] = existing
            if it.get("dedup_key"):
                by_dedup[it["dedup_key"]] = existing

    # Deduplicate object identities while preserving order
    seen_obj: set[int] = set()
    unique: list[dict[str, Any]] = []
    for obj in by_id.values():
        if id(obj) not in seen_obj:
            seen_obj.add(id(obj))
            unique.append(obj)
    return unique, log


def compute_dhash(im: Image.Image) -> np.ndarray:
    """128-bit difference hash (64-bit horizontal + 64-bit vertical) as bool vector."""
    g_h = np.asarray(im.convert("L").resize((9, 8), Image.Resampling.BILINEAR), dtype=np.float32)
    h_bits = (g_h[:, 1:] > g_h[:, :-1]).flatten()
    g_v = np.asarray(im.convert("L").resize((8, 9), Image.Resampling.BILINEAR), dtype=np.float32)
    v_bits = (g_v[1:, :] > g_v[:-1, :]).flatten()
    return np.concatenate([h_bits, v_bits])


def _dct_matrix(n: int = 32) -> np.ndarray:
    k = np.arange(n)[:, None]
    i = np.arange(n)[None, :]
    c = np.cos(math.pi * (2 * i + 1) * k / (2 * n))
    c[0, :] *= 1.0 / math.sqrt(n)
    c[1:, :] *= math.sqrt(2.0 / n)
    return c.astype(np.float32)


_DCT32 = _dct_matrix(32)


def compute_phash(im: Image.Image) -> np.ndarray:
    """64-bit 2D-DCT perceptual hash (robust to JPEG recompression & WhatsApp resizing)."""
    g = np.asarray(im.convert("L").resize((32, 32), Image.Resampling.BILINEAR), dtype=np.float32)
    dct = _DCT32 @ g @ _DCT32.T
    low = dct[:8, :8].flatten()
    med = float(np.median(low[1:]))  # exclude DC term
    return low > med


def compute_hsv_hist(im: Image.Image) -> np.ndarray:
    """128-bin normalized 3D HSV histogram (8 H x 4 S x 4 V) as float32 unit vector."""
    hsv = np.asarray(im.convert("HSV").resize((96, 96), Image.Resampling.BILINEAR), dtype=np.int32)
    hb = np.clip(hsv[..., 0] * 8 // 256, 0, 7)
    sb = np.clip(hsv[..., 1] * 4 // 256, 0, 3)
    vb = np.clip(hsv[..., 2] * 4 // 256, 0, 3)
    idx = (hb * 16 + sb * 4 + vb).flatten()
    hist = np.bincount(idx, minlength=128).astype(np.float32)
    norm = float(np.linalg.norm(hist))
    return hist / norm if norm > 0 else hist


def stats(im: Image.Image) -> dict[str, float]:
    """Sharpness (Laplacian variance), brightness, contrast, saturation of a preview."""
    g = np.asarray(im.convert("L"), dtype=float)
    lap = g[1:-1, 1:-1] * 4 - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]
    hsv = np.asarray(im.convert("HSV"), dtype=float)
    return {
        "sharp": round(float(lap.var()), 1),
        "bright": round(float(g.mean()), 1),
        "contrast": round(float(g.std()), 1),
        "sat": round(float(hsv[..., 1].mean()), 1),
    }


def dedup_cross_phone_visual(
    rows: list[dict[str, Any]],
    thumb_paths: dict[str, str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Pass 2: Resolve cross-phone & WhatsApp/AirDrop re-shared duplicates keeping the higher-res original.

    Catches identical photos that live in both accounts (or were sent via WhatsApp at lower resolution,
    losing their original dedup_key and/or shifting timestamps). Does NOT collapse distinct burst shots
    (that is handled downstream by dedup_bursts.py so burst alternatives remain 1-click selectable).
    """
    n = len(rows)
    if n < 2:
        return rows, []

    dhashes = np.zeros((n, 128), dtype=np.uint8)
    phashes = np.zeros((n, 64), dtype=np.uint8)
    hists = np.zeros((n, 128), dtype=np.float32)
    valid = np.zeros(n, dtype=bool)

    for i, r in enumerate(rows):
        tp = thumb_paths.get(r["id"], "")
        if not tp or not os.path.exists(tp):
            continue
        try:
            with Image.open(tp) as im:
                rgb = im.convert("RGB")
                dhashes[i] = compute_dhash(rgb).astype(np.uint8)
                phashes[i] = compute_phash(rgb).astype(np.uint8)
                hists[i] = compute_hsv_hist(rgb)
                valid[i] = True
        except Exception:
            continue

    # Vectorized pairwise distances for fast matching even at 2000+ photos
    # Split into chunks to keep memory modest
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    pair_details: dict[tuple[int, int], str] = {}
    for i in range(n):
        if not valid[i]:
            continue
        ri = rows[i]
        # Compare against j > i
        j_idx = np.arange(i + 1, n)
        if len(j_idx) == 0:
            continue
        mask = valid[j_idx]
        # Same media type only (photo vs photo, video vs video)
        is_vid_i = bool(ri.get("is_video"))
        mask &= np.array([bool(rows[j].get("is_video")) == is_vid_i for j in j_idx])
        if not np.any(mask):
            continue
        cands = j_idx[mask]

        # Compute Hamming distances
        dh = np.count_nonzero(dhashes[cands] != dhashes[i], axis=1)
        ph = np.count_nonzero(phashes[cands] != phashes[i], axis=1)
        # Quick prefilter on visual near-identity (identical photo, possibly recompressed/resized)
        near = (dh <= 12) & (ph <= 10)
        if not np.any(near):
            continue
        cands = cands[near]
        dh = dh[near]
        ph = ph[near]
        hs = hists[cands] @ hists[i]

        px_i = max(1, int(ri.get("w") or 0) * int(ri.get("h") or 0))
        acct_i = ri.get("account", "")

        for idx_k, j in enumerate(cands):
            rj = rows[int(j)]
            d_val, p_val, h_val = int(dh[idx_k]), int(ph[idx_k]), float(hs[idx_k])
            if h_val < 0.92:
                continue
            # Video duplicates must also agree closely on duration (within 1.5s)
            if is_vid_i and abs(float(ri.get("video_dur_s") or 0) - float(rj.get("video_dur_s") or 0)) > 1.5:
                continue

            px_j = max(1, int(rj.get("w") or 0) * int(rj.get("h") or 0))
            res_ratio = max(px_i, px_j) / min(px_i, px_j)
            diff_account = acct_i != rj.get("account", "")
            dt_s = abs(int(ri.get("ts") or 0) - int(rj.get("ts") or 0)) / 1000.0
            # True cross-phone / re-shared file duplicate test:
            # 1) Clear resolution gap (e.g. WhatsApp/Messenger/Storage-Saver copy >= 1.25x smaller than original)
            #    with near-identical visual fingerprint.
            # 2) Cross-account bit-identical re-upload (identical aspect, near-zero hash distance, same shutter second or size).
            # Distinct full-res exposures taken on two phones stay separate here so dedup_bursts.py groups them
            # as 1-click switchable burst alternatives!
            same_size = (
                int(ri.get("w") or 0) == int(rj.get("w") or 0)
                and int(ri.get("h") or 0) == int(rj.get("h") or 0)
            )
            is_lower_res_copy = res_ratio >= 1.25 and d_val <= 10 and p_val <= 8 and h_val >= 0.93
            is_exact_reupload = (
                diff_account
                and d_val <= 3
                and p_val <= 2
                and h_val >= 0.985
                and same_size
                and (dt_s <= 2.0 or (ri.get("file_size") and ri.get("file_size") == rj.get("file_size")))
            )
            if not (is_lower_res_copy or is_exact_reupload):
                continue
            union(i, int(j))
            pair_details[(min(i, int(j)), max(i, int(j)))] = f"dhash={d_val}/128 phash={p_val}/64 hist={h_val:.3f}"

    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)

    kept: list[dict[str, Any]] = []
    log: list[dict[str, Any]] = []
    for members in groups.values():
        if len(members) == 1:
            kept.append(rows[members[0]])
            continue
        # Pick the highest-resolution original as the winner
        best_idx = max(members, key=lambda idx: _item_quality_rank(rows[idx]))
        winner = rows[best_idx]
        for idx in members:
            if idx == best_idx:
                continue
            detail = pair_details.get((min(best_idx, idx), max(best_idx, idx)), "visual_clone")
            rec = _merge_dup_into(winner, rows[idx], "cross_phone_visual", detail)
            log.append(rec)
        kept.append(winner)

    return kept, log


WHATSAPP_FN_RE = re.compile(
    r"^(?:(?:IMG|VID|PTT|AUD)-\d{8}-WA\d+|WhatsApp[\s_-]+(?:Image|Video|Audio)|(?:PHOTO|VIDEO)-\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2}\.)",
    re.IGNORECASE,
)
SCREENSHOT_FN_RE = re.compile(
    r"^(?:Screenshot|Screen[\s_-]?Shot|Screen[\s_-]?Recording|RPReplay_|צילום[\s_-]?מסך|IMG_\d+\.png$)",
    re.IGNORECASE,
)
SOCIAL_FN_RE = re.compile(
    r"^(?:FB_IMG_|FB_VID_|IG_|received_\d+|Messenger_|telegram|signal-\d+|Snaptik|ssstik|TikTok|GIPHY|tenor|Sticker)",
    re.IGNORECASE,
)
UUID_FN_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.(?:jpe?g|png|webp|mp4|mov)$",
    re.IGNORECASE,
)


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in kilometers between two WGS84 coordinates."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def detect_trip_geo_clusters(
    items: list[dict[str, Any]],
    cluster_radius_km: float = 350.0,
    min_share: float = 0.12,
    manual_center: tuple[float, float] | None = None,
) -> list[dict[str, Any]]:
    """Auto-detect the dominant geographic cluster(s) of the trip from geotagged items.

    Supports multi-stop road trips (all clusters with >= min_share of geotagged items are kept)
    while isolating small outlier clusters (e.g., 1-3 photos taken back home during an abroad trip).
    """
    if manual_center is not None:
        return [{"lat": manual_center[0], "lng": manual_center[1], "count": 0, "manual": True, "names": []}]

    pts: list[tuple[float, float, str]] = []
    for r in items:
        g = r.get("geo")
        if isinstance(g, dict) and g.get("lat") is not None and g.get("lng") is not None:
            pts.append((float(g["lat"]), float(g["lng"]), str(g.get("name") or "")))
    if len(pts) < 8:
        return []

    clusters: list[dict[str, Any]] = []
    for lat, lng, name in pts:
        best_c = None
        best_d = float("inf")
        for c in clusters:
            d = _haversine_km(lat, lng, c["lat"], c["lng"])
            if d <= cluster_radius_km and d < best_d:
                best_d = d
                best_c = c
        if best_c is None:
            clusters.append(
                {
                    "lat_sum": lat,
                    "lng_sum": lng,
                    "lat": lat,
                    "lng": lng,
                    "count": 1,
                    "names": [name] if name else [],
                }
            )
        else:
            best_c["count"] += 1
            best_c["lat_sum"] += lat
            best_c["lng_sum"] += lng
            best_c["lat"] = best_c["lat_sum"] / best_c["count"]
            best_c["lng"] = best_c["lng_sum"] / best_c["count"]
            if name and name not in best_c["names"] and len(best_c["names"]) < 5:
                best_c["names"].append(name)

    clusters.sort(key=lambda c: c["count"], reverse=True)
    min_count = max(3, int(len(pts) * min_share))
    major = [
        {
            "lat": round(c["lat"], 4),
            "lng": round(c["lng"], 4),
            "count": c["count"],
            "names": c["names"],
        }
        for i, c in enumerate(clusters)
        if i == 0 or c["count"] >= min_count
    ]
    return major


def classify_trip_relevance(
    r: dict[str, Any],
    *,
    trip_clusters: list[dict[str, Any]],
    max_km: float,
    first_day: str,
    last_day: str,
    keep_whatsapp: bool = False,
    no_geofence: bool = False,
    rescue_set: set[str] | None = None,
) -> tuple[str, str, str, str]:
    """Classify an item as ('keep' | 'flag' | 'quarantine', code, short_badge, reason).

    Protects:
      - ★ Google Photos Starred items (never auto-quarantined — kept with informational note)
      - --rescue items (always kept)
      - Departure / return travel days from GPS geofence (protects home airport photos)
      - Real camera videos (which often lack camera EXIF in Google Photos fDcn4b)
    """
    fn = os.path.basename(str(r.get("filename") or "").strip())
    if rescue_set and (r["id"] in rescue_set or (fn and fn in rescue_set)):
        return ("keep", "rescued", "", "Rescued by user")

    action, code, badge, reason = "keep", "", "", ""

    # 1. Explicit filename signatures (Android/iOS WhatsApp, screenshots, social/messaging downloads)
    if fn and SCREENSHOT_FN_RE.search(fn):
        action, code, badge, reason = "quarantine", "screenshot", "SCRN", f"Screenshot / screen recording ({fn})"
    elif fn and WHATSAPP_FN_RE.search(fn) and not keep_whatsapp:
        action, code, badge, reason = "quarantine", "whatsapp_filename", "WA", f"WhatsApp file ({fn})"
    elif fn and SOCIAL_FN_RE.search(fn) and not keep_whatsapp:
        action, code, badge, reason = "quarantine", "social_download", "MSG", f"Messaging / social download ({fn})"

    # 2. Automatic trip GPS geofence (catches photos taken back home during an abroad trip)
    geo = r.get("geo") if isinstance(r.get("geo"), dict) else None
    has_geo = bool(geo and geo.get("lat") is not None and geo.get("lng") is not None)
    if action == "keep" and not no_geofence and trip_clusters and has_geo:
        lat, lng = float(geo["lat"]), float(geo["lng"])
        dist_km = min(_haversine_km(lat, lng, float(c["lat"]), float(c["lng"])) for c in trip_clusters)
        if dist_km > max_km:
            place = str(geo.get("name") or "").strip()
            place_part = f" ({place})" if place else ""
            day = local_dt_str(int(r.get("ts") or 0), int(r.get("tz") or 0))[:10] if r.get("ts") else ""
            if first_day and last_day and first_day != last_day and day in (first_day, last_day):
                # Keep travel-day airport / home-departure photos with a subtle warning flag
                action = "flag"
                code = "gps_travel_day"
                badge = "HOME?"
                reason = f"Geotagged {dist_km:,.0f} km from trip on travel day{place_part}"
            else:
                action = "quarantine"
                code = "gps_far_from_trip"
                badge = "GPS"
                reason = f"Geotagged {dist_km:,.0f} km from trip area{place_part}"

    # 3. Stripped-EXIF / WhatsApp-compressed signature (catches iOS WhatsApp saves with generic/UUID names)
    if action == "keep" and not keep_whatsapp and not has_geo and not r.get("is_live_photo"):
        w, h = int(r.get("w") or 0), int(r.get("h") or 0)
        long_edge = max(w, h)
        fsize = int(r.get("file_size") or 0)
        exif_checked = bool(r.get("exif_checked"))
        has_cam = bool(r.get("has_camera_exif"))
        is_uuid = bool(fn and UUID_FN_RE.match(fn))

        if r.get("is_video"):
            dur = float(r.get("video_dur_s") or 0.0)
            bitrate = (fsize * 8.0 / dur) if (fsize > 0 and dur >= 3.0) else 0.0
            if is_uuid and long_edge <= 1280:
                action, code, badge, reason = (
                    "quarantine",
                    "whatsapp_ios_video",
                    "WA",
                    f"Messaging/WhatsApp video (UUID filename, no GPS, {w}x{h})",
                )
            elif 0 < long_edge <= 864:
                action, code, badge, reason = (
                    "quarantine",
                    "whatsapp_compressed_video",
                    "WA",
                    f"WhatsApp-resolution video with no GPS ({w}x{h})",
                )
            elif 0 < long_edge <= 1280 and 0 < bitrate < 1_500_000:
                action, code, badge, reason = (
                    "quarantine",
                    "whatsapp_low_bitrate_video",
                    "WA",
                    f"Low-bitrate messaging video ({w}x{h}, {bitrate / 1e6:.1f} Mbps, no GPS)",
                )
        else:
            if is_uuid and ((exif_checked and not has_cam) or (0 < long_edge <= 2048)):
                action, code, badge, reason = (
                    "quarantine",
                    "whatsapp_ios_uuid",
                    "WA",
                    f"Messaging/iOS WhatsApp photo (UUID filename, no GPS/EXIF, {w}x{h})",
                )
            elif exif_checked and not has_cam:
                if (0 < long_edge <= 1650) or (0 < long_edge <= 2600 and 0 < fsize <= 750_000) or fn.lower().endswith(".png"):
                    kb_str = f", {fsize // 1024} KB" if fsize > 0 else ""
                    action, code, badge, reason = (
                        "quarantine",
                        "whatsapp_no_exif",
                        "WA",
                        f"No camera EXIF or GPS + messaging-sized ({w}x{h}{kb_str})",
                    )
                else:
                    action, code, badge, reason = (
                        "flag",
                        "no_camera_exif",
                        "NO-EXIF",
                        f"No camera EXIF or GPS ({w}x{h}) — verify on-trip",
                    )
            elif (not exif_checked) and (0 < long_edge <= 1600) and (0 < fsize <= 450_000):
                action, code, badge, reason = (
                    "quarantine",
                    "whatsapp_compressed",
                    "WA",
                    f"WhatsApp-sized photo with no GPS ({w}x{h}, {fsize // 1024} KB)",
                )

    # 4. ★ Google Photos Starred override: NEVER auto-quarantine something the family starred!
    if action == "quarantine" and r.get("gp_starred"):
        return ("flag", f"{code}_starred", "", f"{reason} — kept because ★ GP Starred")

    return (action, code, badge, reason)


def filter_off_trip_items(
    items: list[dict[str, Any]],
    *,
    keep_whatsapp: bool = False,
    no_geofence: bool = False,
    max_km: float = 500.0,
    manual_center: tuple[float, float] | None = None,
    rescue_set: set[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Split valid items into (kept_items, quarantined_items, trip_clusters)."""
    trip_clusters = [] if no_geofence else detect_trip_geo_clusters(items, manual_center=manual_center)
    days = sorted({local_dt_str(int(r.get("ts") or 0), int(r.get("tz") or 0))[:10] for r in items if r.get("ts")})
    first_day = days[0] if days else ""
    last_day = days[-1] if days else ""

    kept: list[dict[str, Any]] = []
    quarantined: list[dict[str, Any]] = []
    for r in items:
        action, code, badge, reason = classify_trip_relevance(
            r,
            trip_clusters=trip_clusters,
            max_km=max_km,
            first_day=first_day,
            last_day=last_day,
            keep_whatsapp=keep_whatsapp,
            no_geofence=no_geofence,
            rescue_set=rescue_set,
        )
        if action == "quarantine":
            r["quarantine_code"] = code
            r["quarantine_badge"] = badge
            r["quarantine_reason"] = reason
            quarantined.append(r)
        else:
            if action == "flag":
                r["filter_flag"] = code
                if badge:
                    r["filter_badge"] = badge
                r["filter_note"] = reason
            elif code == "rescued":
                r["rescued_from_quarantine"] = True
            kept.append(r)

    return kept, quarantined, trip_clusters


def draw_contact_sheets(
    rows: list[dict[str, Any]],
    out_dir: str = "sheets",
    prefix: str = "sheet",
    show_account: bool = False,
) -> int:
    """Render 5x4 contact sheets with #number, gold ★ (GP Starred), 🎬 Video, ⧉ Burst, and warning badges."""
    os.makedirs(out_dir, exist_ok=True)
    for old in glob.glob(os.path.join(out_dir, f"{prefix}_*.jpg")):
        os.remove(old)
    C, R, CW, CH = 5, 4, 400, 300
    font_num = load_font(28)
    font_sm = load_font(18)
    count = 0
    for s in range(0, len(rows), C * R):
        chunk = rows[s : s + C * R]
        sheet = Image.new("RGB", (C * CW, R * CH), (30, 30, 30))
        d = ImageDraw.Draw(sheet)
        for k, r in enumerate(chunk):
            tp = f"thumbs/{r['n']:03d}.jpg"
            if not os.path.exists(tp):
                continue
            im = Image.open(tp).convert("RGB")
            im.thumbnail((CW - 6, CH - 6))
            cx, cy = (k % C) * CW, (k // C) * CH
            sheet.paste(im, (cx + (CW - im.width) // 2, cy + (CH - im.height) // 2))
            # Top-left yellow photo number
            num_txt = str(r["n"])
            nw = max(62, 16 + len(num_txt) * 16)
            d.rectangle([cx, cy, cx + nw, cy + 36], fill=(255, 220, 0))
            d.text((cx + 6, cy + 3), num_txt, fill=(0, 0, 0), font=font_num)
            # Top-left-offset warning badge for borderline off-trip / no-EXIF items
            if r.get("filter_badge"):
                ftxt = str(r["filter_badge"])[:8]
                fw = max(54, 14 + len(ftxt) * 11)
                d.rectangle([cx + nw + 4, cy + 2, cx + nw + 4 + fw, cy + 30], fill=(180, 83, 9))
                d.text((cx + nw + 10, cy + 5), ftxt, fill=(255, 255, 255), font=font_sm)
            # Top-right gold ★ badge for Google Photos Starred items
            if r.get("gp_starred"):
                star_txt = "★★" if len(r.get("gp_starred_by") or []) >= 2 else "★"
                sw = 52 if len(star_txt) == 2 else 36
                d.rectangle([cx + CW - sw - 2, cy + 2, cx + CW - 2, cy + 34], fill=(245, 158, 11))
                d.text((cx + CW - sw + 6, cy + 4), star_txt, fill=(255, 255, 255), font=font_sm)
            # Bottom-right video duration or burst count badge
            if r.get("is_video"):
                dur = float(r.get("video_dur_s") or 0)
                vtxt = f"VID {int(dur // 60)}:{int(dur % 60):02d}" if dur > 0 else "VID"
                vw = max(62, 14 + len(vtxt) * 10)
                d.rectangle([cx + CW - vw - 2, cy + CH - 28, cx + CW - 2, cy + CH - 2], fill=(4, 120, 87))
                d.text((cx + CW - vw + 6, cy + CH - 25), vtxt, fill=(255, 255, 255), font=font_sm)
            elif int(r.get("burst_size") or 0) >= 2:
                btxt = f"+{int(r['burst_size']) - 1} burst"
                bw = max(72, 14 + len(btxt) * 10)
                d.rectangle([cx + CW - bw - 2, cy + CH - 28, cx + CW - 2, cy + CH - 2], fill=(79, 70, 229))
                d.text((cx + CW - bw + 6, cy + CH - 25), btxt, fill=(255, 255, 255), font=font_sm)
            # Bottom-left account badge when multi-account
            if show_account and r.get("account"):
                atxt = str(r["account"])[:10]
                aw = max(44, 12 + len(atxt) * 10)
                d.rectangle([cx + 2, cy + CH - 26, cx + 2 + aw, cy + CH - 2], fill=(15, 23, 42))
                d.text((cx + 7, cy + CH - 24), atxt, fill=(226, 232, 240), font=font_sm)
        first_n, last_n = chunk[0]["n"], chunk[-1]["n"]
        sheet.save(os.path.join(out_dir, f"{prefix}_{first_n:03d}-{last_n:03d}.jpg"), quality=85)
        count += 1
    return count


def draw_quarantine_sheets(q_rows: list[dict[str, Any]], out_dir: str = "sheets") -> int:
    """Render quick-glance 5x4 contact sheets for quarantined WhatsApp/screenshot/off-trip items."""
    os.makedirs(out_dir, exist_ok=True)
    for old in glob.glob(os.path.join(out_dir, "quarantined_*.jpg")):
        os.remove(old)
    if not q_rows:
        return 0
    C, R, CW, CH = 5, 4, 400, 300
    font_num = load_font(26)
    font_sm = load_font(17)
    badge_colors = {
        "WA": (22, 163, 74),
        "SCRN": (100, 116, 139),
        "GPS": (220, 38, 38),
        "MSG": (124, 58, 237),
    }
    count = 0
    for idx, s in enumerate(range(0, len(q_rows), C * R), start=1):
        chunk = q_rows[s : s + C * R]
        sheet = Image.new("RGB", (C * CW, R * CH), (26, 18, 18))
        d = ImageDraw.Draw(sheet)
        for k, r in enumerate(chunk):
            tp = r.get("quarantine_thumb") or f"thumbs_quarantined/q{int(r['q']):03d}.jpg"
            if not os.path.exists(tp):
                continue
            im = Image.open(tp).convert("RGB")
            im.thumbnail((CW - 6, CH - 6))
            cx, cy = (k % C) * CW, (k // C) * CH
            sheet.paste(im, (cx + (CW - im.width) // 2, cy + (CH - im.height) // 2))
            q_tag = str(r.get("q_tag") or f"Q{int(r['q']):03d}")
            qw = max(84, 16 + len(q_tag) * 15)
            d.rectangle([cx, cy, cx + qw, cy + 34], fill=(220, 38, 38))
            d.text((cx + 6, cy + 4), q_tag, fill=(255, 255, 255), font=font_num)
            btxt = str(r.get("quarantine_badge") or "OFF")
            bw = max(50, 14 + len(btxt) * 11)
            d.rectangle([cx + CW - bw - 2, cy + 2, cx + CW - 2, cy + 30], fill=badge_colors.get(btxt, (180, 83, 9)))
            d.text((cx + CW - bw + 6, cy + 5), btxt, fill=(255, 255, 255), font=font_sm)
            if r.get("is_video"):
                dur = float(r.get("video_dur_s") or 0)
                vtxt = f"VID {int(dur // 60)}:{int(dur % 60):02d}" if dur > 0 else "VID"
                vw = max(62, 14 + len(vtxt) * 10)
                d.rectangle([cx + CW - vw - 2, cy + CH - 28, cx + CW - 2, cy + CH - 2], fill=(4, 120, 87))
                d.text((cx + CW - vw + 6, cy + CH - 25), vtxt, fill=(255, 255, 255), font=font_sm)
            meta = str(r.get("local") or "")[5:16]
            if r.get("account"):
                meta = f"{r['account']} {meta}".strip()
            if meta:
                m_disp = meta[:24]
                bb = d.textbbox((0, 0), m_disp, font=font_sm)
                mw = min(CW - 95, (bb[2] - bb[0]) + 14)
                d.rectangle([cx + 2, cy + CH - 26, cx + 2 + mw, cy + CH - 2], fill=(15, 23, 42))
                d.text((cx + 7, cy + CH - 24), m_disp, fill=(226, 232, 240), font=font_sm)
        sheet.save(os.path.join(out_dir, f"quarantined_{idx:02d}.jpg"), quality=85)
        count += 1
    return count


def rescue_from_quarantine(tokens: list[str]) -> None:
    """Standalone rescue: move specific Q001/id items from quarantined.json into items.json & regenerate sheets."""
    if not os.path.exists("quarantined.json") or not os.path.exists("items.json"):
        sys.exit("No quarantined.json / items.json in the current folder.")
    q_doc = json.load(open("quarantined.json", encoding="utf-8"))
    q_items: list[dict[str, Any]] = list(q_doc.get("items") or [])
    items: list[dict[str, Any]] = json.load(open("items.json", encoding="utf-8"))

    want = {str(t).strip().upper() for t in tokens if str(t).strip()}
    want_raw = {str(t).strip() for t in tokens if str(t).strip()}
    rescued: list[dict[str, Any]] = []
    remaining_q: list[dict[str, Any]] = []
    for qr in q_items:
        q_num = str(qr.get("q", ""))
        q_tag = str(qr.get("q_tag") or f"Q{int(qr.get('q', 0)):03d}").upper()
        fn = os.path.basename(str(qr.get("filename") or ""))
        if q_tag in want or f"Q{q_num}" in want or q_num in want or qr.get("id") in want_raw or (fn and fn in want_raw):
            rescued.append(qr)
        else:
            remaining_q.append(qr)

    if not rescued:
        sys.exit(f"No quarantined items matched {tokens}. Available tags: {[r.get('q_tag') for r in q_items[:20]]}")

    has_notes = bool(glob.glob("notes/*.json"))
    stage_dir = "_rescue_thumbs_tmp"
    os.makedirs(stage_dir, exist_ok=True)
    existing_thumbs: dict[str, str] = {}
    for r in items:
        src = f"thumbs/{r['n']:03d}.jpg"
        if os.path.exists(src):
            tmp = os.path.join(stage_dir, f"keep_{r['n']:05d}.jpg")
            shutil.copy2(src, tmp)
            existing_thumbs[r["id"]] = tmp
    for qr in rescued:
        src = qr.get("quarantine_thumb") or f"thumbs_quarantined/q{int(qr['q']):03d}.jpg"
        if os.path.exists(src):
            tmp = os.path.join(stage_dir, f"resc_{qr['q']:05d}.jpg")
            shutil.copy2(src, tmp)
            existing_thumbs[qr["id"]] = tmp
        for k in ("q", "q_tag", "quarantine_code", "quarantine_badge", "quarantine_reason", "quarantine_thumb"):
            qr.pop(k, None)
        qr["rescued_from_quarantine"] = True

    if has_notes:
        # Preserve existing photo numbers 1..N when review notes already exist
        start_n = max((int(r["n"]) for r in items), default=0) + 1
        for offset, qr in enumerate(rescued):
            qr["n"] = start_n + offset
            qr["mp"] = round(int(qr.get("w") or 0) * int(qr.get("h") or 0) / 1e6, 1)
            qr["orient"] = "L" if qr["w"] > qr["h"] * 1.05 else ("P" if qr["h"] > qr["w"] * 1.05 else "S")
            qr["local"] = qr.get("local") or local_dt_str(int(qr.get("ts") or 0), int(qr.get("tz") or 0))
            if qr["id"] in existing_thumbs:
                shutil.copy2(existing_thumbs[qr["id"]], f"thumbs/{qr['n']:03d}.jpg")
            items.append(qr)
        print(f"note: notes/*.json already exist -> appended {len(rescued)} rescued item(s) at #{start_n}..#{start_n + len(rescued) - 1} to keep existing numbers intact")
    else:
        combined = items + rescued
        combined.sort(key=lambda x: (x["ts"], x["id"]))
        for old in glob.glob("thumbs/*.jpg"):
            os.remove(old)
        prev_ts: int | None = None
        for i, r in enumerate(combined, start=1):
            r["n"] = i
            if r["id"] in existing_thumbs:
                shutil.copy2(existing_thumbs[r["id"]], f"thumbs/{i:03d}.jpg")
            r["mp"] = round(int(r.get("w") or 0) * int(r.get("h") or 0) / 1e6, 1)
            r["orient"] = "L" if r["w"] > r["h"] * 1.05 else ("P" if r["h"] > r["w"] * 1.05 else "S")
            r["local"] = local_dt_str(int(r.get("ts") or 0), int(r.get("tz") or 0))
            r["gap_min"] = None if prev_ts is None else round((r["ts"] - prev_ts) / 60000)
            prev_ts = r["ts"]
        items = combined

    shutil.rmtree(stage_dir, ignore_errors=True)
    json.dump(items, open("items.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    # Update remaining quarantine metadata & sheets
    summary: dict[str, int] = {}
    for qr in remaining_q:
        c = str(qr.get("quarantine_code") or "other")
        summary[c] = summary.get(c, 0) + 1
    q_doc["count"] = len(remaining_q)
    q_doc["summary"] = summary
    q_doc["items"] = remaining_q
    json.dump(q_doc, open("quarantined.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    accounts = sorted({r.get("account", "") for r in items if r.get("account")})
    draw_contact_sheets(items, out_dir="sheets", prefix="sheet", show_account=len(accounts) > 1)
    draw_quarantine_sheets(remaining_q, out_dir="sheets")
    rescued_ns = [r["n"] for r in items if r["id"] in {x["id"] for x in rescued}]
    print(f"Rescued {len(rescued)} item(s) from quarantine -> now #{rescued_ns} in items.json ({len(remaining_q)} remaining in quarantined.json)")


def _download_thumbs(
    items: list[dict[str, Any]],
    raw_dir: str,
    cookies: str | None = None,
) -> dict[str, str]:
    """Download 600 px previews into raw_dir keyed by item id (supports local_path for offline tests)."""
    os.makedirs(raw_dir, exist_ok=True)
    paths: dict[str, str] = {}
    jobs: list[tuple[str, str]] = []
    for idx, r in enumerate(items):
        dest = os.path.join(raw_dir, f"raw_{idx:05d}.jpg")
        paths[r["id"]] = dest
        if r.get("local_path") and os.path.exists(r["local_path"]):
            with Image.open(r["local_path"]) as im:
                rgb = im.convert("RGB")
                rgb.thumbnail((600, 600))
                rgb.save(dest, "JPEG", quality=88)
        elif not os.path.exists(dest) or os.path.getsize(dest) < 500:
            url = r["url"]
            thumb_url = url if "=w" in url else f"{url}=w600-h600-no"
            jobs.append((thumb_url, dest))

    if jobs:
        cookie_flag = f"-b {shlex_quote(cookies)} " if cookies else ""
        job_lines = "\n".join(f"{u} {d}" for u, d in jobs)
        cmd = f"xargs -P 12 -L 1 bash -c 'curl -sL {cookie_flag}-o \"$1\" \"$0\"'"
        subprocess.run(["bash", "-c", cmd], input=job_lines, text=True)
    return paths


def shlex_quote(s: str) -> str:
    return "'" + s.replace("'", "'\"'\"'") + "'"


def apply_favorites_link(
    valid_items: list[dict[str, Any]],
    thumb_paths: dict[str, str],
    fav_source: str,
    cookies: str | None = None,
) -> int:
    """Tag gp_starred=True by matching against a public Favorites shared album URL (or local JSON export)
    using exact item id / dedup_key first, falling back to perceptual dHash + pHash matching."""
    if os.path.exists(fav_source):
        doc = json.load(open(fav_source, encoding="utf-8"))
        fav_items = doc.get("items") if isinstance(doc, dict) else (doc if isinstance(doc, list) else [])
    else:
        fav_url = resolve(fav_source)
        fav_items, _, _ = items_from_share(fav_url)

    if not fav_items:
        return 0

    by_id = {r["id"]: r for r in valid_items}
    by_dedup = {r["dedup_key"]: r for r in valid_items if r.get("dedup_key")}
    matched_ids: set[str] = set()
    unmatched_favs: list[dict[str, Any]] = []

    def _tag(r: dict[str, Any]) -> None:
        r["gp_starred"] = True
        by = list(r.get("gp_starred_by") or [])
        if "favorites_link" not in by:
            by.append("favorites_link")
        r["gp_starred_by"] = by
        matched_ids.add(r["id"])

    for fi in fav_items:
        if not isinstance(fi, dict):
            continue
        hit = by_id.get(str(fi.get("id") or ""))
        if hit is None and fi.get("dedup_key"):
            hit = by_dedup.get(str(fi["dedup_key"]))
        if hit is not None:
            _tag(hit)
        elif fi.get("url") or fi.get("local_path"):
            unmatched_favs.append(fi)

    # Perceptual dHash + pHash fallback for shared-album copies whose mediaKey differs
    if unmatched_favs and valid_items:
        fav_stage = "_favs_stage"
        fav_thumbs = _download_thumbs(unmatched_favs, fav_stage, cookies=cookies)
        cand_rows = [r for r in valid_items if r["id"] not in matched_ids and os.path.exists(thumb_paths.get(r["id"], ""))]
        if cand_rows:
            cand_dh = np.zeros((len(cand_rows), 128), dtype=np.uint8)
            cand_ph = np.zeros((len(cand_rows), 64), dtype=np.uint8)
            for idx, r in enumerate(cand_rows):
                with Image.open(thumb_paths[r["id"]]) as im:
                    rgb = im.convert("RGB")
                    cand_dh[idx] = compute_dhash(rgb)
                    cand_ph[idx] = compute_phash(rgb)
            for fi in unmatched_favs:
                ftp = fav_thumbs.get(str(fi.get("id") or ""), "")
                if not ftp or not os.path.exists(ftp) or os.path.getsize(ftp) < 200:
                    continue
                try:
                    with Image.open(ftp) as im:
                        rgb = im.convert("RGB")
                        fdh = compute_dhash(rgb)
                        fph = compute_phash(rgb)
                except Exception:
                    continue
                dh_dists = np.sum(cand_dh != fdh, axis=1)
                best_idx = int(np.argmin(dh_dists))
                if int(dh_dists[best_idx]) <= 4 and int(np.sum(cand_ph[best_idx] != fph)) <= 4:
                    _tag(cand_rows[best_idx])
        shutil.rmtree(fav_stage, ignore_errors=True)

    return len(matched_ids)


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Fetch Google Photos album or dual-account date-range exports.")
    p.add_argument("link", nargs="?", default="", help="Shared Google Photos link (photos.app.goo.gl/... or photos.google.com/share/...)")
    p.add_argument("legacy_dest", nargs="?", default="", help="Optional destination folder (legacy positional arg)")
    p.add_argument("--sources", nargs="+", default=[], help="One or more JSON manifests exported by scripts/gphotos_pull.js")
    p.add_argument("--from-dir", default="", help="Directory of *.json manifests exported by scripts/gphotos_pull.js")
    p.add_argument("--start", default="", help="Filter start local date (YYYY-MM-DD, inclusive)")
    p.add_argument("--end", default="", help="Filter end local date (YYYY-MM-DD, inclusive)")
    p.add_argument("--starred", nargs="*", default=[], help="Optional JSON file(s) of Google Photos Favorites (from gphotosPull.pullFavorites)")
    p.add_argument("--favorites-link", default="", help="Optional public shared Google Photos album URL of Favorites (matched by ID or perceptual dHash)")
    p.add_argument("--sync", action="store_true", help="Preserve existing photo #n in items.json and append only newly added items (automatic when items.json exists unless --fresh)")
    p.add_argument("--fresh", action="store_true", help="Force a clean renumber 1..N from scratch even if items.json exists")
    p.add_argument("--dest", default="", help="Destination album folder")
    p.add_argument("--cookies", default="", help="Optional Netscape cookies.txt for authenticated CDN downloads")
    p.add_argument("--no-cross-phone-dedup", action="store_true", help="Skip visual cross-phone duplicate resolution")
    p.add_argument("--no-trip-filter", action="store_true", help="Disable automatic WhatsApp / screenshot / off-trip GPS quarantine")
    p.add_argument("--trip-filter", action="store_true", help="Force-enable WhatsApp / off-trip quarantine even on shared-album links")
    p.add_argument("--keep-whatsapp", action="store_true", help="Do not quarantine WhatsApp/messaging files (still filters screenshots and off-trip GPS)")
    p.add_argument("--no-geofence", action="store_true", help="Disable automatic trip GPS geofence outlier filter")
    p.add_argument("--trip-radius-km", type=float, default=500.0, help="Max km from detected trip GPS cluster(s) before quarantining middle-day outliers (default: 500)")
    p.add_argument("--trip-center", default="", help="Optional manual trip center 'lat,lng' for GPS geofence (auto-detected by default)")
    p.add_argument("--rescue", nargs="*", default=[], help="Rescue quarantined item(s) by Q001 tag or item id (works standalone or during fetch)")
    p.add_argument("--dedup-bursts", action="store_true", help="Automatically run dedup_bursts.py after fetching")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    dest = args.dest or args.legacy_dest
    # Resolve source paths before changing directories!
    source_files = [os.path.abspath(s) for s in args.sources]
    if args.from_dir:
        source_files.extend(sorted(os.path.abspath(f) for f in glob.glob(os.path.join(args.from_dir, "*.json"))))
    starred_files = [os.path.abspath(s) for s in (args.starred or [])]
    fav_link_arg = os.path.abspath(args.favorites_link) if (args.favorites_link and os.path.exists(args.favorites_link)) else args.favorites_link
    cookies_path = os.path.abspath(args.cookies) if args.cookies else None

    if dest:
        os.makedirs(dest, exist_ok=True)
        os.chdir(dest)

    # Standalone rescue mode: python3 fetch_album.py --rescue Q002 Q005
    if args.rescue and not args.link and not source_files:
        rescue_from_quarantine(args.rescue)
        if args.dedup_bursts:
            script_dir = os.path.dirname(os.path.abspath(__file__))
            if script_dir not in sys.path:
                sys.path.insert(0, script_dir)
            import dedup_bursts
            dedup_bursts.main([])
        return

    if not args.link and not source_files:
        sys.exit(
            "Provide either a shared album link OR --sources / --from-dir JSON exports from scripts/gphotos_pull.js.\n"
            "Examples:\n"
            '  python3 fetch_album.py "https://photos.app.goo.gl/XXXX"\n'
            "  python3 fetch_album.py --sources sources/me.json sources/wife.json --start 2026-07-10 --end 2026-07-24\n"
            "  python3 fetch_album.py --rescue Q002"
        )

    existing_rows: list[dict[str, Any]] = []
    if not args.fresh and os.path.exists("items.json"):
        existing_rows = json.load(open("items.json", encoding="utf-8"))
    sync_mode = bool(existing_rows) and not args.fresh

    if source_files:
        items = load_source_manifests(source_files, start_date=args.start, end_date=args.end)
    else:
        url = resolve(args.link)
        items, _, _ = items_from_share(url)

    for sf in starred_files:
        m_cnt = apply_starred_file(items, sf)
        print(f"starred file {os.path.basename(sf)}: tagged {m_cnt} ★ items")

    if not items:
        sys.exit("No items found for the specified album / date range.")

    # Pass 1: exact mediaKey / dedup_key dedup (keeps higher-res original + unions ★ stars)
    items, exact_log = dedup_exact_keys(items)
    if exact_log:
        print(f"exact key dedup: merged {len(exact_log)} duplicates (kept higher-res originals)")

    # Download thumbs into staging folder so visual cross-phone dedup & quarantine can inspect them before numbering
    raw_dir = "_thumbs_stage"
    thumb_paths = _download_thumbs(items, raw_dir, cookies=cookies_path)

    # Compute preview stats on every staged thumbnail before visual dedup (sharpness acts as tie-breaker)
    valid_items: list[dict[str, Any]] = []
    for r in items:
        tp = thumb_paths.get(r["id"], "")
        if not tp or not os.path.exists(tp) or os.path.getsize(tp) < 200:
            print(f"warning: missing thumbnail for {r['id']} ({r.get('account', '')}), skipping")
            continue
        try:
            with Image.open(tp) as im:
                rgb = im.convert("RGB")
                r.update(stats(rgb))
                if not r.get("w") or not r.get("h"):
                    r["w"], r["h"] = rgb.size
        except Exception as exc:
            print(f"warning: unreadable thumbnail for {r['id']}: {exc}")
            continue
        valid_items.append(r)

    # Pass 2: cross-phone visual duplicate resolution (WhatsApp/AirDrop copies of spouse originals -> merged first!)
    visual_log: list[dict[str, Any]] = []
    if not args.no_cross_phone_dedup and len(valid_items) > 1:
        valid_items, visual_log = dedup_cross_phone_visual(valid_items, thumb_paths)
        if visual_log:
            stars_saved = sum(1 for d in visual_log if d.get("transferred_star"))
            print(
                f"cross-phone visual dedup: merged {len(visual_log)} duplicates "
                f"(kept higher-res originals; {stars_saved} ★ stars preserved)"
            )

    # Optional --favorites-link fallback (matches by ID, dedup_key, or perceptual dHash)
    if fav_link_arg:
        fav_cnt = apply_favorites_link(valid_items, thumb_paths, fav_link_arg, cookies=cookies_path)
        print(f"favorites link: tagged {fav_cnt} ★ items")

    all_dedup_log = exact_log + visual_log
    if all_dedup_log or source_files:
        json.dump(
            {
                "exact_merged": len(exact_log),
                "visual_merged": len(visual_log),
                "total_merged": len(all_dedup_log),
                "entries": all_dedup_log,
            },
            open("dedup_report.json", "w", encoding="utf-8"),
            ensure_ascii=False,
            indent=2,
        )

    # Pass 3: Trip Relevance & WhatsApp / Screenshot / Off-Trip GPS Quarantine
    # Default ON for date-range timeline pulls (--sources / --from-dir); opt-in for hand-curated shared links.
    run_trip_filter = (bool(source_files) or args.trip_filter) and not args.no_trip_filter
    quarantined_items: list[dict[str, Any]] = []
    trip_clusters: list[dict[str, Any]] = []
    if run_trip_filter:
        manual_center = None
        if args.trip_center:
            parts = [p.strip() for p in args.trip_center.split(",")]
            if len(parts) == 2:
                manual_center = (float(parts[0]), float(parts[1]))
        rescue_set = {str(x).strip() for x in (args.rescue or []) if str(x).strip()}
        valid_items, quarantined_items, trip_clusters = filter_off_trip_items(
            valid_items,
            keep_whatsapp=args.keep_whatsapp,
            no_geofence=args.no_geofence,
            max_km=float(args.trip_radius_km),
            manual_center=manual_center,
            rescue_set=rescue_set,
        )

    # Persist quarantined items safely with quick-glance contact sheet(s)
    if quarantined_items:
        quarantined_items.sort(key=lambda x: (x["ts"], x["id"]))
        os.makedirs("thumbs_quarantined", exist_ok=True)
        for old in glob.glob("thumbs_quarantined/*.jpg"):
            os.remove(old)
        q_summary: dict[str, int] = {}
        for qi, qr in enumerate(quarantined_items, start=1):
            qr["q"] = qi
            qr["q_tag"] = f"Q{qi:03d}"
            qr["local"] = local_dt_str(int(qr.get("ts") or 0), int(qr.get("tz") or 0))
            dst_q = f"thumbs_quarantined/q{qi:03d}.jpg"
            src_q = thumb_paths.get(qr["id"], "")
            if src_q and os.path.exists(src_q):
                shutil.copy2(src_q, dst_q)
            qr["quarantine_thumb"] = dst_q
            c = str(qr.get("quarantine_code") or "other")
            q_summary[c] = q_summary.get(c, 0) + 1
        json.dump(
            {
                "count": len(quarantined_items),
                "summary": q_summary,
                "trip_clusters": trip_clusters,
                "items": quarantined_items,
            },
            open("quarantined.json", "w", encoding="utf-8"),
            ensure_ascii=False,
            indent=1,
        )
        n_q_sheets = draw_quarantine_sheets(quarantined_items, out_dir="sheets")
        q_vids = sum(1 for qr in quarantined_items if qr.get("is_video"))
        print(
            f"trip filter quarantined {len(quarantined_items)} unrelated item(s) "
            f"({len(quarantined_items) - q_vids} photos, {q_vids} videos): {q_summary}"
        )
        print(
            f"  review quarantined thumbs in sheets/quarantined_01.jpg ({n_q_sheets} sheet(s)); "
            f"to rescue any false positive: python3 fetch_album.py --rescue Q001 ..."
        )
    elif run_trip_filter:
        draw_quarantine_sheets([], out_dir="sheets")
        json.dump(
            {"count": 0, "summary": {}, "trip_clusters": trip_clusters, "items": []},
            open("quarantined.json", "w", encoding="utf-8"),
            ensure_ascii=False,
            indent=1,
        )

    valid_items.sort(key=lambda x: (x["ts"], x["id"]))
    os.makedirs("thumbs", exist_ok=True)
    os.makedirs("sheets", exist_ok=True)

    rows: list[dict[str, Any]] = []
    new_rows: list[dict[str, Any]] = []
    removed_count = 0

    if sync_mode:
        # Incremental stable sync: preserve EVERY existing photo's #n by ID, dedup_key, merged_dups, or perceptual dHash
        by_id: dict[str, dict[str, Any]] = {}
        by_dedup: dict[str, dict[str, Any]] = {}
        for er in existing_rows:
            if er.get("id"):
                by_id[str(er["id"])] = er
            if er.get("dedup_key"):
                by_dedup[str(er["dedup_key"])] = er
            for md in er.get("merged_dups") or []:
                if isinstance(md, dict) and md.get("dropped_id"):
                    by_id[str(md["dropped_id"])] = er

        # Precompute perceptual hashes on existing thumbs for cross-phone sync matching
        ex_hash_rows: list[dict[str, Any]] = []
        ex_dh_list: list[np.ndarray] = []
        ex_ph_list: list[np.ndarray] = []
        for er in existing_rows:
            etp = f"thumbs/{int(er['n']):03d}.jpg"
            if os.path.exists(etp):
                try:
                    with Image.open(etp) as im:
                        rgb = im.convert("RGB")
                        ex_dh_list.append(compute_dhash(rgb))
                        ex_ph_list.append(compute_phash(rgb))
                        ex_hash_rows.append(er)
                except Exception:
                    pass
        ex_dh = np.vstack(ex_dh_list) if ex_dh_list else np.zeros((0, 128), dtype=np.uint8)
        ex_ph = np.vstack(ex_ph_list) if ex_ph_list else np.zeros((0, 64), dtype=np.uint8)

        next_n = max((int(er["n"]) for er in existing_rows), default=0) + 1
        seen_existing_ns: set[int] = set()

        for r in valid_items:
            matched = by_id.get(r["id"])
            if matched is None and r.get("dedup_key"):
                matched = by_dedup.get(r["dedup_key"])
            # Also check any merged_dups dropped_ids on incoming item
            if matched is None:
                for md in r.get("merged_dups") or []:
                    if isinstance(md, dict) and md.get("dropped_id") in by_id:
                        matched = by_id[str(md["dropped_id"])]
                        break
            # Perceptual fallback against existing thumbnails (catches re-shared WhatsApp / cross-phone copy on sync)
            if matched is None and len(ex_hash_rows) > 0 and os.path.exists(thumb_paths.get(r["id"], "")):
                try:
                    with Image.open(thumb_paths[r["id"]]) as im:
                        rgb = im.convert("RGB")
                        rdh = compute_dhash(rgb)
                        rph = compute_phash(rgb)
                    dh_d = np.sum(ex_dh != rdh, axis=1)
                    bi = int(np.argmin(dh_d))
                    if int(dh_d[bi]) <= 4 and int(np.sum(ex_ph[bi] != rph)) <= 3:
                        cand_er = ex_hash_rows[bi]
                        if bool(cand_er.get("is_video")) == bool(r.get("is_video")):
                            matched = cand_er
                except Exception:
                    pass

            if matched is not None:
                seen_existing_ns.add(int(matched["n"]))
                # Preserve exact #n; upgrade URL/dimensions if incoming is equal or higher res, union ★ stars & GPS
                in_px = int(r.get("w") or 0) * int(r.get("h") or 0)
                ex_px = int(matched.get("w") or 0) * int(matched.get("h") or 0)
                if in_px >= ex_px or r["id"] == matched.get("id"):
                    matched["url"] = r["url"]
                    if r.get("share_url"):
                        matched["share_url"] = r["share_url"]
                    if r.get("video_url"):
                        matched["video_url"] = r["video_url"]
                    if r.get("w") and r.get("h"):
                        matched["w"], matched["h"] = r["w"], r["h"]
                        matched["mp"] = round(r["w"] * r["h"] / 1e6, 1)
                    matched["is_video"] = bool(r.get("is_video"))
                    if r.get("video_dur_s"):
                        matched["video_dur_s"] = r["video_dur_s"]
                if r.get("gp_starred"):
                    matched["gp_starred"] = True
                star_by = list(dict.fromkeys(list(matched.get("gp_starred_by") or []) + list(r.get("gp_starred_by") or [])))
                if star_by:
                    matched["gp_starred_by"] = star_by
                if (not matched.get("geo") or matched["geo"].get("lat") is None) and r.get("geo"):
                    matched["geo"] = r["geo"]
                if not matched.get("filename") and r.get("filename"):
                    matched["filename"] = r["filename"]
                matched.pop("missing_from_album", None)
                etp = f"thumbs/{int(matched['n']):03d}.jpg"
                if (not os.path.exists(etp) or os.path.getsize(etp) < 500) and r["id"] in thumb_paths:
                    shutil.copy2(thumb_paths[r["id"]], etp)
            else:
                r["n"] = next_n
                next_n += 1
                r["added_in_sync"] = True
                shutil.copy2(thumb_paths[r["id"]], f"thumbs/{r['n']:03d}.jpg")
                r["mp"] = round(r["w"] * r["h"] / 1e6, 1)
                r["orient"] = "L" if r["w"] > r["h"] * 1.05 else ("P" if r["h"] > r["w"] * 1.05 else "S")
                r["local"] = local_dt_str(r["ts"], r["tz"])
                new_rows.append(r)

        for er in existing_rows:
            if int(er["n"]) not in seen_existing_ns:
                er["missing_from_album"] = True
                removed_count += 1

        rows = existing_rows + new_rows
        # Recompute chronological gap_min across all items without changing any item's stable #n
        prev_ts: int | None = None
        for r in sorted(rows, key=lambda x: (int(x.get("ts") or 0), int(x["n"]))):
            r["gap_min"] = None if prev_ts is None else round((int(r.get("ts") or 0) - prev_ts) / 60000)
            prev_ts = int(r.get("ts") or 0)
        rows.sort(key=lambda r: int(r["n"]))
    else:
        for old in glob.glob("thumbs/*.jpg"):
            os.remove(old)
        prev_ts = None
        for i, r in enumerate(valid_items, start=1):
            r["n"] = i
            shutil.copy2(thumb_paths[r["id"]], f"thumbs/{i:03d}.jpg")
            r["mp"] = round(r["w"] * r["h"] / 1e6, 1)
            r["orient"] = "L" if r["w"] > r["h"] * 1.05 else ("P" if r["h"] > r["w"] * 1.05 else "S")
            r["local"] = local_dt_str(r["ts"], r["tz"])
            r["gap_min"] = None if prev_ts is None else round((r["ts"] - prev_ts) / 60000)
            prev_ts = r["ts"]
            rows.append(r)

    shutil.rmtree(raw_dir, ignore_errors=True)
    json.dump(rows, open("items.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    accounts = sorted({r.get("account", "") for r in rows if r.get("account")})
    if sync_mode:
        n_new_sheets = draw_contact_sheets(new_rows, out_dir="sheets", prefix="sheet_new", show_account=len(accounts) > 1)
        if new_rows:
            print(
                f"Sync complete: {len(existing_rows)} existing preserved (numbers unchanged), "
                f"{len(new_rows)} new added (#{new_rows[0]['n']}–#{new_rows[-1]['n']}), "
                f"{n_new_sheets} new contact sheet(s)"
                + (f", {removed_count} no longer in source" if removed_count else "")
            )
        else:
            print(
                f"Sync complete: 0 new items ({len(existing_rows)} existing preserved, URLs & ★ refreshed"
                + (f", {removed_count} no longer in source" if removed_count else "")
                + ")"
            )
    else:
        n_sheets = draw_contact_sheets(rows, out_dir="sheets", prefix="sheet", show_account=len(accounts) > 1)
        days: dict[str, int] = {}
        for r in rows:
            days[r["local"][:10]] = days.get(r["local"][:10], 0) + 1
        n_vids = sum(1 for r in rows if r.get("is_video"))
        n_photos = len(rows) - n_vids
        print(
            f"{len(rows)} items ({n_photos} photos, {n_vids} videos), {len(days)} days, "
            f"{len(accounts)} account(s) {accounts}, {n_sheets} contact sheets"
        )

    n_starred = sum(1 for r in rows if r.get("gp_starred"))
    starred_nums = [r["n"] for r in rows if r.get("gp_starred")]
    n_geo = sum(1 for r in rows if r.get("geo") and r["geo"].get("lat") is not None)
    n_flagged = sum(1 for r in rows if r.get("filter_flag"))
    if n_starred:
        preview = starred_nums[:25]
        suffix = f" ... (+{len(starred_nums) - 25} more)" if len(starred_nums) > 25 else ""
        print(f"★ Google Photos Starred: {n_starred} items -> #{preview}{suffix}")
    if n_flagged:
        flagged_nums = [r["n"] for r in rows if r.get("filter_flag")]
        print(f"⚠ borderline filter flags (kept for review): {n_flagged} items -> #{flagged_nums[:20]}")
    if n_geo:
        print(f"GPS coordinates already present on {n_geo}/{len(rows)} items")

    if args.dedup_bursts:
        script_dir = os.path.dirname(os.path.abspath(__file__))
        if script_dir not in sys.path:
            sys.path.insert(0, script_dir)
        import dedup_bursts
        dedup_bursts.main([])


if __name__ == "__main__":
    main()
