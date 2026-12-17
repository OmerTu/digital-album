"""Read the review marks the user made in the HTML plan — from marks.json (serve_plan.py) or Chrome localStorage.

Usage:
  python3 read_chrome_marks.py                      # auto-reads ./marks.json (latest STORE_KEY)
  python3 read_chrome_marks.py --file marks.json    # read a specific marks.json file
  python3 read_chrome_marks.py <STORE_KEY>          # checks ./marks.json first, then Chrome LevelDB fallback
  python3 read_chrome_marks.py <STORE_KEY> --chrome # force reading Chrome's localStorage LevelDB

When album-plan.html is served via serve_plan.py, marks auto-save directly to marks.json on disk.
When opened directly over file://, marks live in Chrome's localStorage under STORE_KEY (or paste
"Copy my marks" in chat). Outputs ready-to-apply Python snippets for album_config.py covering all
Phase 1/2/3 marks (replacements, page moves, RTL positions, size/prominence, whole-page swaps,
custom/approved crop boxes, video/QR page assignments & titles, and Cover & Spine Studio edits).
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from typing import Any


def is_num_key(k: Any) -> bool:
    s = str(k).strip()
    return bool(s) and (s.isdigit() or (s.startswith("-") and s[1:].isdigit()))


def load_from_marks_json(path: str, store_key: str | None = None) -> tuple[dict[str, Any] | None, str]:
    if not os.path.exists(path):
        return None, ""
    try:
        doc = json.load(open(path, encoding="utf-8"))
    except Exception:
        return None, ""
    if not isinstance(doc, dict):
        return None, ""
    by_key = doc.get("by_key")
    if store_key and isinstance(by_key, dict) and store_key in by_key:
        entry = by_key[store_key] or {}
        if isinstance(entry.get("marks"), dict):
            return entry["marks"], f"{path} (key={store_key})"
    if store_key and doc.get("store_key") == store_key and isinstance(doc.get("marks"), dict):
        return doc["marks"], f"{path} (key={store_key})"
    if not store_key:
        if isinstance(doc.get("marks"), dict):
            sk = doc.get("store_key") or "latest"
            return doc["marks"], f"{path} (key={sk})"
        # Plain raw marks dict fallback
        if all(isinstance(v, dict) for v in doc.values()):
            return doc, path
    return None, ""


def load_from_chrome_leveldb(store_key: str) -> tuple[dict[str, Any] | None, str]:
    key = store_key.encode()
    bases = [
        os.path.expanduser("~/Library/Application Support/Google/Chrome"),
        os.path.expanduser("~/.config/google-chrome"),
        os.path.expanduser("~/.config/chromium"),
    ]
    files: list[str] = []
    for base in bases:
        if os.path.isdir(base):
            files += sorted(glob.glob(f"{base}/*/Local Storage/leveldb/*.ldb"))
            files += sorted(glob.glob(f"{base}/*/Local Storage/leveldb/*.log"))
    newest, when = None, 0.0
    # .ldb = older compacted data, .log = newest writes (appended in order), so read .ldb first and let .log win
    for order, f in enumerate(files):
        try:
            b = open(f, "rb").read()
        except OSError:
            continue
        for m in re.finditer(re.escape(key) + rb"(?![\w-])", b):  # exact key, not a longer key that starts the same
            seg = b[m.end():m.end() + 50000]
            i = seg.find(b"{")
            if i < 0:
                continue
            txt = seg[i:].decode("latin-1", "ignore")
            depth, end = 0, 0
            for k, ch in enumerate(txt):
                depth += ch == "{"
                depth -= ch == "}"
                if depth == 0 and ch == "}":
                    end = k + 1
                    break
            try:
                val = json.loads(txt[:end])
            except ValueError:
                continue  # compressed block in .ldb, skip
            t = order * 1e9 + m.start()  # later file, later position = newer
            if t >= when:
                newest, when = val, t
    if newest is None:
        return None, ""
    return newest, f"Chrome LevelDB (key={store_key})"


def extract_summary(newest: dict[str, Any]) -> dict[str, Any]:
    photo_items = [
        (int(n), m) for n, m in newest.items()
        if isinstance(m, dict)
        and is_num_key(n)
        and not m.get("is_qr")
        and not m.get("is_page_swap")
        and not m.get("is_cover")
    ]
    photo_items.sort(key=lambda x: x[0])

    rep = {n: int(m["with"]) for n, m in photo_items if m.get("kind") == "replace" and is_num_key(m.get("with", ""))}
    burst_switches = {
        n: int(m["with"]) for n, m in photo_items
        if m.get("kind") == "replace" and is_num_key(m.get("with", "")) and m.get("burst_id")
    }
    rem = [n for n, m in photo_items if m.get("kind") == "replace" and not m.get("with")]
    swaps = [(n, int(m["with"])) for n, m in photo_items if m.get("kind") == "swap" and is_num_key(m.get("with", ""))]
    add = [n for n, m in photo_items if m.get("kind") == "add"]
    starred = [n for n, m in photo_items if m.get("kind") == "star"]
    questions = {n: m.get("note", "") for n, m in photo_items if m.get("kind") == "question"}
    notes = {n: m["note"] for n, m in photo_items if m.get("note")}

    # Phase 3 visual editing fields
    page_moves = {n: int(m["move_page"]) for n, m in photo_items if m.get("move_page")}
    photo_positions = {n: str(m["pos"]) for n, m in photo_items if m.get("pos")}
    size_bigger = [n for n, m in photo_items if m.get("size") == "bigger"]
    size_smaller = [n for n, m in photo_items if m.get("size") == "smaller"]
    size_full = [n for n, m in photo_items if m.get("size") == "full"]
    size_no_hero = [n for n, m in photo_items if m.get("size") == "no_hero"]

    page_swaps: list[tuple[int, int]] = []
    seen_swaps: set[tuple[int, int]] = set()
    for m in newest.values():
        if isinstance(m, dict) and m.get("is_page_swap") and m.get("a") and m.get("b"):
            pair = (min(int(m["a"]), int(m["b"])), max(int(m["a"]), int(m["b"])))
            if pair not in seen_swaps:
                seen_swaps.add(pair)
                page_swaps.append(pair)
    page_swaps.sort()

    # Crops (including draggable custom crop boxes)
    crop_approved = [n for n, m in photo_items if m.get("crop") == "approve"]
    crop_boxes = {
        n: tuple(round(float(v), 4) for v in m["crop_box"])
        for n, m in photo_items
        if m.get("crop") == "approve" and isinstance(m.get("crop_box"), list) and len(m["crop_box"]) == 4
    }
    crop_declined = [n for n, m in photo_items if m.get("crop") == "decline"]
    crop_notes = {n: m["crop_note"] for n, m in photo_items if m.get("crop_note")}

    # Video & QR marks
    video_titles = {n: m["qr_title"] for n, m in photo_items if "qr_title" in m}
    video_qr_pages = {n: int(m["qr_page"]) for n, m in photo_items if m.get("qr_page") and not m.get("qr_remove")}
    video_qr_removals = [n for n, m in photo_items if m.get("qr_remove")]

    qr_titles = {
        k: {"page": m.get("qr_page"), "title": m["qr_title"]}
        for k, m in newest.items()
        if isinstance(m, dict) and m.get("is_qr") and "qr_title" in m
    }
    qr_moves = {
        k: {"from_page": m.get("qr_page"), "to_page": int(m["move_page"])}
        for k, m in newest.items()
        if isinstance(m, dict) and m.get("is_qr") and m.get("move_page") and not m.get("qr_remove")
    }
    qr_removals = [
        {"key": k, "page": m.get("qr_page"), "note": m.get("qr_note", "")}
        for k, m in newest.items()
        if isinstance(m, dict) and m.get("is_qr") and m.get("qr_remove")
    ]

    # Cover & Spine Studio edits
    cover_raw = newest.get("__cover") if isinstance(newest.get("__cover"), dict) else {}
    cover_map = {
        "cover_title_he": "COVER_TITLE_HE",
        "cover_sub_he": "COVER_SUB_HE",
        "spine_text_he": "SPINE_TEXT_HE",
        "spine_size_pt": "SPINE_SIZE_PT",
        "spine_color": "SPINE_COLOR",
        "cover_bg_color": "COVER_BG_COLOR",
    }
    cover_settings = {
        cfg_key: cover_raw[js_key]
        for js_key, cfg_key in cover_map.items()
        if js_key in cover_raw
    }

    return {
        "total_keys": len(newest),
        "REPLACE": rep,
        "BURST_SWITCHES": burst_switches,
        "REMOVE": rem,
        "SWAPS": swaps,
        "ADD_BACK": add,
        "STARRED": starred,
        "QUESTIONS": questions,
        "NOTES": notes,
        "PAGE_MOVES": page_moves,
        "PHOTO_POSITIONS": photo_positions,
        "SIZE_BIGGER": size_bigger,
        "SMALLER": size_smaller,
        "FORCE_HERO": size_full,
        "NO_HERO": size_no_hero,
        "PAGE_SWAPS": page_swaps,
        "CROP_APPROVED": crop_approved,
        "APPROVED_CROPS": crop_boxes,
        "CROP_DECLINED": crop_declined,
        "CROP_NOTES": crop_notes,
        "VIDEO_TITLES": video_titles,
        "VIDEO_QR_PAGES": video_qr_pages,
        "VIDEO_QR_REMOVALS": video_qr_removals,
        "QR_TITLES": qr_titles,
        "QR_MOVES": qr_moves,
        "QR_REMOVALS": qr_removals,
        "COVER_SETTINGS": cover_settings,
    }


def main() -> None:
    """Print the newest saved marks from marks.json or Chrome LevelDB."""
    parser = argparse.ArgumentParser(description="Read planner review marks from marks.json or Chrome localStorage.")
    parser.add_argument("target", nargs="?", default="", help="STORE_KEY or path to marks.json (optional if ./marks.json exists)")
    parser.add_argument("--file", default="", help="Explicit path to marks.json")
    parser.add_argument("--chrome", action="store_true", help="Force reading from Chrome LevelDB instead of marks.json")
    parser.add_argument("--json", action="store_true", help="Emit parsed summary as JSON")
    args = parser.parse_args()

    newest: dict[str, Any] | None = None
    source = ""
    store_key = ""
    json_path = args.file

    if not json_path and args.target and args.target.endswith(".json") and os.path.exists(args.target):
        json_path = args.target
    elif args.target:
        store_key = args.target

    if not args.chrome:
        candidate = json_path or "marks.json"
        if os.path.exists(candidate):
            newest, source = load_from_marks_json(candidate, store_key=store_key or None)

    if newest is None and store_key:
        newest, source = load_from_chrome_leveldb(store_key)

    if newest is None:
        sys.exit("No marks found in marks.json or Chrome localStorage — ask for the 'Copy my marks' text instead.")

    s = extract_summary(newest)
    if args.json:
        print(json.dumps({"source": source, **s}, ensure_ascii=False, indent=2))
        return

    lines = [
        f"{s['total_keys']} mark entries from {source}",
        f"REPLACE = {s['REPLACE']}",
    ]
    if s["BURST_SWITCHES"]:
        lines.append(f"BURST_SWITCHES (subset of REPLACE) = {s['BURST_SWITCHES']}")
    lines += [
        f"REMOVE (no replacement) = {s['REMOVE']}",
        f"SWAPS = {s['SWAPS']}",
        f"ADD_BACK = {s['ADD_BACK']}",
        f"STARRED = {s['STARRED']}",
        f"QUESTIONS = {s['QUESTIONS']}",
        f"NOTES = {s['NOTES']}",
    ]
    if s["PAGE_MOVES"]:
        lines.append(f"PAGE_MOVES = {s['PAGE_MOVES']}")
    if s["PHOTO_POSITIONS"]:
        lines.append(f"PHOTO_POSITIONS = {s['PHOTO_POSITIONS']}")
    if s["SIZE_BIGGER"]:
        lines.append(f"SIZE_BIGGER (add to BIGGER) = {s['SIZE_BIGGER']}")
    if s["SMALLER"]:
        lines.append(f"SMALLER = {set(s['SMALLER'])}")
    if s["FORCE_HERO"]:
        lines.append(f"FORCE_HERO_ADD = {set(s['FORCE_HERO'])}")
    if s["NO_HERO"]:
        lines.append(f"NO_HERO_ADD = {set(s['NO_HERO'])}")
    if s["PAGE_SWAPS"]:
        lines.append(f"PAGE_SWAPS = {s['PAGE_SWAPS']}")
    lines += [
        f"CROP_APPROVED = {s['CROP_APPROVED']}",
        f"APPROVED_CROPS (boxes) = {s['APPROVED_CROPS']}",
        f"CROP_DECLINED = {s['CROP_DECLINED']}",
        f"CROP_NOTES = {s['CROP_NOTES']}",
        f"VIDEO_TITLES = {s['VIDEO_TITLES']}",
    ]
    if s["VIDEO_QR_PAGES"]:
        lines.append(f"VIDEO_QR_PAGES = {s['VIDEO_QR_PAGES']}")
    if s["VIDEO_QR_REMOVALS"]:
        lines.append(f"VIDEO_QR_REMOVALS = {s['VIDEO_QR_REMOVALS']}")
    if s["QR_TITLES"]:
        lines.append(f"QR_TITLES = {s['QR_TITLES']}")
    if s["QR_MOVES"]:
        lines.append(f"QR_MOVES = {s['QR_MOVES']}")
    if s["QR_REMOVALS"]:
        lines.append(f"QR_REMOVALS = {s['QR_REMOVALS']}")
    if s["COVER_SETTINGS"]:
        lines.append("# Cover & Spine Studio edits:")
        for k, v in s["COVER_SETTINGS"].items():
            lines.append(f"{k} = {v!r}")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
