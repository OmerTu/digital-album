"""Download a shared Google Photos album: metadata, previews and numbered contact sheets.

Usage (run inside a new or existing album folder):
    python3 fetch_album.py "https://photos.app.goo.gl/XXXX" [dest_dir]
    python3 fetch_album.py "https://photos.app.goo.gl/XXXX" [dest_dir] --sync   # append newly added items without renumbering
    python3 fetch_album.py "https://photos.app.goo.gl/XXXX" [dest_dir] --fresh  # force a clean renumber from scratch

Writes items.json (one row per photo, numbered 1..N by camera time on initial fetch; subsequent runs
preserve existing photo numbers by Google Photos item ID and append only newly added items as max_n+1..),
thumbs/NNN.jpg (600 px), sheets/sheet_AAA-BBB.jpg (20 numbered photos per sheet, or sheets/sheet_new_... on sync),
and photo stats (sharpness, brightness, contrast, saturation) used later for tuning.
The public share link works without signing in, but it hides GPS locations (see SKILL.md).
"""
import json
import os
import re
import subprocess
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone

import numpy as np
from PIL import Image, ImageDraw, ImageFont

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/128 Safari/537.36"


def curl(url: str, data: str | None = None) -> str:
    """GET/POST with curl (python's own SSL certs fail on this Mac)."""
    cmd = ["curl", "-sL", "-A", UA, url]
    if data is not None:
        cmd[2:2] = ["-H", "Content-Type: application/x-www-form-urlencoded;charset=UTF-8", "--data", data]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=120).stdout


def resolve(url: str) -> str:
    """photos.app.goo.gl short links open an interstitial page; find the real share URL inside it."""
    if "photos.google.com/share" in url:
        return url
    # with a non-browser user agent the short link answers with a plain 302 redirect
    loc = subprocess.run(["curl", "-s", "-o", "/dev/null", "-w", "%{redirect_url}", "-A", "curl/8", url],
                         capture_output=True, text=True, timeout=60).stdout.strip()
    m = re.match(r"https://photos\.google\.com/share/\S+", loc)
    if not m:
        sys.exit("Could not resolve the short link — open it in the browser and paste the full photos.google.com/share/... URL")
    return m.group(0).replace("\\u0026", "&").replace("&amp;", "&")


def items_from_share(url: str) -> tuple[list[list], str, str]:
    """All album items: first 300 are in the page (AF_initDataCallback ds:1), the rest via the snAcKc RPC."""
    html = curl(url + ("&" if "?" in url else "?") + "hl=en")
    m = re.search(r"AF_initDataCallback\(\{key: 'ds:1'.*?data:(.*?), sideChannel: \{\}\}\);", html, re.S)
    d = json.loads(m.group(1))
    items, tok, album, key = list(d[1]), d[2], d[3][0], d[3][19]
    fsid = re.search(r'"FdrFJe":"([^"]+)"', html).group(1)
    bl = re.search(r'"cfb2h":"([^"]+)"', html).group(1)
    while tok:
        req = [[["snAcKc", json.dumps([album, tok, None, key]), None, "generic"]]]
        body = urllib.parse.urlencode({"f.req": json.dumps(req)})
        rpc = (f"https://photos.google.com/_/PhotosUi/data/batchexecute?rpcids=snAcKc&source-path=/share/{album}"
               f"&f.sid={fsid}&bl={bl}&hl=en&_reqid=123456&rt=c")
        line = next(l for l in curl(rpc, body).split("\n") if "wrb.fr" in l)
        p = json.loads(json.loads(line)[0][2])
        items += p[1] or []
        tok = p[2]
    print(f"album {album[:12]}…: {len(items)} items")
    json.dump({"url": url, "album": album, "key": key, "items": items}, open("raw_items.json", "w"))
    return items, album, key


def stats(im: Image.Image) -> dict[str, float]:
    """Sharpness (Laplacian variance), brightness, contrast, saturation of a preview."""
    g = np.asarray(im.convert("L"), dtype=float)
    lap = g[1:-1, 1:-1] * 4 - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]
    hsv = np.asarray(im.convert("HSV"), dtype=float)
    return {"sharp": round(float(lap.var()), 1), "bright": round(float(g.mean()), 1),
            "contrast": round(float(g.std()), 1), "sat": round(float(hsv[..., 1].mean()), 1)}


def _build_sheets(rows_to_sheet: list[dict], prefix: str = "sheet_") -> list[str]:
    """Render 5 x 4 contact sheets for the given rows and return saved filenames."""
    if not rows_to_sheet:
        return []
    C, R, CW, CH = 5, 4, 400, 300
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 30)
    except OSError:
        font = ImageFont.load_default()
    written: list[str] = []
    for s in range(0, len(rows_to_sheet), C * R):
        batch = rows_to_sheet[s:s + C * R]
        sheet = Image.new("RGB", (C * CW, R * CH), (30, 30, 30))
        d = ImageDraw.Draw(sheet)
        for k, r in enumerate(batch):
            im = Image.open(f"thumbs/{r['n']:03d}.jpg").convert("RGB")
            im.thumbnail((CW - 6, CH - 6))
            cx, cy = (k % C) * CW, (k // C) * CH
            sheet.paste(im, (cx + (CW - im.width) // 2, cy + (CH - im.height) // 2))
            lbl = str(r["n"])
            box_w = max(64, 18 * len(lbl) + 14)
            d.rectangle([cx, cy, cx + box_w, cy + 38], fill=(255, 220, 0))
            d.text((cx + 5, cy + 3), lbl, fill=(0, 0, 0), font=font)
        out_name = f"sheets/{prefix}{batch[0]['n']:03d}-{batch[-1]['n']:03d}.jpg"
        sheet.save(out_name, quality=85)
        written.append(out_name)
    return written


def _row_from_raw(x: list, n: int, album: str, key: str) -> dict:
    meta = x[9] if len(x) > 9 and isinstance(x[9], dict) else {}
    vid = meta.get("76647426")
    is_vid = bool(vid)
    dur = round(vid[0] / 1000, 1) if (is_vid and isinstance(vid, list) and vid and vid[0]) else 0.0
    share_url = f"https://photos.google.com/share/{album}/photo/{x[0]}?key={key}" if album and key else ""
    return {
        "n": n, "id": x[0], "url": x[1][0], "w": x[1][1], "h": x[1][2],
        "ts": x[2], "tz": x[4] or 0,
        "is_video": is_vid, "video_dur_s": dur, "share_url": share_url,
    }


def main() -> None:
    """Fetch everything into the current folder (preserving stable photo #s when syncing an existing album)."""
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    pos = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not pos:
        sys.exit("Usage: python3 fetch_album.py <share-url> [dest_dir] [--sync] [--fresh]")
    if len(pos) > 1:
        os.makedirs(pos[1], exist_ok=True)
        os.chdir(pos[1])
    fresh = "--fresh" in flags
    url = resolve(pos[0])
    items, album, key = items_from_share(url)
    items = sorted(items, key=lambda x: x[2])  # camera time order
    os.makedirs("thumbs", exist_ok=True)
    os.makedirs("sheets", exist_ok=True)

    existing_rows: list[dict] = []
    if not fresh and os.path.exists("items.json"):
        existing_rows = json.load(open("items.json"))

    sync_mode = bool(existing_rows) and not fresh
    if sync_mode:
        by_id = {r["id"]: r for r in existing_rows if r.get("id")}
        next_n = max((int(r["n"]) for r in existing_rows), default=0) + 1
        seen_ids: set[str] = set()
        new_rows: list[dict] = []
        for x in items:
            gid = x[0]
            seen_ids.add(gid)
            if gid in by_id:
                # Preserve exact photo number & stats; refresh CDN URL / share link / video duration
                fresh_meta = _row_from_raw(x, by_id[gid]["n"], album, key)
                by_id[gid]["url"] = fresh_meta["url"]
                by_id[gid]["share_url"] = fresh_meta["share_url"]
                by_id[gid]["w"] = fresh_meta["w"]
                by_id[gid]["h"] = fresh_meta["h"]
                by_id[gid]["is_video"] = fresh_meta["is_video"]
                by_id[gid]["video_dur_s"] = fresh_meta["video_dur_s"]
                by_id[gid].pop("missing_from_album", None)
            else:
                r = _row_from_raw(x, next_n, album, key)
                r["added_in_sync"] = True
                new_rows.append(r)
                next_n += 1
        removed_count = 0
        for r in existing_rows:
            if r.get("id") and r["id"] not in seen_ids:
                r["missing_from_album"] = True
                removed_count += 1
        rows = existing_rows + new_rows
        to_download = [r for r in rows if not os.path.exists(f"thumbs/{r['n']:03d}.jpg") or os.path.getsize(f"thumbs/{r['n']:03d}.jpg") < 500]
        to_stat = new_rows + [r for r in existing_rows if "sharp" not in r]
    else:
        rows = [_row_from_raw(x, i + 1, album, key) for i, x in enumerate(items)]
        new_rows = rows
        removed_count = 0
        to_download = rows
        to_stat = rows

    if to_download:
        jobs = "\n".join(f"{r['url']}=w600-h600 thumbs/{r['n']:03d}.jpg" for r in to_download)
        subprocess.run(["bash", "-c", "xargs -P 12 -L 1 bash -c 'curl -s -o \"$1\" \"$0\"'"], input=jobs, text=True)

    for r in to_stat:
        im = Image.open(f"thumbs/{r['n']:03d}.jpg").convert("RGB")
        r.update(stats(im))
        r["mp"] = round(r["w"] * r["h"] / 1e6, 1)
        r["orient"] = "L" if r["w"] > r["h"] * 1.05 else ("P" if r["h"] > r["w"] * 1.05 else "S")
        r["local"] = (datetime.fromtimestamp(r["ts"] / 1000, timezone.utc) + timedelta(milliseconds=r["tz"])).strftime("%Y-%m-%d %H:%M")

    # Compute chronological gap_min across all items without changing any item's n
    prev = None
    for r in sorted(rows, key=lambda x: (x["ts"], x["n"])):
        r["gap_min"] = None if prev is None else round((r["ts"] - prev) / 60000)
        prev = r["ts"]

    rows.sort(key=lambda r: r["n"])
    json.dump(rows, open("items.json", "w"))

    if sync_mode:
        new_sheets = _build_sheets(new_rows, prefix="sheet_new_")
        if new_rows:
            print(
                f"Sync complete: {len(existing_rows)} existing preserved (numbers unchanged), "
                f"{len(new_rows)} new added (#{new_rows[0]['n']}–#{new_rows[-1]['n']}), "
                f"{len(new_sheets)} new contact sheet(s)"
                + (f", {removed_count} no longer in shared album" if removed_count else "")
            )
        else:
            print(
                f"Sync complete: 0 new items ({len(existing_rows)} existing preserved, URLs refreshed"
                + (f", {removed_count} no longer in shared album" if removed_count else "")
                + ")"
            )
    else:
        sheets = _build_sheets(rows, prefix="sheet_")
        days: dict[str, int] = {}
        for r in rows:
            days[r["local"][:10]] = days.get(r["local"][:10], 0) + 1
        print(f"{len(rows)} photos, {len(days)} days, {len(sheets)} contact sheets")


if __name__ == "__main__":
    main()
