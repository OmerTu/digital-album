"""Read the review marks the user made in the HTML plan, straight from Chrome's saved page data.

Usage:  python3 read_chrome_marks.py <STORE_KEY>        e.g. usa2021-album-marks-r2

The plan page saves marks in the browser (localStorage) under STORE_KEY. When the plan was opened
from disk in Chrome, that data sits in Chrome's profile folder. This script only looks for that one
key and prints the newest value as a ready-to-paste list plus Python for album_config.py.
Prefer asking for the "Copy my marks" text when it's easy — this is the fallback.
"""
import glob
import json
import os
import re
import sys


def main() -> None:
    """Print the newest saved marks for the key."""
    key = sys.argv[1].encode()
    base = os.path.expanduser("~/Library/Application Support/Google/Chrome")
    newest, when = None, 0.0
    # .ldb = older compacted data, .log = newest writes (appended in order), so read .ldb first and let .log win
    files = sorted(glob.glob(f"{base}/*/Local Storage/leveldb/*.ldb")) + sorted(glob.glob(f"{base}/*/Local Storage/leveldb/*.log"))
    for order, f in enumerate(files):
        b = open(f, "rb").read()
        for m in re.finditer(re.escape(key) + rb"(?![\w-])", b):  # exact key, not a longer key that starts the same
            seg = b[m.end():m.end() + 20000]
            i = seg.find(b"{")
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
        sys.exit("No marks found — ask for the 'Copy my marks' text instead.")
    rep = {int(n): int(m["with"]) for n, m in newest.items() if not m.get("is_qr") and m.get("kind") == "replace" and m.get("with")}
    burst_switches = {int(n): int(m["with"]) for n, m in newest.items() if not m.get("is_qr") and m.get("kind") == "replace" and m.get("with") and m.get("burst_id")}
    rem = [int(n) for n, m in newest.items() if not m.get("is_qr") and m.get("kind") == "replace" and not m.get("with")]
    swaps = [(int(n), int(m["with"])) for n, m in newest.items() if not m.get("is_qr") and m.get("kind") == "swap"]
    add = [int(n) for n, m in newest.items() if not m.get("is_qr") and m.get("kind") == "add"]
    starred = [int(n) for n, m in newest.items() if not m.get("is_qr") and m.get("kind") == "star"]
    questions = {int(n): m.get("note", "") for n, m in newest.items() if not m.get("is_qr") and m.get("kind") == "question"}
    notes = {int(n): m["note"] for n, m in newest.items() if not m.get("is_qr") and m.get("note")}
    video_titles = {int(n): m["qr_title"] for n, m in newest.items() if not m.get("is_qr") and "qr_title" in m}
    qr_titles = {n: {"page": m.get("qr_page"), "title": m["qr_title"]} for n, m in newest.items() if m.get("is_qr") and "qr_title" in m}
    crop_approved = [int(n) for n, m in newest.items() if not m.get("is_qr") and m.get("crop") == "approve"]
    crop_declined = [int(n) for n, m in newest.items() if not m.get("is_qr") and m.get("crop") == "decline"]
    crop_notes = {int(n): m["crop_note"] for n, m in newest.items() if not m.get("is_qr") and m.get("crop_note")}
    print(
        f"{len(newest)} marks\n"
        f"REPLACE = {rep}\n"
        + (f"BURST_SWITCHES (subset of REPLACE) = {burst_switches}\n" if burst_switches else "")
        + f"REMOVE (no replacement) = {rem}\n"
        f"SWAPS = {swaps}\n"
        f"ADD_BACK = {add}\n"
        f"STARRED = {starred}\n"
        f"QUESTIONS = {questions}\n"
        f"NOTES = {notes}\n"
        f"CROP_APPROVED = {crop_approved}\n"
        f"CROP_DECLINED = {crop_declined}\n"
        f"CROP_NOTES = {crop_notes}\n"
        f"VIDEO_TITLES = {video_titles}"
        + (f"\nQR_TITLES = {qr_titles}" if qr_titles else "")
    )


if __name__ == "__main__":
    main()
