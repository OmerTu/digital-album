"""Add crop-free frame positions (cm) to every page in plan.json.

Lay-flat books (Picabook Diamond 29x22 -> 58x22 cm; Lupa Dutch 30x22 -> 60x22 cm):
when both pages of an open spread show the same place, the two pages are laid out as
one continuous spread canvas and photos may cross the center fold.
"""
import json

import layout
from layout import GAP, best_layout

COMPANY = "Picabook"
ALBUM_PRESET: str | None = None
PW: float | None = None
PH: float | None = None
BOX: tuple | None = None
SPREAD_BOX: tuple | None = None
INTRO_BOX: tuple | None = None
INTRO_SPREAD_BOX: tuple | None = None
TEXT_BOX: tuple | None = None
ALIGN_SPREAD_MARGINS: bool | None = None
CLEAN_MARGIN_Y: float | None = None
HEADER_MARGIN_TOP: float | None = None
MARGIN_X: float | None = None
MARGIN_BOTTOM: float | None = None
NO_PAGE_TITLES: bool | None = None
MAX_PHOTOS_PER_PAGE: int | None = None
QR_CODES: list[dict] = []
QR_DEFAULT_Y: float | None = None
QR_DEFAULT_SIZE: float | None = None
QR_CLEAR_BELOW: float | None = None
HIDDEN_TITLES: dict[int, list[str]] = {}
EXTRA_TITLES: dict[int, str] = {}
TITLE_BOTTOM: set[int] = set()
HERO_TITLE_PAGES: set[int] = set()
NO_MERGE_PAGES: set[int] = set()
MIRROR_PAGES: set[int] = set()
SWAPS: list[tuple[int, int]] = []  # photo pairs that trade places (from the review marks)
SAME_SIZE: list[tuple[int, ...]] = []  # photos shown side by side at the same height
LOW_FILL = 0.86
INTRO_TEXT_BOX = True  # False: the motorhome intro spread has no text box (its text lives on the opening-words page)
SPREAD_3_PLACES = False  # True: spreads with 3 places are laid out as one canvas with 3 areas
TEXT_HALF: dict[str, dict] = {}
BIGGER: list[tuple[int, int]] = []  # (a, b): photo a gets a bigger frame than b (layout is recomputed, not refitted)
SMALLER: set[int] = set()  # photos preferred to get a smaller frame on their page
PHOTO_POSITIONS: dict[int, str] = {}  # photo # -> "right" | "center" | "left" preference within page
FILL_PICKS: list[int] = []
LOCK_FILE = ""  # when the book is locked, the fill-up may only re-add FILL_PICKS
import os, sys  # noqa: E401
sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from album_config import *  # noqa: F401,F403  (per-album settings; run from the album folder)
except ImportError:
    pass
import variant_utils as VU  # noqa: E402
_V_ARGS = VU.parse_variant_args()
_V_PATHS = VU.apply_variant_to_namespace(globals(), _V_ARGS["variant"])
from album_presets import resolve_preset  # noqa: E402
_P = resolve_preset(globals())
PW = float(PW) if PW is not None else (29.0 if str(COMPANY).lower() == "picabook" else 30.0)
PH = float(PH) if PH is not None else 22.0
_CUSTOM_BOX = BOX is not None
_CUSTOM_SPREAD_BOX = SPREAD_BOX is not None
EFF_MARGIN_X = float(_P["MARGIN_X"])
EFF_MARGIN_BOTTOM = float(_P["MARGIN_BOTTOM"])
EFF_CLEAN_MARGIN_Y = float(_P["CLEAN_MARGIN_Y"])
EFF_HEADER_MARGIN_TOP = float(_P["HEADER_MARGIN_TOP"])
EFF_QR_DEFAULT_Y = float(_P["QR_DEFAULT_Y"])
EFF_QR_DEFAULT_SIZE = float(_P["QR_DEFAULT_SIZE"])
EFF_QR_CLEAR_BELOW = float(_P["QR_CLEAR_BELOW"])
EFF_ALIGN_MARGINS = bool(_P["ALIGN_SPREAD_MARGINS"])
EFF_NO_TITLES = bool(_P["NO_PAGE_TITLES"])
EFF_MAX_PER_PAGE = int(_P["MAX_PHOTOS_PER_PAGE"])
BOX = BOX or (EFF_MARGIN_X, EFF_HEADER_MARGIN_TOP, round(PW - 2 * EFF_MARGIN_X, 2), round(PH - EFF_HEADER_MARGIN_TOP - EFF_MARGIN_BOTTOM, 2))
SPREAD_BOX = SPREAD_BOX or (EFF_MARGIN_X, EFF_HEADER_MARGIN_TOP, round(2 * PW - 2 * EFF_MARGIN_X, 2), round(PH - EFF_HEADER_MARGIN_TOP - EFF_MARGIN_BOTTOM, 2))
INTRO_BOX = INTRO_BOX or (EFF_MARGIN_X, EFF_HEADER_MARGIN_TOP, round(max(6.0, PW - 13.2), 2), round(PH - EFF_HEADER_MARGIN_TOP - EFF_MARGIN_BOTTOM, 2))
INTRO_SPREAD_BOX = INTRO_SPREAD_BOX or (EFF_MARGIN_X, EFF_HEADER_MARGIN_TOP, round(max(12.0, 2 * PW - 13.4), 2), round(PH - EFF_HEADER_MARGIN_TOP - EFF_MARGIN_BOTTOM, 2))
TEXT_BOX = TEXT_BOX or (EFF_MARGIN_X, EFF_HEADER_MARGIN_TOP, round(max(5.5, PW - 16.4), 2), round(PH - EFF_HEADER_MARGIN_TOP - EFF_MARGIN_BOTTOM, 2))
layout.BIGGER = list(BIGGER)
layout.SMALLER = {int(x) for x in (SMALLER or set()) if str(x).lstrip("-").isdigit()}
layout.POS_HINTS = {
    int(k): str(v).strip().lower()
    for k, v in (PHOTO_POSITIONS or {}).items()
    if str(k).lstrip("-").isdigit() and str(v).strip().lower() in ("right", "center", "left")
}


def _pages_with_top_header(pages: list[dict]) -> set[int]:
    """Return plan page numbers that will display a top page header."""
    out: set[int] = set()
    shown: set[str] = set()
    for pg in pages:
        no = pg["no"]
        kind = pg["kind"]
        has_head = False
        if no in EXTRA_TITLES and EXTRA_TITLES[no]:
            has_head = True
        elif not EFF_NO_TITLES:
            if kind == "intro" and globals().get("INTRO_TITLE_HE", ""):
                has_head = True
            elif kind == "closing" and globals().get("CLOSING_TITLE_HE", ""):
                has_head = True
            elif kind in ("photos", "text", "feature") or (kind == "hero" and no in HERO_TITLE_PAGES):
                hidden = set(HIDDEN_TITLES.get(no, []))
                for s in (pg.get("secs") or ([pg["sec"]] if pg.get("sec") else [])):
                    if s not in hidden and s not in shown:
                        shown.add(s)
                        has_head = True
        if has_head and no not in TITLE_BOTTOM:
            out.add(no)
    return out


def _page_top_band(no: int, header_pages: set[int]) -> float:
    """Minimum y_top (cm) needed by top QR codes and/or top page header on page `no` (0.0 if clean)."""
    need = EFF_HEADER_MARGIN_TOP if no in header_pages else 0.0
    for q in QR_CODES:
        if int(q.get("page", -1)) != no:
            continue
        qy = float(q.get("y", EFF_QR_DEFAULT_Y))
        qs = float(q.get("s", EFF_QR_DEFAULT_SIZE))
        if qy < 4.5:  # top-band QR code
            need = max(need, round(qy + qs + EFF_QR_CLEAR_BELOW, 2))
    return round(need, 2)


def _page_vertical_band(pages: list[dict]) -> dict[int, tuple[float, float]]:
    """Compute (y0, H) in cm for every page: aligns facing pages of each spread and centers clean pages symmetrically."""
    header_pages = _pages_with_top_header(pages)
    bands: dict[int, tuple[float, float]] = {}

    def _from_top(top_need: float) -> tuple[float, float]:
        if top_need > 0:
            y0 = round(top_need, 2)
            return (y0, round(PH - y0 - EFF_MARGIN_BOTTOM, 2))
        y0 = round(EFF_CLEAN_MARGIN_Y, 2)
        return (y0, round(PH - 2 * EFF_CLEAN_MARGIN_Y, 2))

    # Single first & last pages
    if pages:
        bands[pages[0]["no"]] = _from_top(_page_top_band(pages[0]["no"], header_pages))
        bands[pages[-1]["no"]] = _from_top(_page_top_band(pages[-1]["no"], header_pages))

    # Interior open spreads (right = 2k, left = 2k+1)
    box_kinds = ("photos", "intro", "feature")
    for k in range(1, len(pages) // 2):
        r, l = pages[2 * k - 1], pages[2 * k]
        rn, ln = r["no"], l["no"]
        rt = _page_top_band(rn, header_pages)
        lt = _page_top_band(ln, header_pages)
        if EFF_ALIGN_MARGINS and r["kind"] in box_kinds and l["kind"] in box_kinds:
            shared = max(rt, lt)
            b = _from_top(shared)
            bands[rn] = b
            bands[ln] = b
        else:
            bands[rn] = _from_top(rt)
            bands[ln] = _from_top(lt)
    return bands



def fit(aspect: float, W: float, H: float) -> dict[str, float]:
    """Largest uncropped rectangle of this aspect, centered in W x H."""
    w, h = (W, W / aspect) if W / H < aspect else (H * aspect, H)
    return {"x": round((W - w) / 2, 2), "y": round((H - h) / 2, 2), "w": round(w, 2), "h": round(h, 2)}


def lay_pairs(items: list[tuple[int, float]], W: float, H: float, x0: float = 0, y0: float = 0) -> dict:
    """best_layout, but photos listed together in SAME_SIZE are kept side by side at the same height."""
    items = list(items)
    comps: dict[int, list[tuple[int, float]]] = {}
    for k, group in enumerate(SAME_SIZE):
        here = [it for it in items if it[0] in group]
        if len(here) == len(group) > 1:
            cid = -1000 - k
            pos = min(items.index(it) for it in here)
            for it in here:
                items.remove(it)
            items.insert(pos, (cid, sum(a for _, a in here)))
            comps[cid] = here
    out = best_layout(items, W, H, x0, y0)
    rects = []
    for r in out["rects"]:
        if r["n"] in comps:
            parts = comps[r["n"]]
            total = sum(a for _, a in parts)
            x, inner = r["x"], r["w"] - GAP * (len(parts) - 1)
            for n, a in parts:
                w = inner * a / total
                rects.append({"n": n, "x": round(x, 2), "y": r["y"], "w": round(w, 2), "h": r["h"]})
                x += w + GAP
        else:
            rects.append(r)
    out["rects"] = rects
    return out


def spread_layout(groups: list[list[int]], asp: dict[int, float], ph: dict[int, dict],
                  box: tuple = SPREAD_BOX) -> tuple[list, float, list]:
    """Lay out one open spread (60 x 22 cm). One place = one canvas; two or three places = areas, borders may be off the fold."""
    x0, y0, W, H = box
    if len(groups) == 3:
        best = None
        for s1 in range(int(x0 + 12), int(x0 + W - 23), 2):  # s1 < s2: area c (left), b (middle), a (right)
            for s2 in range(s1 + 11, int(x0 + W - 11), 2):
                a, b, c = groups
                la = lay_pairs([(n, asp[n]) for n in reversed(a)], x0 + W - s2 - 0.7, H, s2 + 0.7, y0)
                lb = lay_pairs([(n, asp[n]) for n in reversed(b)], s2 - s1 - 1.4, H, s1 + 0.7, y0)
                lc = lay_pairs([(n, asp[n]) for n in reversed(c)], s1 - 0.7 - x0, H, x0, y0)
                rects = la["rects"] + lb["rects"] + lc["rects"]
                areas = [r["w"] * r["h"] for r in rects]
                sc = sum(areas) / (W * H) * (0.55 + 0.45 * (min(areas) / max(areas)) ** 0.5)
                if best is None or sc > best[0]:
                    best = (sc, rects, sum(areas) / (W * H), s1, s2)
        _, rects, fill, s1, s2 = best
        a, b, c = groups
        titles3 = [{"sec": ph[a[0]]["sec"], "right": x0 + W}, {"sec": ph[b[0]]["sec"], "right": s2 - 0.7},
                   {"sec": ph[c[0]]["sec"], "right": s1 - 0.7}]
        score3 = best[0]
        # a small place can share an area with its neighbour instead: try [a+b | c] and [a | b+c]
        for g2 in ([a + b, c], [a, b + c]):
            r2, f2, t2 = spread_layout(g2, asp, ph, box)
            areas = [r["w"] * r["h"] for r in r2]
            sc2 = f2 * (0.55 + 0.45 * (min(areas) / max(areas)) ** 0.5)
            if sc2 > score3:
                score3, rects, fill = sc2, r2, f2
                both = g2[0] if len(g2[0]) > len(a) or g2[0] is not a else g2[1]
                titles3 = []
                for grp, t in zip(g2, t2):
                    secs = list(dict.fromkeys(ph[n]["sec"] for n in grp))
                    titles3.append({"sec": secs[0], "secs": secs, "right": t["right"]})
        return rects, fill, titles3
    if len(groups) == 1:
        ns = groups[0]
        lay = lay_pairs([(n, asp[n]) for n in reversed(ns)], W, H, x0, y0)  # earliest photo ends on the right (RTL)
        return lay["rects"], lay["fill"], [{"sec": ph[ns[0]]["sec"], "right": x0 + W}]
    a, b = groups
    best = None
    for split in range(int(x0 + 15), int(x0 + W - 13), 2):
        wl, wr = split - 0.7 - x0, x0 + W - split - 0.7
        lr = lay_pairs([(n, asp[n]) for n in reversed(a)], wr, H, split + 0.7, y0)
        ll = lay_pairs([(n, asp[n]) for n in reversed(b)], wl, H, x0, y0)
        areas = [r["w"] * r["h"] for r in lr["rects"] + ll["rects"]]
        sc = sum(areas) / (W * H) * (0.55 + 0.45 * (min(areas) / max(areas)) ** 0.5)
        if best is None or sc > best[0]:
            best = (sc, lr["rects"] + ll["rects"], sum(areas) / (W * H), split)
    _, rects, fill, split = best
    return rects, fill, [{"sec": ph[a[0]]["sec"], "right": x0 + W}, {"sec": ph[b[0]]["sec"], "right": split - 0.7}]


def main() -> None:
    """Compute rects for all pages."""
    plan_path = _V_PATHS["plan"]
    plan = json.load(open(plan_path))
    pages = plan["pages"]
    ph = {p["n"]: p for p in plan["photos"]}
    asp = {n: p["w"] / p["h"] for n, p in ph.items()}
    order = {p["n"]: p["album_order"] for p in plan["photos"]}
    for pg in pages:
        pg.pop("merged", None)
        pg.pop("titles", None)
        pg["shift"] = 0.0
    vbands = _page_vertical_band(pages)
    merged = 0
    filled: list[int] = []
    for k in range(1, len(pages) // 2):
        right, left = pages[2 * k - 1], pages[2 * k]  # page 2k is the right-hand page (read first)
        sy0, sH = vbands.get(right["no"], (SPREAD_BOX[1], SPREAD_BOX[3]))
        cur_spread_box = SPREAD_BOX if _CUSTOM_SPREAD_BOX else (EFF_MARGIN_X, sy0, round(2 * PW - 2 * EFF_MARGIN_X, 2), sH)
        if right["kind"] == left["kind"] == "intro":
            ns = right["photos"] + left["photos"]
            ib = (INTRO_SPREAD_BOX if _CUSTOM_SPREAD_BOX else (EFF_MARGIN_X, sy0, round(2 * PW - 13.4, 2), sH)) if INTRO_TEXT_BOX else cur_spread_box
            lay = lay_pairs([(n, asp[n]) for n in reversed(ns)], ib[2], ib[3], ib[0], ib[1])
            for pg, shift in ((right, PW), (left, 0.0)):
                pg["rects"], pg["fill"], pg["merged"], pg["shift"], pg["titles"] = lay["rects"], lay["fill"], True, shift, [{"sec": right["sec"], "right": round(2 * PW - EFF_MARGIN_X, 2)}]
                pg["margins"] = {"top": ib[1], "bottom": round(PH - ib[1] - ib[3], 2), "x": EFF_MARGIN_X}
            continue
        if right["kind"] == left["kind"] == "spread" and len(right["photos"]) > 1:  # spread photo + extras on one canvas
            ns = right["photos"]
            x0, y0, W, H = cur_spread_box
            main, extras = ns[0], ns[1:]
            mw = min(H * asp[main], W * 0.62)  # the spread photo: full height on the left (may cross the fold)
            mh = mw / asp[main]
            rects = [{"n": main, "x": x0, "y": round(y0 + (H - mh) / 2, 2), "w": round(mw, 2), "h": round(mh, 2)}]
            rest = W - mw - GAP  # extras: smaller, stacked on the right, vertically centered
            lay = lay_pairs([(n, asp[n]) for n in extras], rest, H * 0.75, x0 + mw + GAP, y0 + H * 0.125)
            rects += lay["rects"]
            fill = sum(r["w"] * r["h"] for r in rects) / (W * H)
            titles = [{"sec": right["sec"], "right": x0 + W}]
            for pg, shift in ((right, PW), (left, 0.0)):
                pg.update(kind="photos", rects=rects, fill=round(fill, 3), merged=True, shift=shift, titles=titles,
                          margins={"top": y0, "bottom": round(PH - y0 - H, 2), "x": EFF_MARGIN_X})
            merged += 1
            continue
        if right["kind"] == left["kind"] == "photos":  # ("feature" pages are never merged)
            if right["no"] in NO_MERGE_PAGES or left["no"] in NO_MERGE_PAGES:
                continue
            ns = sorted(right["photos"] + left["photos"], key=lambda n: order[n])
            groups: list[list[int]] = []
            for n in ns:
                if groups and ph[groups[-1][0]]["sec"] == ph[n]["sec"]:
                    groups[-1].append(n)
                else:
                    groups.append([n])
            if len(groups) > (3 if SPREAD_3_PLACES else 2):
                continue
            box = cur_spread_box
            if left.get("textbox"):  # left half of the left page is kept for text
                tx = TEXT_BOX[0] + TEXT_BOX[2] + 0.8
                box = (tx, cur_spread_box[1], cur_spread_box[0] + cur_spread_box[2] - tx, cur_spread_box[3])
            rects, fill, titles = spread_layout(groups, asp, ph, box)
            if sum(1 for r in rects if r["x"] + r["w"] > PW + 0.01) > EFF_MAX_PER_PAGE or sum(1 for r in rects if r["x"] < PW - 0.01) > EFF_MAX_PER_PAGE:
                continue
            # wide margins left? try adding a good photo of the same place that was cut for space
            for _ in range(2):
                if fill >= LOW_FILL:
                    break
                ts = [ph[n]["cts"] for g in groups for n in g]
                cands = [p for p in plan["photos"] if p.get("space_cut") and any(p["sec"] == ph[g[0]]["sec"] for g in groups)
                         and (not LOCK_FILE or p["n"] in FILL_PICKS)
                         and min(ts) - 12 * 3600000 <= p["cts"] <= max(ts) + 12 * 3600000]
                best = None
                for c in cands:
                    g2 = [sorted(g + [c["n"]], key=lambda n: order[n]) if ph[g[0]]["sec"] == c["sec"] else g for g in groups]
                    r2, f2, t2 = spread_layout(g2, asp, ph, box)
                    if sum(1 for r in r2 if r["x"] + r["w"] > PW + 0.01) > EFF_MAX_PER_PAGE or sum(1 for r in r2 if r["x"] < PW - 0.01) > EFF_MAX_PER_PAGE:
                        continue
                    rank = (c["n"] in FILL_PICKS, f2)  # photos already reviewed on this spread win over new picks
                    if f2 >= fill + 0.02 and min(max(r["w"], r["h"]) for r in r2) >= 7 and (best is None or rank > best[5]):
                        best = (g2, f2, r2, t2, c, rank)
                if not best:
                    break
                groups, fill, rects, titles, c, _ = best
                c["keep"], c["space_cut"], c["out_reason"], c["note"] = True, False, "", "Added to fill a wide spread"
                right["photos"] = right["photos"] + [c["n"]]
                filled.append(c["n"])
            for pg, shift in ((right, PW), (left, 0.0)):
                pg["rects"], pg["fill"], pg["merged"], pg["shift"], pg["titles"] = rects, round(fill, 3), True, shift, titles
                pg["margins"] = {"top": box[1], "bottom": round(PH - box[1] - box[3], 2), "x": EFF_MARGIN_X}
            merged += 1
    for pg in pages:
        k = pg["kind"]
        if pg.get("merged"):
            continue
        if k in ("hero", "title"):
            n = pg["photos"][0]
            pg["rects"] = [dict(n=n, **fit(asp[n], PW, PH))]
        elif k == "spread":
            n = pg["photos"][0]
            pg["rects"] = [dict(n=n, **fit(asp[n], 2 * PW, PH))]
            pg["shift"] = PW if pg["half"] == "right" else 0.0
        elif pg["photos"]:
            py0, pH = vbands.get(pg["no"], (BOX[1], BOX[3]))
            cur_box = BOX if _CUSTOM_BOX else (EFF_MARGIN_X, py0, round(PW - 2 * EFF_MARGIN_X, 2), pH)
            box = TITLE_BOX if k == "title" else INTRO_BOX if (k == "intro" and pg.get("half") == "right") else cur_box
            lay = lay_pairs([(n, asp[n]) for n in pg["photos"]], box[2], box[3], box[0], box[1])
            rects = lay["rects"]
            if pg["no"] in MIRROR_PAGES:
                rects = [dict(r, x=round(PW - r["x"] - r["w"], 2)) for r in rects]
            pg["rects"], pg["fill"] = rects, lay["fill"]
            pg["margins"] = {"top": box[1], "bottom": round(PH - box[1] - box[3], 2), "x": EFF_MARGIN_X}
        else:
            pg["rects"] = []
    # swaps: exchange two photos' frames (same page, same spread, or different pages); if the shapes differ,
    # each photo is fitted inside the other's frame, so nothing is cropped
    def frame_of(n: int) -> dict | None:
        for pg in pages:
            for r in pg.get("rects", []):
                if r["n"] == n:
                    return r
        return None

    done_swaps: list[tuple[int, int]] = []
    for a, b in SWAPS:
        ra, rb = frame_of(a), frame_of(b)
        if not (ra and rb):
            print(f"swap #{a}/#{b} skipped: one of them is not in the book")
            continue
        # each frame keeps its place and receives the other photo (fitted inside it, so nothing is cropped)
        for r, n in ((ra, b), (rb, a)):
            f = fit(asp[n], r["w"], r["h"])
            if f["w"] >= r["w"] * (1 - layout.MAX_TRIM) and f["h"] >= r["h"] * (1 - layout.MAX_TRIM):
                r.update(n=n)  # within the 5% trim rule: the photo fills its new frame (keeps the gaps even)
            else:
                r.update(n=n, x=round(r["x"] + f["x"], 2), y=round(r["y"] + f["y"], 2), w=f["w"], h=f["h"])
        done_swaps.append((a, b))
    for pg in pages:  # page photo lists follow the frames (merged spreads are handled below)
        if pg.get("rects") and not pg.get("merged"):
            pg["photos"] = sorted({r["n"] for r in pg["rects"]}, key=lambda n: order[n])
    # a photo in a merged spread belongs to the page that holds its center
    for k in range(1, len(pages) // 2):
        right, left = pages[2 * k - 1], pages[2 * k]
        if right.get("merged"):
            rp = [r["n"] for r in right["rects"] if r["x"] + r["w"] / 2 >= PW]
            lp = [r["n"] for r in right["rects"] if r["x"] + r["w"] / 2 < PW]
            right["photos"], left["photos"] = sorted(rp, key=lambda n: order[n]), sorted(lp, key=lambda n: order[n])
    page_of = {}
    for pg in pages:
        for n in pg["photos"]:
            page_of.setdefault(n, pg["no"])
    for p in plan["photos"]:
        p["page"] = page_of.get(p["n"]) if p["keep"] else None
    json.dump(plan, open(plan_path, "w"), ensure_ascii=False, indent=1)
    fills = [pg["fill"] for pg in pages if "fill" in pg]
    small = sorted({(r["n"], r["w"], r["h"]) for pg in pages for r in pg.get("rects", []) if max(r["w"], r["h"]) < 7})
    v_lbl = f" [variant={_V_PATHS['variant']}]" if _V_PATHS["variant"] else ""
    avg_fill = round(sum(fills) / len(fills), 2) if fills else 0.0
    print("added to fill wide spreads:", filled)
    print("swaps applied:", done_swaps)
    print(f"merged spreads{v_lbl}", merged, "avg fill", avg_fill, "small photos", small)


if __name__ == "__main__":
    main()
