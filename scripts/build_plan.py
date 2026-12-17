"""Build the album plan (data + layout) for one trip album (Picabook, Lupa, or any maker).

Reads items.json (photo metadata) and notes/part*.json (per-photo review),
writes plan.json with sections, pages and per-photo decisions.
"""
import json
import math
from typing import Any

HOUR = 3600000
BOOK_MAX_PAGES = 100  # the product's page limit (Lupa Dutch book: 100)
BOOK_MIN_PAGES = 24  # the product's minimum
BOOK_PAGE_STEP = 4  # pages are added in steps of this (Lupa desktop software: 4)
BOOK_PAGES = None  # a fixed page count; None = the natural length, rounded up to the step

# ---- defaults; every album overrides these in album_config.py (run the scripts from the album folder) ----
ALBUM_PRESET: str | None = None  # "road_trip" | "resort" | "minimalist" (None = road_trip defaults)
TARGET_PAGES: int | None = None  # desired page count upfront (e.g. 48 or 52); build_plan curates to fit on Round 1
MAX_PHOTOS_PER_PAGE: int | None = None  # None = inherit from preset (5 for road_trip/resort, 2 for minimalist; max 5)
NO_MAP_PAGE: bool | None = None  # True = skip route map page (default True for resort/minimalist)
NO_OPENING_PAGE: bool | None = None  # True = skip opening text page (default True for resort/minimalist)
NO_CLOSING_PAGE: bool | None = None  # True = skip closing text page (default True for resort/minimalist)
NO_PAGE_TITLES: bool | None = None  # True = hide section page headers across the book
FIRST_PAGE_HERO: int | None = None  # optional photo # placed as a full-page hero on page 1 (when NO_OPENING_PAGE/NO_MAP_PAGE)
NO_AUTO_PROMOTE = False  # True = do not auto-promote extra hero pages beyond FORCE_HERO / SPREAD_FORCE
SECTIONS: list[tuple[str, str, str, list[str]]] = []  # (id, Hebrew title, English name, keywords in the review "place")
FORCE_SECTION: dict[int, str] = {}
INTRO_PHOTOS: list[int] = []
INTRO_BRING_BACK: dict[int, str] = {}
COVER: int | None = None
DEPARTURE: list[int] = []
REPLACE: dict[int, int] = {}
FORCE_OUT: dict[int, str] = {}
FORCE_KEEP: set[int] = set()
FORCE_HERO: set[int] = set()
NOTES: dict[int, str] = {}
SPREAD_FORCE: set[int] = set()
INTRO_AFTER = ""
CLOCK_FIXES: list[dict[str, float]] = []
COVER_ONLY = False  # True: the COVER photo is on the book cover only; page 1 = map, page 2 = opening words, page 3 = departure
NO_HERO: set[int] = set()
OPENING_AFTER_DEPARTURE = False
OPENING_PHOTO: int | None = None  # COVER_ONLY: page 2 = this photo, big, inside the theme margins (opening words sit facing page 1)  # never promote these to a full page
TEXT_HALF: dict[str, dict] = {}
SPREAD_EXTRA: dict[int, list[int]] = {}  # {spread photo: [extra photos]}: that double page shows these photos too  # {section: {"photos": [...], ...}}: that section's filler page gets these photos + a text half
PAGE_MAX: dict[str, int] = {}  # {section: n}: allow up to n photos on one page there (keeps the page count stable)
ORDER_BEFORE: dict[int, int] = {}
FILL_PICKS: list[int] = []
LOCK_FILE = ""  # e.g. "plan_locked.json": keep the reviewed photo set and full pages; only marks change them  # {a: b}: photo a goes right before photo b in the book (story order beats camera time)
SPREAD_ASPECT = 2.4  # wider than this -> double-page spread
SUGGESTED_CROPS: dict[int, Any] = {}  # optional per-photo crop proposals (never auto-applied; opt-in via planner chip)
APPROVED_CROPS: dict[int, Any] = {}  # crops explicitly approved by the user (applied to layout & print originals)
GP_STARRED: set[int] = set()  # optional manual additions to Google Photos Starred (★) photo numbers
PROTECT_GP_STARRED = True  # protect Google Photos Starred (★) items from automatic space cuts
PRIORITIZE_GP_STARRED: bool | None = None  # optional alias for PROTECT_GP_STARRED
VIDEO_ANALYSIS_FILE = "video_analysis/video_report.json"  # optional output of analyze_videos.py
ASPECT_AWARE_SPLIT = True  # optimize ±1 photo boundaries between adjacent pages using layout.py fill scores
NO_FACING_HEROES = True  # avoid two full-page heroes on facing pages of the same open spread unless both in FORCE_HERO
PAGE_SWAPS: list[tuple[int, int]] = []  # optional whole-page swaps [(p1, p2), ...] (plan page numbers)
SELECTION_FILE = ""  # optional path to shared selection.json for multi-format variants
EXPORT_SELECTION = False  # True = automatically export selection.json after building plan
PW: float | None = None
PH: float | None = None
COMPANY = "Picabook"


import os, sys  # noqa: E401
sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from album_config import *  # noqa: F401,F403
except ImportError:
    sys.exit("album_config.py not found — run from the album folder")
import variant_utils as VU  # noqa: E402
_V_ARGS = VU.parse_variant_args()
_V_PATHS = VU.apply_variant_to_namespace(globals(), _V_ARGS["variant"])
from album_presets import resolve_preset  # noqa: E402
_P = resolve_preset(globals())
EFF_NO_MAP = bool(_P["NO_MAP_PAGE"])
EFF_NO_OPENING = bool(_P["NO_OPENING_PAGE"])
EFF_NO_CLOSING = bool(_P["NO_CLOSING_PAGE"])
EFF_MAX_PER_PAGE = int(_P["MAX_PHOTOS_PER_PAGE"])
_PW_EFF = float(PW) if PW is not None else (29.0 if str(COMPANY).lower() == "picabook" else 30.0)
_PH_EFF = float(PH) if PH is not None else 22.0
SEC = {s[0]: {"id": s[0], "he": s[1], "en": s[2]} for s in SECTIONS}
FIRST_SEC, LAST_SEC = SECTIONS[0][0], SECTIONS[-1][0]



def target_pages(natural: int) -> int:
    """Book length: BOOK_PAGES/TARGET_PAGES if set, else the natural length rounded up to the page step, within min..max."""
    fixed = BOOK_PAGES or TARGET_PAGES
    if fixed:
        return min(BOOK_MAX_PAGES, max(BOOK_MIN_PAGES, math.ceil(int(fixed) / BOOK_PAGE_STEP) * BOOK_PAGE_STEP))
    return min(BOOK_MAX_PAGES, max(BOOK_MIN_PAGES, math.ceil(natural / BOOK_PAGE_STEP) * BOOK_PAGE_STEP))


def page_limit() -> int:
    """Upper page cap for automatic space-cutting (honors TARGET_PAGES / BOOK_PAGES upfront, never above BOOK_MAX_PAGES)."""
    fixed = BOOK_PAGES or TARGET_PAGES
    if fixed:
        return min(BOOK_MAX_PAGES, max(BOOK_MIN_PAGES, math.ceil(int(fixed) / BOOK_PAGE_STEP) * BOOK_PAGE_STEP))
    return BOOK_MAX_PAGES

def load() -> tuple[list[dict[str, Any]], dict[int, dict[str, Any]]]:
    """Load photo metadata and review notes."""
    rows = json.load(open("items.json"))
    notes: dict[int, dict[str, Any]] = {}
    import glob
    for f in sorted(glob.glob("notes/part*.json")):
        for x in json.load(open(f)):
            notes[x["n"]] = x
    return rows, notes


def corrected_ts(r: dict[str, Any]) -> int:
    """Camera time, with known wrong camera clocks fixed (CLOCK_FIXES in album_config.py)."""
    for fx in CLOCK_FIXES:
        if r["mp"] == fx["mp"] and ("tz_hours" not in fx or (r["tz"] or 0) == fx["tz_hours"] * HOUR):
            return r["ts"] + int(fx["shift_hours"] * HOUR)
    return r["ts"]


def section_of(place: str) -> str | None:
    """Map a review place name to a trip section by keywords."""
    p = place.lower()
    hits = [(len(k), sid) for sid, _, _, kws in SECTIONS for k in kws if k in p]
    return max(hits)[1] if hits else None


def assign_sections(rows: list[dict[str, Any]], notes: dict[int, dict[str, Any]]) -> None:
    """Assign every photo to a section; photos with a generic place go to the nearest-in-time labeled neighbour."""
    for r in rows:
        r["sec"] = FORCE_SECTION.get(r["n"]) or section_of(notes[r["n"]]["place"])
    for i, r in enumerate(rows):
        if r["sec"]:
            continue
        best, gap = None, None
        for j in range(len(rows)):
            if rows[j]["sec"] and rows[j]["n"] not in FORCE_SECTION and section_of(notes[rows[j]["n"]]["place"]):
                g = abs(rows[j]["cts"] - r["cts"])
                if gap is None or g < gap:
                    best, gap = rows[j]["sec"], g
        r["sec"] = best


def order_by_scenery(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group photos by trip section in SECTIONS order, preserving camera-time order within each section."""
    sec_rank = {s[0]: i for i, s in enumerate(SECTIONS)}
    return sorted(rows, key=lambda r: (sec_rank.get(r["sec"], 999), r["cts"], r["n"]))


def tuning(r: dict[str, Any], fix: str) -> dict[str, int]:
    """Suggested print tuning in percent: brightness, contrast, saturation (prints look flatter than screens)."""
    b = (122 - r["bright"]) / 255 * 90
    c = (58 - r["contrast"]) * 0.6 + 5
    s = (100 - r["sat"]) * 0.25 + 8
    f = fix.lower()
    if "brighten" in f or "lift shadows" in f:
        b += 8
    if "darken" in f or "recover" in f:
        b -= 8
    if "more contrast" in f:
        c += 8
    if "more saturation" in f:
        s += 8
    if "less saturation" in f:
        s -= 12
    clamp = lambda v, lo, hi: int(round(max(lo, min(hi, v))))
    return {"bright": clamp(b, -20, 30), "contrast": clamp(c, 0, 25), "sat": clamp(s, -10, 30)}


_SPLIT_SCORE_CACHE: dict[tuple, float] = {}


def _chunk_layout_score(chunk: list[dict[str, Any]], box_w: float, box_h: float) -> float:
    """Estimate how well a page chunk fills the page box using layout.best_layout (cached by rounded aspects)."""
    if not chunk:
        return 0.0
    if len(chunk) == 1:
        a = chunk[0]["w"] / max(1, chunk[0]["h"])
        w, h = (box_w, box_w / a) if box_w / box_h < a else (box_h * a, box_h)
        fill = (w * h) / max(1.0, box_w * box_h)
        return fill * 0.85
    aspects = tuple(round(p["w"] / max(1, p["h"]), 2) for p in chunk)
    key = (aspects, round(box_w, 1), round(box_h, 1))
    cached = _SPLIT_SCORE_CACHE.get(key)
    if cached is not None:
        return cached
    try:
        import layout as _L
        res = _L.best_layout([(i, a) for i, a in enumerate(aspects)], box_w, box_h, keep_order_bonus=0.01)
        fill = float(res.get("fill", 0.0))
        bal = float(res.get("balance", 0.5))
        # Penalize awkward low-fill pages (e.g. clumped portraits on a landscape page) harder
        sc = fill * (0.65 + 0.35 * (bal ** 0.5)) - (0.20 * max(0.0, 0.80 - fill))
    except Exception:
        sc = 0.8
    _SPLIT_SCORE_CACHE[key] = sc
    return sc


def page_split(items: list[dict[str, Any]], per_max: int | None = None) -> list[list[dict[str, Any]]]:
    """Split a section's regular photos into pages of up to EFF_MAX_PER_PAGE (never more than 5 per page).

    Starts with even counts and optimizes ±1 photo boundaries between adjacent pages
    using layout.py fill scores so clumped portraits/landscapes don't leave awkward margins.
    """
    n = len(items)
    if n == 0:
        return []
    per = min(5, per_max or EFF_MAX_PER_PAGE)
    pages = max(1, math.ceil(n / per))
    size = [n // pages + (1 if k < n % pages else 0) for k in range(pages)]

    if pages >= 2 and bool(globals().get("ASPECT_AWARE_SPLIT", True)):
        box_w = max(8.0, _PW_EFF - 2.0)
        box_h = max(8.0, _PH_EFF - 3.4)
        min_per = 2 if n >= 2 * pages else 1
        # Two greedy sweeps over adjacent page boundaries trying delta in (-1, 0, +1)
        for _ in range(2):
            changed = False
            pos = 0
            for k in range(pages - 1):
                sa, sb = size[k], size[k + 1]
                pair_items = items[pos:pos + sa + sb]
                best_delta = 0
                base_sc = (
                    _chunk_layout_score(pair_items[:sa], box_w, box_h)
                    + _chunk_layout_score(pair_items[sa:], box_w, box_h)
                    - 0.012 * abs(sa - sb)
                )
                best_sc = base_sc
                for delta in (-1, 1):
                    na, nb = sa + delta, sb - delta
                    if not (min_per <= na <= per and min_per <= nb <= per):
                        continue
                    sc = (
                        _chunk_layout_score(pair_items[:na], box_w, box_h)
                        + _chunk_layout_score(pair_items[na:], box_w, box_h)
                        - 0.012 * abs(na - nb)
                    )
                    if sc > best_sc + 0.015:
                        best_sc = sc
                        best_delta = delta
                if best_delta != 0:
                    size[k] += best_delta
                    size[k + 1] -= best_delta
                    changed = True
                pos += size[k]
            if not changed:
                break

    out, i = [], 0
    for s in size:
        out.append(items[i:i + s])
        i += s
    return out


def norm_crop(val: Any) -> dict[str, Any] | None:
    """Validate normalized crop box (x0, y0, x1, y1) in 0..1; accepts tuple/list or {'box': ..., 'reason': ...}."""
    if not val:
        return None
    if isinstance(val, dict):
        box = val.get("box")
        reason = str(val.get("reason") or "").strip()
    elif isinstance(val, (list, tuple)) and len(val) == 4:
        box, reason = val, ""
    else:
        return None
    if not isinstance(box, (list, tuple)) or len(box) != 4:
        return None
    x0, y0, x1, y1 = (round(float(v), 4) for v in box)
    if not (0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0):
        return None
    if (x1 - x0) < 0.05 or (y1 - y0) < 0.05:
        return None
    return {"box": [x0, y0, x1, y1], "reason": reason}


def _expand_missing_notes(rows: list[dict[str, Any]], notes: dict[int, dict[str, Any]]) -> None:
    """Fill notes for pre-review burst alternatives (skipped from review sheets) and any unreviewed items."""
    for r in rows:
        n = r["n"]
        if n in notes:
            continue
        rep_n = r.get("burst_best")
        rep_nt = notes.get(rep_n) if rep_n is not None else None
        if rep_nt is None and r.get("burst_members"):
            for m_n in r["burst_members"]:
                if m_n in notes:
                    rep_n, rep_nt = m_n, notes[m_n]
                    break
        if rep_nt is not None:
            size = int(r.get("burst_size") or len(r.get("burst_members") or [n]))
            notes[n] = {
                "n": n,
                "place": rep_nt.get("place", "?"),
                "scene": rep_nt.get("scene", ""),
                "people": rep_nt.get("people", "none"),
                "quality": max(1, min(5, int(rep_nt.get("quality", 3)))),
                "verdict": "out",
                "reason": f"Burst alternative of #{rep_n} ({size} similar shots — 1-click switch in planner)",
                "hero": False,
                "fix": rep_nt.get("fix", "none"),
            }
        else:
            geo_name = (r.get("geo") or {}).get("name", "") if isinstance(r.get("geo"), dict) else ""
            is_vid = bool(r.get("is_video") or (r.get("video_dur_s") or 0) > 0)
            notes[n] = {
                "n": n,
                "place": geo_name or "?",
                "scene": r.get("description") or ("Video clip" if is_vid else ""),
                "people": "none",
                "quality": 3,
                "verdict": "out",
                "reason": "Video clip (QR candidate)" if is_vid else "Not reviewed",
                "hero": False,
                "fix": "none",
            }


def _load_video_analysis() -> dict[int, dict[str, Any]]:
    """Load optional video_analysis/video_report.json keyed by video #."""
    path = globals().get("VIDEO_ANALYSIS_FILE") or "video_analysis/video_report.json"
    if not path or not os.path.exists(path):
        return {}
    try:
        doc = json.load(open(path, encoding="utf-8"))
        return {int(v["n"]): v for v in doc.get("videos", []) if "n" in v}
    except Exception:
        return {}


def build() -> dict[str, Any]:
    """Build the whole plan."""
    rows, notes = load()
    _expand_missing_notes(rows, notes)
    vid_analysis = _load_video_analysis()
    sel_path = _V_ARGS["selection_in"] or globals().get("SELECTION_FILE") or ""
    shared_sel = VU.load_selection(sel_path) if sel_path else None
    sel_kept = {int(x) for x in (shared_sel or {}).get("kept", []) if str(x).lstrip("-").isdigit()}
    sel_heroes = {int(x) for x in (shared_sel or {}).get("heroes", []) if str(x).lstrip("-").isdigit()}
    sel_starred = {int(x) for x in (shared_sel or {}).get("gp_starred", []) if str(x).lstrip("-").isdigit()}
    sel_crops = {
        int(k): v
        for k, v in ((shared_sel or {}).get("approved_crops") or {}).items()
        if str(k).lstrip("-").isdigit()
    }
    if shared_sel:
        print(f"Loaded shared selection from {sel_path}: {len(sel_kept)} kept, {len(sel_heroes)} heroes")

    sug_crops = {int(k): v for k, v in (globals().get("SUGGESTED_CROPS") or {}).items() if str(k).lstrip("-").isdigit()}
    app_crops = {**sel_crops, **{int(k): v for k, v in (globals().get("APPROVED_CROPS") or {}).items() if str(k).lstrip("-").isdigit()}}
    cfg_starred = {int(x) for x in (globals().get("GP_STARRED") or set()) if str(x).lstrip("-").isdigit()} | sel_starred

    for r in rows:
        r["cts"] = corrected_ts(r)
        nt = notes[r["n"]]
        r.update({k: nt[k] for k in ["place", "scene", "people", "quality", "reason", "fix"]})
        r["gp_starred"] = bool(r.get("gp_starred") or (r["n"] in cfg_starred))
        if r["n"] in cfg_starred:
            by = list(r.get("gp_starred_by") or [])
            if "config" not in by:
                by.append("config")
            r["gp_starred_by"] = by
        if shared_sel:
            r["keep"] = r["n"] in sel_kept
            r["hero"] = (r["n"] in sel_heroes) and r["keep"]
        else:
            r["keep"] = nt["verdict"] == "keep"
            r["hero"] = bool(nt["hero"]) and r["keep"]
        r["orig_w"], r["orig_h"] = r["w"], r["h"]
        ac = norm_crop(app_crops.get(r["n"]))
        if ac:
            x0, y0, x1, y1 = ac["box"]
            r["approved_crop"] = ac
            r["w"] = max(1, round(r["orig_w"] * (x1 - x0)))
            r["h"] = max(1, round(r["orig_h"] * (y1 - y0)))
            r["orient"] = "L" if r["w"] >= r["h"] else "P"
        sc = norm_crop(sug_crops.get(r["n"]) or nt.get("suggested_crop"))
        if sc and (not ac or sc["box"] != ac["box"]):
            # Strictly optional proposal — never changes w/h/aspect/orient until user approves it
            r["suggested_crop"] = sc
        r["aspect"] = max(r["w"], r["h"]) / min(r["w"], r["h"])
        r["tune"] = tuning(r, nt["fix"])
        r["out_reason"] = "" if r["keep"] else (
            (shared_sel.get("out_reasons") or {}).get(str(r["n"])) if shared_sel else ""
        ) or nt["reason"]
        if r["n"] in vid_analysis:
            r["video_analysis"] = vid_analysis[r["n"]]
    for n, why in INTRO_BRING_BACK.items():
        r = next(x for x in rows if x["n"] == n)
        r["keep"], r["out_reason"], r["note"] = True, "", why
    by_n0 = {x["n"]: x for x in rows}
    for a, b in REPLACE.items():
        by_n0[a]["keep"], by_n0[a]["out_reason"] = False, f"Replaced by #{b} (your choice)"
        by_n0[b]["keep"], by_n0[b]["out_reason"], by_n0[b]["note"] = True, "", f"Replaces #{a} (your choice)"
    for n, why in FORCE_OUT.items():
        by_n0[n]["keep"], by_n0[n]["out_reason"] = False, why
    for n in FORCE_KEEP:
        by_n0[n]["keep"], by_n0[n]["out_reason"] = True, ""

    # Cross-camera & cross-chunk burst exclusivity: if two review chunks both marked shots from the same burst
    # as "keep", keep the strongest single shot (unless explicitly forced via FORCE_KEEP / REPLACE / INTRO / etc.)
    explicit_keep = set(FORCE_KEEP) | set(REPLACE.values()) | set(INTRO_PHOTOS) | set(DEPARTURE) | set(INTRO_BRING_BACK)
    if COVER:
        explicit_keep.add(COVER)
    if OPENING_PHOTO:
        explicit_keep.add(OPENING_PHOTO)
    burst_groups: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        if r.get("burst_id"):
            burst_groups.setdefault(str(r["burst_id"]), []).append(r)
    for bid, members in burst_groups.items():
        kept_m = [m for m in members if m["keep"]]
        if len(kept_m) > 1:
            ranked_m = sorted(
                kept_m,
                key=lambda m: (
                    m["n"] in explicit_keep,
                    bool(m.get("gp_starred")),
                    len(m.get("gp_starred_by") or []),
                    bool(m.get("hero")),
                    int(m.get("quality") or 0),
                    float(m.get("burst_score") or 0.0),
                ),
                reverse=True,
            )
            winner = ranked_m[0]
            for extra in ranked_m[1:]:
                if extra["n"] in explicit_keep:
                    continue
                extra["keep"] = False
                extra["hero"] = False
                extra["out_reason"] = (
                    f"Burst alternative of #{winner['n']} ({len(members)} similar shots — 1-click switch in planner)"
                )

    for n, why in NOTES.items():
        by_n0[n]["note"] = why
    for r in rows:
        r["real_cts"] = r["cts"]  # real clock-corrected camera time (never altered by ORDER_BEFORE)
    for a, b in ORDER_BEFORE.items():
        by_n0[a]["cts"] = by_n0[b]["cts"] - 1000
    rows.sort(key=lambda r: r["cts"])
    assign_sections(rows, notes)
    rows = order_by_scenery(rows)
    for i, r in enumerate(rows):
        r["album_order"] = i + 1


    def npages(pages: list[dict[str, Any]]) -> int:
        """Pages used so far (a spread photo takes 2)."""
        return sum(2 if p["kind"] == "spread" else 1 for p in pages)

    def by_keep(n: int) -> bool:
        return any(r["n"] == n and r["keep"] for r in rows)

    def layout(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        pages: list[dict[str, Any]] = []
        if FIRST_PAGE_HERO and by_keep(FIRST_PAGE_HERO):
            fp_sec = next((r["sec"] for r in rows if r["n"] == FIRST_PAGE_HERO), FIRST_SEC)
            pages.append({"kind": "hero", "photos": [FIRST_PAGE_HERO], "sec": fp_sec, "note": "Opening full-page hero"})
        if COVER_ONLY:
            if not EFF_NO_MAP:
                pages.append({"kind": "map", "photos": [], "sec": FIRST_SEC, "note": "Route map (map/route_map.png)"})
            front_extra: list[dict[str, Any]] = []
            if not EFF_NO_OPENING:
                front_extra.append(
                    {"kind": "feature", "photos": [OPENING_PHOTO], "sec": FIRST_SEC, "note": "One big photo, room for text around it"}
                    if OPENING_PHOTO else {"kind": "opening", "photos": [], "sec": FIRST_SEC, "note": "Opening words (editable text page)"}
                )
            if DEPARTURE:
                front_extra.append({"kind": "photos", "photos": DEPARTURE, "sec": FIRST_SEC, "note": "Departure photos"})
            if OPENING_AFTER_DEPARTURE and len(front_extra) == 2:
                front_extra[0], front_extra[1] = front_extra[1], front_extra[0]
            pages.extend(front_extra)
        else:
            if COVER:
                pages.append({"kind": "title", "photos": [COVER], "sec": FIRST_SEC, "note": "Opening page – one family photo in big scenery"})
            if DEPARTURE:
                pages.append({"kind": "photos", "photos": DEPARTURE, "sec": FIRST_SEC, "note": "Departure photos"})
            if not EFF_NO_MAP:
                pages.append({"kind": "map", "photos": [], "sec": FIRST_SEC, "note": "Route map (map/route_map.png)"})
        seq: list[list[dict[str, Any]]] = []
        for r in rows:
            if r["n"] in INTRO_PHOTOS or not r["keep"] or r["n"] in DEPARTURE or r["n"] == COVER or r["n"] == OPENING_PHOTO or r["n"] == FIRST_PAGE_HERO \
                    or any(r["n"] in t["photos"] for t in TEXT_HALF.values()) \
                    or any(r["n"] in v for v in SPREAD_EXTRA.values()):
                continue
            if seq and seq[-1][0]["sec"] == r["sec"]:
                seq[-1].append(r)
            else:
                seq.append([r])
        intro_done = False
        pending_small: list[dict[str, Any]] = []
        for grp in seq:
            sid = grp[0]["sec"]
            if INTRO_PHOTOS and not intro_done and sid > INTRO_AFTER:
                pages.append({"kind": "intro", "photos": INTRO_PHOTOS[:4], "sec": INTRO_AFTER, "half": "right"})
                pages.append({"kind": "intro", "photos": INTRO_PHOTOS[4:], "sec": INTRO_AFTER, "half": "left"})
                intro_done = True
            heroes = [x for x in grp if x["hero"]]
            regular = [x for x in grp if not x["hero"]]
            if sid in globals().get("PAGE_CHUNKS", {}):
                grp_by_n = {x["n"]: x for x in grp}
                chunks = [[grp_by_n[n] for n in ch if n in grp_by_n] for ch in globals()["PAGE_CHUNKS"][sid]]
                chunks = [c for c in chunks if c]
            else:
                chunks = page_split(regular, PAGE_MAX.get(sid))
            # tiny sections (1–2 photos, no hero) share a page with the next tiny section (unless minimalist <=2/page)
            if EFF_MAX_PER_PAGE >= 3 and not heroes and len(regular) <= 2 and sid not in globals().get("PAGE_CHUNKS", {}):
                pending_small.extend(regular)
                if len(pending_small) >= 3:
                    pages.append({"kind": "photos", "photos": [x["n"] for x in pending_small],
                                  "sec": pending_small[0]["sec"], "secs": sorted({x["sec"] for x in pending_small})})
                    pending_small = []
                continue
            if pending_small:
                if chunks and len(chunks[0]) + len(pending_small) <= min(5, EFF_MAX_PER_PAGE):
                    chunks[0] = pending_small + chunks[0]
                else:
                    pages.append({"kind": "photos", "photos": [x["n"] for x in pending_small], "sec": pending_small[0]["sec"]})
                pending_small = []
            # place heroes in time order between the regular pages
            if not heroes and sid in globals().get("PAGE_CHUNKS", {}):
                items: list[tuple[int, Any]] = [(idx, ("reg", c)) for idx, c in enumerate(chunks)]
            else:
                items: list[tuple[int, Any]] = [(c[0]["cts"], ("reg", c)) for c in chunks]
            items += [(h["cts"], ("hero", h)) for h in heroes]
            for _, (kind, obj) in sorted(items, key=lambda t: t[0]):
                if kind == "reg":
                    pages.append({"kind": "photos", "photos": [x["n"] for x in obj], "sec": sid})
                elif obj["aspect"] >= SPREAD_ASPECT or obj["n"] in SPREAD_FORCE:
                    pages.append({"kind": "spread", "photos": [obj["n"]] + [n for n in SPREAD_EXTRA.get(obj["n"], []) if by_keep(n)], "sec": sid})
                else:
                    pages.append({"kind": "hero", "photos": [obj["n"]], "sec": sid})
            if INTRO_PHOTOS and sid == INTRO_AFTER and not intro_done:
                pages.append({"kind": "intro", "photos": INTRO_PHOTOS[:4], "sec": INTRO_AFTER, "half": "right"})
                pages.append({"kind": "intro", "photos": INTRO_PHOTOS[4:], "sec": INTRO_AFTER, "half": "left"})
                intro_done = True
        if pending_small:
            pages.append({"kind": "photos", "photos": [x["n"] for x in pending_small], "sec": pending_small[0]["sec"]})
        # expand spreads to 2 pages, and make sure every spread / intro starts on a right-hand page (even number)
        out: list[dict[str, Any]] = []
        for pg in pages:
            if pg["kind"] in ("spread", "intro") and not (pg["kind"] == "intro" and pg.get("half") == "left"):
                if (len(out) + 1) % 2 == 1:  # next page would be a left page -> swap in the previous regular page
                    prev = out[-1] if out and out[-1]["kind"] == "photos" else None
                    if prev and len(prev["photos"]) >= 4:
                        half = len(prev["photos"]) // 2
                        out[-1] = dict(prev, photos=prev["photos"][:half])
                        out.append(dict(prev, photos=prev["photos"][half:]))
                    elif out and out[-1]["sec"] in TEXT_HALF:  # filler page -> a few photos of the place + a text half
                        out.append({"kind": "photos", "photos": list(TEXT_HALF[out[-1]["sec"]]["photos"]), "sec": out[-1]["sec"],
                                    "textbox": True, "note": "Photos + a text half (your request)"})
                    else:
                        out.append({"kind": "text", "photos": [], "sec": pg["sec"], "note": "Map / text page"})
            if pg["kind"] == "spread":
                out.append(dict(pg, half="right"))
                out.append(dict(pg, half="left"))
            else:
                out.append(pg)
        if not EFF_NO_CLOSING:
            out.append({"kind": "closing", "photos": [], "sec": LAST_SEC, "note": "Closing page – text & QR to trip videos"})
        if len(out) % 2:
            if not EFF_NO_CLOSING:
                out.insert(-1, {"kind": "text", "photos": [], "sec": LAST_SEC, "note": "Short text page"})
            else:
                out.append({"kind": "text", "photos": [], "sec": LAST_SEC, "note": "Short text page"})
        # Prevent two full-page heroes from landing on facing pages (2k-1, 2k) of the same open spread
        # unless both were explicitly forced via FORCE_HERO.
        if bool(globals().get("NO_FACING_HEROES", True)):
            for k in range(1, len(out) // 2):
                r_idx, l_idx = 2 * k - 1, 2 * k
                if out[r_idx]["kind"] == "hero" and out[l_idx]["kind"] == "hero":
                    na, nb = out[r_idx]["photos"][0], out[l_idx]["photos"][0]
                    if na in FORCE_HERO and nb in FORCE_HERO:
                        continue
                    # Prefer shifting the left-page hero one page forward into the next spread (same section)
                    if (
                        l_idx + 1 < len(out) - 1
                        and out[l_idx + 1]["kind"] == "photos"
                        and out[l_idx + 1]["sec"] == out[l_idx]["sec"]
                        and not (l_idx + 2 < len(out) and out[l_idx + 2]["kind"] == "hero")
                    ):
                        out[l_idx], out[l_idx + 1] = out[l_idx + 1], out[l_idx]
                    elif (
                        r_idx - 1 >= 1
                        and out[r_idx - 1]["kind"] == "photos"
                        and out[r_idx - 1]["sec"] == out[r_idx]["sec"]
                        and not (r_idx - 2 >= 1 and out[r_idx - 2]["kind"] == "hero")
                    ):
                        out[r_idx - 1], out[r_idx] = out[r_idx], out[r_idx - 1]
        return out

    # Heroes: start from the drone/panorama "must" spreads, then add one only where 6 pages pass without one.
    by_n = {r["n"]: r for r in rows}
    agent_hero = {r["n"] for r in rows if r["hero"] and r["n"] not in NO_HERO}
    for r in rows:
        r["hero"] = (r["n"] in SPREAD_FORCE or r["n"] in FORCE_HERO) and r["keep"]

    def score(r: dict[str, Any]) -> tuple:
        star_w = 2 if len(r.get("gp_starred_by") or []) >= 2 else (1 if r.get("gp_starred") else 0)
        starred_strong = bool(r.get("gp_starred") and r["quality"] >= 4)
        return (
            (r["n"] in agent_hero) and bool(r.get("gp_starred")),
            (r["n"] in agent_hero) or starred_strong,
            star_w,
            r["quality"],
            r["people"] == "family group",
            r["orient"] == ("P" if _PH_EFF > _PW_EFF else "L"),
            r["mp"],
        )

    def _has_unforced_facing_heroes(pgs: list[dict[str, Any]]) -> bool:
        for k in range(1, len(pgs) // 2):
            a, b = pgs[2 * k - 1], pgs[2 * k]
            if a["kind"] == "hero" and b["kind"] == "hero":
                na, nb = a["photos"][0], b["photos"][0]
                if not (na in FORCE_HERO and nb in FORCE_HERO):
                    return True
        return False

    def pick_heroes() -> list[dict[str, Any]]:
        if NO_AUTO_PROMOTE or EFF_MAX_PER_PAGE <= 2:
            return layout(rows)
        avoid_facing = bool(globals().get("NO_FACING_HEROES", True))
        prefer_orient = "P" if _PH_EFF > _PW_EFF else "L"
        for _ in range(60):
            pages = layout(rows)
            last, need = 0, None
            for i, pg in enumerate(pages):
                if pg["kind"] in ("hero", "spread", "intro", "title", "map", "opening"):
                    last = i
                elif i - last >= 7:
                    need = (last, i)
                    break
            if not need:
                return pages
            lo, hi = need
            win = [n for pg in pages[lo + 1:hi + 1] if pg["kind"] == "photos" for n in pg["photos"]]
            late = [n for pg in pages[lo + 4:hi + 1] if pg["kind"] == "photos" for n in pg["photos"]]
            win = [n for n in win if n not in NO_HERO] or win
            late = [n for n in late if n not in NO_HERO]
            pool = [by_n[n] for n in (late or win) if by_n[n]["orient"] == prefer_orient and by_n[n]["quality"] >= 4]
            # Include strong Google Photos Starred candidates across the full window so they aren't missed
            for n in win:
                cand = by_n[n]
                if cand.get("gp_starred") and cand["orient"] == prefer_orient and cand["quality"] >= 4 and cand not in pool:
                    pool.append(cand)
            pool = pool or [by_n[n] for n in win if by_n[n]["orient"] == prefer_orient] or [by_n[n] for n in win]
            if not pool:
                return pages
            ranked = sorted(pool, key=score, reverse=True)
            best = None
            if avoid_facing:
                for cand in ranked:
                    cand["hero"] = True
                    trial = layout(rows)
                    cand["hero"] = False
                    if not _has_unforced_facing_heroes(trial):
                        best = cand
                        break
            if best is None:
                best = ranked[0]
            best["hero"] = True
            best["promoted"] = best["n"] not in agent_hero
        return layout(rows)

    cap_pages = page_limit()
    lock = json.load(open(LOCK_FILE)) if LOCK_FILE and os.path.exists(LOCK_FILE) else None
    if lock:  # the reviewed book is frozen: only the user's marks change which photos are in and which are full pages
        lk = {q["n"]: q for q in lock["photos"]}
        marked = set(REPLACE) | set(REPLACE.values()) | set(FORCE_KEEP) | set(FORCE_OUT) | set(FORCE_HERO) | set(NO_HERO)
        for r in rows:
            q = lk.get(r["n"])
            if q is None or r["n"] in marked:
                continue
            r["keep"], r["space_cut"] = q["keep"], q.get("space_cut", False)
            r["out_reason"] = "" if q["keep"] else (q.get("out_reason") or r["out_reason"])
            if r["n"] in FILL_PICKS:  # added later by layout_pages' fill-up; let it place them again the same way
                r["keep"], r["space_cut"] = False, True
        for r in rows:
            was = bool(lk.get(r["n"], {}).get("hero"))
            r["hero"] = r["keep"] and ((was and r["n"] not in NO_HERO) or r["n"] in FORCE_HERO or r["n"] in SPREAD_FORCE)
        pages = layout(rows)
        removed = restored = 0
        if len(pages) > cap_pages:
            print(f"WARNING: locked book has {len(pages)} pages (> {cap_pages}) – raise PAGE_MAX for the section that grew")
        while len(pages) < target_pages(len(pages)):
            pos = -1 if not EFF_NO_CLOSING else len(pages)
            pages.insert(pos, {"kind": "text", "photos": [], "sec": LAST_SEC, "note": "Short text page"})
        print("locked to", LOCK_FILE)
    else:
        removed = 0
        warned_star_cut = False
        _prio = globals().get("PRIORITIZE_GP_STARRED")
        protect_stars = bool(_prio) if _prio is not None else bool(globals().get("PROTECT_GP_STARRED", True))
        pages = pick_heroes()
        protected = set(INTRO_PHOTOS) | set(DEPARTURE) | set(FORCE_KEEP) | {x for x in (COVER, FIRST_PAGE_HERO, OPENING_PHOTO) if x}
        while len(pages) > cap_pages:
            counts: dict[str, int] = {}
            for r in rows:
                if r["keep"]:
                    counts[r["sec"]] = counts.get(r["sec"], 0) + 1
            base_pool = [r for r in rows if r["keep"] and not r["hero"] and r["n"] not in protected and counts[r["sec"]] > 3]
            if not base_pool:
                base_pool = [r for r in rows if r["keep"] and not r["hero"] and r["n"] not in protected and counts[r["sec"]] > 1]
            if not base_pool:
                break
            non_star = [r for r in base_pool if not r.get("gp_starred")] if protect_stars else base_pool
            pool = non_star if non_star else base_pool
            if protect_stars and not non_star and not warned_star_cut:
                print(f"WARNING: non-starred cut pool exhausted — cutting lowest-ranked ★ GP Starred photos to meet cap ({cap_pages} pages)")
                warned_star_cut = True
            for _ in range(min(3, len(pool))):
                victim = min(
                    pool,
                    key=lambda r: (
                        int(bool(r.get("gp_starred"))),
                        len(r.get("gp_starred_by") or []),
                        r["quality"],
                        r["people"] != "none",
                        -counts[r["sec"]],
                        r["sharp"],
                    ),
                )
                victim["keep"] = False
                victim["space_cut"] = True
                victim["out_reason"] = "Cut to fit the page limit – weaker than similar photos of this place (easy to add back)"
                pool.remove(victim)
                counts[victim["sec"]] -= 1
                removed += 1
            for r in rows:
                r["hero"] = (r["n"] in SPREAD_FORCE or r["n"] in FORCE_HERO) and r["keep"]
                r.pop("promoted", None)
            pages = pick_heroes()

        # Book pages are added in steps of BOOK_PAGE_STEP (4): fill up to target_pages bringing back ★ GP Starred first
        restored = 0
        for r in sorted(
            [r for r in rows if r.get("space_cut")],
            key=lambda r: (not bool(r.get("gp_starred")), -len(r.get("gp_starred_by") or []), -r["quality"], r["people"] == "none"),
        ):
            if len(pages) >= target_pages(len(pages)):
                break
            r["keep"], r["space_cut"], r["out_reason"] = True, False, ""
            trial = layout(rows)
            if len(trial) > target_pages(len(pages)):
                r["keep"], r["space_cut"] = False, True
                r["out_reason"] = "Cut to fit the page limit – weaker than similar photos of this place (easy to add back)"
            else:
                pages = trial
                removed -= 1
                restored += 1
        pages2 = pick_heroes()
        while len(pages2) > cap_pages:  # new hero pages pushed us over: drop the weakest non-starred kept photo first
            base_pool = [r for r in rows if r["keep"] and not r["hero"] and r["n"] not in protected]
            if not base_pool:
                break
            non_star = [r for r in base_pool if not r.get("gp_starred")] if protect_stars else base_pool
            pool = non_star if non_star else base_pool
            v = min(
                pool,
                key=lambda r: (
                    int(bool(r.get("gp_starred"))),
                    len(r.get("gp_starred_by") or []),
                    r["quality"],
                    r["people"] != "none",
                    r["sharp"],
                ),
            )
            v["keep"], v["space_cut"] = False, True
            v["out_reason"] = "Cut to fit the page limit – weaker than similar photos of this place (easy to add back)"
            removed += 1
            pages2 = layout(rows)
        pages = pages2
        while len(pages) < target_pages(len(pages)):
            pos = -1 if not EFF_NO_CLOSING else len(pages)
            pages.insert(pos, {"kind": "text", "photos": [], "sec": LAST_SEC, "note": "Short text page"})
        print("restored", restored)

    # Apply explicit whole-page swaps from PAGE_SWAPS (1-based plan page numbers)
    for pair in (globals().get("PAGE_SWAPS") or []):
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            continue
        p1, p2 = int(pair[0]), int(pair[1])
        if not (1 <= p1 <= len(pages) and 1 <= p2 <= len(pages)) or p1 == p2:
            print(f"WARNING: PAGE_SWAPS ({p1}, {p2}) out of range (1..{len(pages)}) — skipped")
            continue
        if pages[p1 - 1]["kind"] in ("spread", "intro") or pages[p2 - 1]["kind"] in ("spread", "intro"):
            print(f"WARNING: PAGE_SWAPS ({p1}, {p2}) touches a 2-page spread/intro — skipped")
            continue
        pages[p1 - 1], pages[p2 - 1] = pages[p2 - 1], pages[p1 - 1]

    page_of: dict[int, int] = {}
    for i, pg in enumerate(pages):
        pg["no"] = i + 1
        secs = []
        for n in pg["photos"]:
            s = by_n[n]["sec"] if pg["kind"] not in ("intro", "title") else pg["sec"]
            if s not in secs:
                secs.append(s)
        pg["secs"] = secs or [pg["sec"]]
        for n in pg["photos"]:
            page_of.setdefault(n, i + 1)
    for r in rows:
        r["page"] = page_of.get(r["n"])
        if COVER_ONLY and r["n"] == COVER:
            r["page"] = 0  # the book cover
        if r["keep"] and r["page"] is None:
            raise SystemExit(f"kept photo {r['n']} has no page")
    return {
        "sections": SEC,
        "pages": pages,
        "photos": rows,
        "space_cut": removed,
        "variant": _V_PATHS["variant"],
        "page_w_cm": _PW_EFF,
        "page_h_cm": _PH_EFF,
    }


if __name__ == "__main__":
    plan = build()
    plan_path = _V_PATHS["plan"]
    os.makedirs(os.path.dirname(plan_path) or ".", exist_ok=True)
    json.dump(plan, open(plan_path, "w"), ensure_ascii=False, indent=1)
    sel_out = _V_ARGS["export_selection"] or ("selection.json" if globals().get("EXPORT_SELECTION") else "")
    if sel_out:
        sel_doc = VU.export_selection(plan, globals(), sel_out)
        print(f"exported shared selection -> {sel_out} ({len(sel_doc['kept'])} kept, {len(sel_doc['heroes'])} heroes)")
    ph, pg = plan["photos"], plan["pages"]
    keep = [p for p in ph if p["keep"]]
    v_lbl = f" [variant={_V_PATHS['variant']}, {_PW_EFF:g}x{_PH_EFF:g} cm]" if _V_PATHS["variant"] else ""
    print(f"pages{v_lbl}", len(pg), "keep", len(keep), "out", len(ph) - len(keep), "space cut", plan["space_cut"])
    gp_stars = [p for p in ph if p.get("gp_starred") and not p.get("is_video")]
    if gp_stars:
        stars_kept = [p for p in gp_stars if p["keep"]]
        stars_hero = [p for p in stars_kept if p.get("hero")]
        print(f"★ GP starred photos: {len(stars_kept)}/{len(gp_stars)} kept ({len(stars_hero)} heroes)")
    burst_ids = {p["burst_id"] for p in ph if p.get("burst_id")}
    if burst_ids:
        print(f"burst clusters: {len(burst_ids)} (1-click alternatives enabled in planner)")
    kinds: dict[str, int] = {}
    for p in pg:
        kinds[p["kind"]] = kinds.get(p["kind"], 0) + 1
    print(kinds)
    last = 0
    gaps = []
    for p in pg:
        if p["kind"] in ("hero", "spread", "intro", "title"):
            gaps.append(p["no"] - last)
            last = p["no"]
    print("hero gaps", gaps)
    print("promoted", [p["n"] for p in ph if p.get("promoted")])

