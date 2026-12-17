"""Write the interactive HTML plan (OUTPUT_HTML) showing every page to scale, the cover, the map,
reasons for out photos, and the photo index with tuning previews.

Usage (run inside an album folder after build_plan.py and layout_pages.py):
    python3 make_html.py
"""
import base64
from html import escape
import io
import json
import os
import re
import sys
from typing import Any

from PIL import Image

sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import variant_utils as VU  # noqa: E402

_V_ARGS = VU.parse_variant_args()
_V_PATHS = VU.variant_paths(_V_ARGS["variant"])

PW: float | None = None
PH_CM: float | None = None

# config overrides
LANG = "he"  # title language: "he" (Hebrew) or "en" (English); the book reads right to left either way
COMPANY = "Picabook"
ALBUM_PRESET = None
NO_PAGE_TITLES = None
NO_MAP_PAGE = None
QR_DEFAULT_Y = None
QR_DEFAULT_SIZE = None
ALBUM_TAB_TITLE = ALBUM_TITLE = "Album plan"
ALBUM_LINE = ""
OUTPUT_HTML = "album-plan.html"
STORE_KEY = "album-marks"
PRODUCT_HTML = ""
TRIP_FACTS: list[tuple[str, str]] = []
COVER = 0
COVER_ONLY = False
COVER_TITLE_HE = COVER_SUB_HE = SPINE_TEXT_HE = ""
SPINE_SIZE_PT = 14
SPINE_COLOR = "#1F2328"
COVER_BG_COLOR = "#FFFFFF"
COVER_TITLE_COLOR = "#FFFFFF"
INTRO_TITLE_HE = INTRO_TEXT_HE = ""
OPENING_TITLE_HE = OPENING_TEXT_HE = OPENING_SIGN_HE = ""
INTRO_TEXT_BOX = True
TEXT_HALF: dict = {}
QR_CODES: list = []
VIDEO_TITLES: dict[int, str] = {}
VIDEO_LINKS: dict[int, str] = {}
EXTRA_TUNE: dict[int, dict] = {}
SUGGESTED_CROPS: dict[int, Any] = {}
APPROVED_CROPS: dict[int, Any] = {}
THEMES: list = []
THEME_NOTE = ""
EDITOR_OFFSET = None
LUPA_OFFSET = None  # page numbers shown = editor's numbering (0 for Picabook, +1 for Lupa opening-words page)
from album_config import *  # noqa: F401,F403,E402
_V_PATHS = VU.apply_variant_to_namespace(globals(), _V_ARGS["variant"])
from album_presets import resolve_preset  # noqa: E402
_P = resolve_preset(globals())
EFF_NO_TITLES = bool(_P["NO_PAGE_TITLES"])
EFF_PAGE_BG_WHITE = bool(_P["PAGE_BG_WHITE"])
EFF_QR_DEFAULT_Y = float(_P["QR_DEFAULT_Y"])
EFF_QR_DEFAULT_SIZE = float(_P["QR_DEFAULT_SIZE"])

plan = json.load(open(_V_PATHS["plan"]))
photos = plan["photos"]
keep = [p for p in photos if p["keep"]]
out = [p for p in photos if not p["keep"]]
space = [p for p in photos if p.get("space_cut")]
PAGES = plan["pages"]
n_pages = len(PAGES)
n_hero = sum(1 for p in PAGES if p["kind"] == "hero")
n_spread = sum(1 for p in PAGES if p["kind"] == "spread") // 2
_comp_lower = str(globals().get("COMPANY", "Picabook")).lower()
PW = float(PW) if PW is not None else (29.0 if _comp_lower == "picabook" else 30.0)
PH_CM = float(globals().get("PH", PH_CM) or 22.0)
LANG_NAME = {"he": "Hebrew", "en": "English"}.get(LANG, LANG)
OPENING_SPAN = f"<span>{escape(OPENING_TEXT_HE)}</span>" if globals().get("OPENING_TEXT_SHOW", True) else ""
_ed_off = EDITOR_OFFSET if EDITOR_OFFSET is not None else LUPA_OFFSET
OFF = _ed_off if _ed_off is not None else (0 if _comp_lower == "picabook" else (1 if (COVER_ONLY and OPENING_TEXT_HE) else 0))


def img_b64(path: str, size: int, quality: int = 72, crop_box: list[float] | tuple | None = None) -> str:
    """JPEG preview as base64 (optionally cropped to normalized (x0, y0, x1, y1))."""
    im = Image.open(path).convert("RGB")
    if crop_box:
        x0, y0, x1, y1 = (float(v) for v in crop_box)
        w, h = im.size
        im = im.crop((round(x0 * w), round(y0 * h), round(x1 * w), round(y1 * h)))
    im.thumbnail((size, size))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=quality)
    return base64.b64encode(buf.getvalue()).decode()


def local_date(n: int) -> str:
    p = next((x for x in photos if x["n"] == n), None)
    if not p:
        return ""
    m = p["local"][5:10]
    return f"{m[3:5]}.{m[0:2]}"


def tune_txt(t: dict) -> str:
    b, c, s = t.get("bright", 0), t.get("contrast", 0), t.get("sat", 0)
    parts = []
    if b:
        parts.append(f"{'+' if b > 0 else ''}{b}% bright")
    if c:
        parts.append(f"{'+' if c > 0 else ''}{c}% contrast")
    if s:
        parts.append(f"{'+' if s > 0 else ''}{s}% sat")
    return ", ".join(parts) or "neutral"


VIDEO_LINKS_NORM: dict[int, str] = {
    int(k): str(v).strip()
    for k, v in (globals().get("VIDEO_LINKS") or {}).items()
    if str(k).lstrip("-").isdigit() and str(v).strip()
}


def resolve_qr_url(q: dict[str, Any]) -> str:
    """Resolve destination URL of a QR code: VIDEO_LINKS[video_n], explicit url, decoded image, or fallback share_url."""
    vn = q.get("video_n")
    if vn is not None:
        try:
            vn_int = int(vn)
            if vn_int in VIDEO_LINKS_NORM:
                return VIDEO_LINKS_NORM[vn_int]
        except (TypeError, ValueError):
            pass
    if q.get("url"):
        return q["url"]
    for key in ("file", "src"):
        path = q.get(key)
        if path and os.path.exists(path):
            try:
                import cv2
                im = cv2.imread(path)
                if im is not None:
                    im = cv2.copyMakeBorder(im, 40, 40, 40, 40, cv2.BORDER_CONSTANT, value=[255, 255, 255])
                    for det_cls in (getattr(cv2, "QRCodeDetectorAruco", None), cv2.QRCodeDetector):
                        if det_cls:
                            val, _, _ = det_cls().detectAndDecode(im)
                            if val:
                                return val
            except Exception:
                pass
    if q.get("video_n"):
        p = next((x for x in photos if x["n"] == q["video_n"]), None)
        if p and (p.get("share_url") or p.get("url")):
            return p.get("share_url") or p.get("url")
    return ""


# Pre-resolve and cache QR URLs
QR_URL_MAP: dict[int, str] = {}
for _idx, _q in enumerate(QR_CODES):
    _u = resolve_qr_url(_q)
    QR_URL_MAP[_idx] = _u
    if _u:
        _q["url"] = _u


VIDEO_TITLES_NORM: dict[int, str] = {
    int(k): str(v).strip()
    for k, v in (globals().get("VIDEO_TITLES") or {}).items()
    if str(k).lstrip("-").isdigit()
}
_EXTRA_TUNE_MAP: dict[int, dict] = globals().get("EXTRA_TUNE") or {}


def norm_crop(val: Any) -> dict[str, Any] | None:
    """Validate normalized crop box (x0, y0, x1, y1) in 0..1."""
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


SUGGESTED_CROPS_NORM: dict[int, dict[str, Any]] = {}
for _k, _v in (globals().get("SUGGESTED_CROPS") or {}).items():
    if str(_k).lstrip("-").isdigit():
        _nc = norm_crop(_v)
        if _nc:
            SUGGESTED_CROPS_NORM[int(_k)] = _nc

APPROVED_CROPS_NORM: dict[int, dict[str, Any]] = {}
for _k, _v in (globals().get("APPROVED_CROPS") or {}).items():
    if str(_k).lstrip("-").isdigit():
        _nc = norm_crop(_v)
        if _nc:
            APPROVED_CROPS_NORM[int(_k)] = _nc


def effective_tune(p: dict[str, Any]) -> dict[str, Any]:
    """Merge per-photo EXTRA_TUNE overrides (bright/contrast/sat) so the HTML After view matches print files."""
    ex = _EXTRA_TUNE_MAP.get(p["n"], {})
    return {**p["tune"], **{k: v for k, v in ex.items() if k in ("bright", "contrast", "sat")}}


def resolve_qr_title(q: dict[str, Any]) -> str:
    """Resolve the title shown next to a QR code: VIDEO_TITLES[video_n] overrides/fills QR title_he."""
    vn = q.get("video_n")
    if vn is not None:
        try:
            vn_int = int(vn)
            if vn_int in VIDEO_TITLES_NORM:
                return VIDEO_TITLES_NORM[vn_int]
        except (TypeError, ValueError):
            pass
    return str(q.get("title_he") or q.get("title") or "").strip()


SEC = {s[0]: {"he": s[1], "en": s[2]} for s in SECTIONS}
big = {pg["photos"][0] for pg in PAGES if pg["kind"] in ("hero", "spread", "feature")}
frames = {}
for pg in PAGES:
    for r in pg.get("rects", []):
        frames[r["n"]] = f"{r['w']:.1f} × {r['h']:.1f} cm"

mates: dict[int, list[int]] = {}
for i, pg in enumerate(PAGES):
    group = [r["n"] for r in pg.get("rects", [])] if pg.get("merged") else list(pg["photos"])
    for n in group:
        mates.setdefault(n, [])
        mates[n] += [m for m in group if m != n and m not in mates[n]]
data = {}
pending_scrops: dict[int, dict[str, Any]] = {}
applied_acrops: dict[int, dict[str, Any]] = {}
gp_starred_set: set[int] = set()
gp_starred_by_map: dict[int, list[str]] = {}
burst_info_map: dict[int, dict[str, Any]] = {}
accounts_seen: set[str] = set()
for p in photos:
    if p.get("account"):
        accounts_seen.add(str(p["account"]))
multi_account = len(accounts_seen) > 1
cfg_gp_starred = {int(x) for x in (globals().get("GP_STARRED") or set()) if str(x).lstrip("-").isdigit()}

for p in photos:
    _t = effective_tune(p)
    _ac = APPROVED_CROPS_NORM.get(p["n"]) or norm_crop(p.get("approved_crop"))
    _sc = SUGGESTED_CROPS_NORM.get(p["n"]) or norm_crop(p.get("suggested_crop"))
    if _ac:
        applied_acrops[p["n"]] = _ac
        if _sc and _sc["box"] == _ac["box"]:
            _sc = None
    _sc_info = None
    if _sc:
        x0, y0, x1, y1 = _sc["box"]
        ow = int(p.get("orig_w") or p["w"])
        oh = int(p.get("orig_h") or p["h"])
        cw, ch = max(1, round(ow * (x1 - x0))), max(1, round(oh * (y1 - y0)))
        _sc_info = {
            "box": _sc["box"],
            "reason": _sc["reason"],
            "ar": round(cw / ch, 3),
            "w": cw,
            "h": ch,
            "ow": ow,
            "oh": oh,
        }
        pending_scrops[p["n"]] = _sc_info
    _gs = bool(p.get("gp_starred") or (p["n"] in cfg_gp_starred))
    _gsb = list(p.get("gp_starred_by") or ([] if not _gs else ["google"]))
    if _gs:
        gp_starred_set.add(p["n"])
        gp_starred_by_map[p["n"]] = _gsb
    _bm = [int(x) for x in (p.get("burst_members") or []) if str(x).lstrip("-").isdigit()]
    _bid = str(p.get("burst_id") or "")
    if _bid and len(_bm) >= 2:
        burst_info_map[p["n"]] = {
            "bid": _bid,
            "members": _bm,
            "xc": bool(p.get("burst_cross_camera")),
            "best": int(p.get("burst_best") or _bm[0]),
        }
    _local_str = str(p.get("local") or "")
    _day_iso = _local_str[:10] if len(_local_str) >= 10 else ""
    _time_hm = _local_str[11:16] if len(_local_str) >= 16 else ""
    _is_vid = bool(p.get("is_video") or p.get("kind") == "video" or (p.get("video_dur_s", 0) > 0) or ("video clip" in (p.get("reason") or "").lower()))
    data[str(p["n"])] = {
        "n": p["n"], "o": p["album_order"], "k": p["keep"], "sc": bool(p.get("space_cut")),
        "pl": p["place"], "s": p["scene"], "q": p["quality"], "pg": ("cover" if p["page"] == 0 else p["page"] + OFF if p["page"] else p["page"]), "sec": p["sec"],
        "r": p["out_reason"], "t": _t, "tt": tune_txt(_t), "d": local_date(p["n"]),
        "day": _day_iso, "tm": _time_hm, "cts": int(p.get("real_cts") or p.get("cts") or p.get("ts") or 0), "vid": _is_vid,
        "fx": p["fix"], "note": p.get("note", ""), "fr": frames.get(p["n"], ""),
        "h": p["n"] in big, "ar": round(p["w"] / p["h"], 3),
        "ow": int(p.get("orig_w") or p["w"]), "oh": int(p.get("orig_h") or p["h"]),
        "mt": mates.get(p["n"], []),
        "u": p.get("url", ""), "su": p.get("share_url", ""),
        "mp": p.get("mp", 0), "sh": p.get("sharp", 0),
        **({"ac": str(p.get("account") or "")} if multi_account and p.get("account") else {}),
        **({"gs": True, "gsb": _gsb} if _gs else {}),
        **({"bid": _bid, "bm": _bm, "bxc": bool(p.get("burst_cross_camera"))} if (_bid and len(_bm) >= 2) else {}),
        **({"scrop": _sc_info} if _sc_info else {}),
        **({"acrop": _ac} if _ac else {}),
    }

n_gp_starred = sum(1 for p in photos if not p.get("is_video") and p["n"] in gp_starred_set)
n_gp_starred_kept = sum(1 for p in photos if not p.get("is_video") and p["n"] in gp_starred_set and p["keep"])
n_burst_clusters = len({v["bid"] for v in burst_info_map.values()})
n_burst_photos = len(burst_info_map)

# Video Gallery collection (+ optional video_analysis/video_report.json)
qr_by_video_n: dict[int, dict] = {}
for _q in QR_CODES:
    _vn = _q.get("video_n")
    if _vn is not None:
        qr_by_video_n[int(_vn)] = _q

raw_items_url_map: dict[str, str] = {}
if os.path.exists("raw_items.json"):
    try:
        _raw_meta = json.load(open("raw_items.json"))
        _alb, _k = _raw_meta.get("album"), _raw_meta.get("key")
        if _alb and _k:
            for _item in _raw_meta.get("items", []):
                if isinstance(_item, list) and _item:
                    raw_items_url_map[_item[0]] = f"https://photos.google.com/share/{_alb}/photo/{_item[0]}?key={_k}"
    except Exception:
        pass

vid_report_map: dict[int, dict[str, Any]] = {}
_vr_path = globals().get("VIDEO_ANALYSIS_FILE") or "video_analysis/video_report.json"
if _vr_path and os.path.exists(_vr_path):
    try:
        _vr_doc = json.load(open(_vr_path, encoding="utf-8"))
        for _vv in _vr_doc.get("videos", []):
            if "n" in _vv:
                vid_report_map[int(_vv["n"])] = _vv
    except Exception:
        pass

video_list: list[dict[str, Any]] = []
v_strips: dict[str, str] = {}
v_best_thumbs: dict[int, str] = {}
for p in photos:
    _is_vid = bool(p.get("is_video") or p.get("kind") == "video" or (p.get("video_dur_s", 0) > 0) or ("video clip" in (p.get("reason") or "").lower()) or p["n"] in qr_by_video_n)
    if not _is_vid:
        continue
    _va = vid_report_map.get(p["n"]) or p.get("video_analysis") or {}
    _dur_s = float(_va.get("duration_s") or p.get("video_dur_s", 0.0) or 0.0)
    _dur_str = f"{int(_dur_s // 60)}:{int(_dur_s % 60):02d}" if _dur_s > 0 else ""
    _qr_match = qr_by_video_n.get(p["n"])
    _in_album = bool(_qr_match or p.get("keep"))
    _qr_page = (_qr_match.get("page") + OFF) if (_qr_match and _qr_match.get("page")) else (p.get("page") if p.get("page") else None)
    _qr_title = VIDEO_TITLES_NORM.get(p["n"])
    if _qr_title is None:
        _qr_title = resolve_qr_title(_qr_match) if _qr_match else ""
    _qr_url = VIDEO_LINKS_NORM.get(p["n"]) or (_qr_match.get("url", "") if _qr_match else "")
    _share_url = VIDEO_LINKS_NORM.get(p["n"]) or _qr_url or p.get("share_url") or raw_items_url_map.get(p.get("id")) or p.get("url", "")
    _v_gs = bool(p["n"] in gp_starred_set or _va.get("gp_starred"))
    _v_gsb = gp_starred_by_map.get(p["n"]) or list(_va.get("gp_starred_by") or [])
    _strip_path = str(_va.get("strip_path") or "")
    _has_strip = bool(_strip_path and os.path.exists(_strip_path))
    if _has_strip:
        v_strips[str(p["n"])] = img_b64(_strip_path, 960, 80)
    _best_fp = str(_va.get("best_frame_path") or "")
    if _best_fp and os.path.exists(_best_fp):
        v_best_thumbs[p["n"]] = _best_fp
    _sug_title = str((_va.get("suggested_title_he") if LANG == "he" else _va.get("suggested_title_en")) or _va.get("suggested_title_he") or "").strip()
    _atags = list((_va.get("audio_tags_he") if LANG == "he" else _va.get("audio_tags")) or _va.get("audio_tags") or [])
    _tier = str(_va.get("liveliness_tier") or "")
    _tier_lbl = str((_va.get("liveliness_label_he") if LANG == "he" else _va.get("liveliness_label_en")) or "")

    video_list.append({
        "n": p["n"],
        "in_album": _in_album,
        "page": _qr_page,
        "qr_title": _qr_title,
        "qr_url": _qr_url,
        "dur": _dur_s,
        "dur_str": _dur_str,
        "pl": p.get("place", ""),
        "s": p.get("scene", ""),
        "d": local_date(p["n"]),
        "su": _share_url,
        "u": p.get("url", ""),
        "sec": p.get("sec", ""),
        **({"gs": True, "gsb": _v_gsb} if _v_gs else {}),
        **({"live": _va.get("liveliness_score"), "tier": _tier, "tier_lbl": _tier_lbl} if _va.get("liveliness_score") is not None else {}),
        **({"atags": _atags} if _atags else {}),
        **({"sug_title": _sug_title} if _sug_title else {}),
        **({"tr": str(_va.get("transcript") or "")} if _va.get("transcript") else {}),
        **({"strip": True} if _has_strip else {}),
    })

in_album_vids = [v for v in video_list if v["in_album"]]
out_album_vids = [v for v in video_list if not v["in_album"]]
n_gp_star_vids = sum(1 for v in video_list if v.get("gs"))
n_analyzed_vids = sum(1 for v in video_list if v.get("live") is not None)
n_lively_vids = sum(1 for v in video_list if v.get("tier") in ("top", "lively"))
imgs = {
    str(p["n"]): img_b64(
        v_best_thumbs.get(p["n"]) or f"thumbs/{p['n']:03d}.jpg",
        600 if p["n"] in big else 360,
        crop_box=applied_acrops[p["n"]]["box"] if p["n"] in applied_acrops else None,
    )
    for p in photos
}
crop_imgs = {}
for _cn, _sc in pending_scrops.items():
    _src_path = f"originals/{_cn:03d}.jpg" if os.path.exists(f"originals/{_cn:03d}.jpg") else f"thumbs/{_cn:03d}.jpg"
    if os.path.exists(_src_path):
        crop_imgs[str(_cn)] = img_b64(_src_path, 900, 82, crop_box=_sc["box"])
n_scrops = len(pending_scrops)
map_img = img_b64("map/route_map.png", 1800, 82) if os.path.exists("map/route_map.png") else ""
for _i, _n in globals().get("BG_TEXTURES", {}).items():  # spread backgrounds: the sharp print file, not the 600 px thumb
    tex_path = f"ready/upload/texbg_s{_i:02d}_{_n}.jpg"
    if os.path.exists(tex_path):
        imgs[f"tex{_i}"] = img_b64(tex_path, 1800, 85)
new_photos = [p for p in photos if p.get("new")]  # extra photos the user shared – candidates, not in the book yet
new_html = ("<h2 id='new'>New photos to consider · #" + f"{new_photos[0]['n']}–#{new_photos[-1]['n']}</h2>"
            "<div class='muted'>Not in the book yet – tell me by number to add one, to replace a photo, or to use it as a page background.</div>"
            "<div class='newgrid' style='display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:12px;margin:12px 0 28px'>"
            + "".join(f"<figure style='margin:0'><img src='data:image/jpeg;base64,{imgs[str(p['n'])]}' alt='#{p['n']}' "
                      f"style='width:100%;height:150px;object-fit:contain;background:#222;border-radius:6px'>"
                      f"<figcaption style='font-size:12px;line-height:1.35'><b>#{p['n']}</b> · {local_date(p['n'])} · {escape(p['place'])}<br>"
                      f"{escape(p['scene'])}<br><span class='muted'>{escape(p['note'])}</span></figcaption></figure>" for p in new_photos)
            + "</div>") if new_photos else ""

theme_imgs = {f: img_b64(f"themes/{f}.jpg", 750, 80) for *_, fs in globals().get("THEMES", []) for f in fs if os.path.exists(f"themes/{f}.jpg")}

EMO = json.load(open("symbols/emoji/map.json")) if os.path.exists("symbols/emoji/map.json") else {}  # optional symbols
def png_b64(path: str, size: int) -> str:
    """Small transparent PNG as base64."""
    im = Image.open(path).convert("RGBA")
    im.thumbnail((size, size))
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode()


emo_b64 = {k: png_b64(f"symbols/emoji/{k}.png", 160) for k in EMO if os.path.exists(f"symbols/emoji/{k}.png")}
USED_SYM: set[str] = set()
SHOW_SYMBOLS = False  # no icons/symbols in page headers


def symbol_once(sec: str) -> str:
    """The place's cartoon symbol — each symbol appears once in the whole book."""
    if not SHOW_SYMBOLS or sec not in EMO or sec in USED_SYM:
        return ""
    USED_SYM.add(sec)
    return f"<b class='sym s-emo_{sec}' title='symbol'></b>"


def sym_css() -> str:
    """One CSS rule per symbol, so each image is embedded once."""
    return "\n".join(f".s-emo_{k}{{background-image:url(data:image/png;base64,{b})}}" for k, b in emo_b64.items())


def title_html(secs: list[str], page_used: list[bool]) -> str:
    """Hebrew place title(s); at most one symbol per page."""
    parts = []
    for s_ in secs:
        if s_ in SHOWN_SECS:  # a header is never repeated — later pages of the same place get none
            continue
        SHOWN_SECS.add(s_)
        sym = "" if page_used[0] else symbol_once(s_)
        if sym:
            page_used[0] = True
        parts.append(f"<span class='tt'>{sym}{escape(SEC[s_]['he'])}</span>")
    out = " · ".join(parts)
    if parts and not any("\u0590" <= ch <= "\u05ff" for ch in out):  # all-English header reads left to right
        return f"<span dir='ltr'>{out}</span>"
    return out


SHOWN_SECS: set[str] = set()
page_titles: dict[int, str] = {}
for pg in PAGES:
    k = pg["kind"]
    page_titles[pg["no"]] = {"title": "", "intro": INTRO_TITLE_HE, "map": "", "closing": globals().get("CLOSING_TITLE_HE", ""), "opening": "",
                             "text": "", "hero": "", "spread": ""}.get(k, "PLACE")
    if k == "hero" and pg["no"] in globals().get("HERO_TITLE_PAGES", set()):
        page_titles[pg["no"]] = "PLACE"  # a full-page photo that keeps its section title


def pct(v: float, total: float) -> str:
    """cm -> percent of page."""
    return f"{v / total * 100:.3f}%"


def ink(n: int, half: str = "") -> str:
    """Title colour that stands out on the blurred fill behind it.
    half = "l"/"r" for a fill stretched across the open spread, "" for a fill that covers one page."""
    thumb_path = f"thumbs/{n:03d}.jpg"
    if not os.path.exists(thumb_path):
        return "ink-dark"
    im = Image.open(thumb_path).convert("L")
    w, h = im.size
    box = {"l": (0, 0, w // 2, h // 8), "r": (w // 2, 0, w, h // 8)}.get(half, (0, 0, w, h // 8))
    lum = sum(i * c for i, c in enumerate(im.crop(box).histogram())) / max(1, sum(im.crop(box).histogram())) * 0.92
    return "ink-dark" if lum > 140 else "ink-light"


def tile(n: int, x: float, y: float, w: float, h: float, total_w: float = PW) -> str:
    """One photo frame, positioned in % of the page (x may be negative / beyond the page for lay-flat spreads)."""
    if x + w <= 0 or x >= PW:
        return ""
    vis = min(x + w, PW) - max(x, 0.0)
    if x >= -0.01 and x + w <= PW + 0.01:
        tag = f"<i>{n}</i>"
    elif vis >= w / 2:  # photo crosses the fold: tag on the page holding most of it, away from the fold
        tag = f"<i class='tl'>{n}</i>" if x + w > PW else f"<i>{n}</i>"
    else:
        tag = ""
    acts = ""
    if -0.01 <= x < PW:
        t_rep = "סמן להחלפה / הסרה (✕)" if LANG == "he" else "Mark for replacement / remove (✕)"
        t_q = "סמן בסימן שאלה (?)" if LANG == "he" else "Mark with question (?)"
        t_mv = "העבר לעמוד אחר (או גרור לעמוד) ↪" if LANG == "he" else "Move to another page (or drag onto a page) ↪"
        t_big = "הגדל תמונה בדף (⬆ Bigger)" if LANG == "he" else "Make Bigger on page (⬆)"
        t_hero = "עמוד שלם (🖼 Full Page)" if LANG == "he" else "Toggle Full Page (🖼)"
        t_crop = "חיתוך ידני אינטראקטיבי (✂ Crop)" if LANG == "he" else "Interactive Crop (✂)"
        t_zoom = "הגדל תמונה (איכות גבוהה) 🔍" if LANG == "he" else "Enlarge high-res 🔍"
        acts = ("<span class='ph-acts'>"
                f"<button type='button' class='ph-act-btn mk' title='{t_rep}'>✕</button>"
                f"<button type='button' class='ph-act-btn mk-q' title='{t_q}'>?</button>"
                f"<button type='button' class='ph-act-btn mk-move' title='{t_mv}'>↪</button>"
                f"<button type='button' class='ph-act-btn mk-big' title='{t_big}'>⬆</button>"
                f"<button type='button' class='ph-act-btn mk-hero' title='{t_hero}'>🖼</button>"
                f"<button type='button' class='ph-act-btn mk-crop' title='{t_crop}'>✂</button>"
                f"<button type='button' class='ph-act-btn mk-z' title='{t_zoom}'>🔍</button>"
                "</span><span class='q-badge' style='display:none'>?</span><span class='ph-edit-badges'></span>")
    gp_badge = ""
    if n in gp_starred_set and tag:
        gsb = gp_starred_by_map.get(n) or []
        star_sym = "★★" if len(gsb) >= 2 else "★"
        star_pos = " tl" if "class='tl'" in tag else ""
        star_tip = escape(
            (f"מועדף ב-Google Photos ({', '.join(gsb)})" if LANG == "he" else f"Google Photos Starred ({', '.join(gsb)})")
            if gsb else ("מועדף ב-Google Photos" if LANG == "he" else "Google Photos Starred")
        )
        gp_badge = f"<span class='gp-star-badge{star_pos}' title='{star_tip}'>{star_sym}</span>"
    burst_chip = ""
    if n in burst_info_map and tag:
        bi = burst_info_map[n]
        n_alts = len(bi["members"]) - 1
        b_lbl = (f"⧉ +{n_alts}" if n_alts > 0 else "⧉")
        xc_note = (" (מצלמות שונות)" if LANG == "he" else " (cross-camera)") if bi.get("xc") else ""
        b_tip = escape(
            f"רצף של {len(bi['members'])} צילומים{xc_note} — לחץ להחלפה בקליק"
            if LANG == "he"
            else f"Burst of {len(bi['members'])} shots{xc_note} — click to switch in 1 click"
        )
        burst_chip = f"<button type='button' class='burst-chip' data-n='{n}' title='{b_tip}'>{b_lbl}</button>"
    crop_chip = ""
    if n in pending_scrops and tag:
        chip_pos = " tr" if "class='tl'" in tag else ""
        chip_lbl = "✂ הצעת חיתוך" if LANG == "he" else "✂ Suggested crop"
        chip_tip = escape(pending_scrops[n].get("reason") or ("לחץ להשוואת לפני/אחרי ולאישור חיתוך" if LANG == "he" else "Click to compare Before/After and approve crop"))
        crop_chip = f"<button type='button' class='crop-chip{chip_pos}' data-n='{n}' title='{chip_tip}'>{chip_lbl}</button>"
    return (f"<div class='ph' data-n='{n}' draggable='true' style='left:{pct(x, total_w)};top:{pct(y, PH_CM)};"
            f"width:{pct(w, total_w)};height:{pct(h, PH_CM)}'>{tag}{gp_badge}{crop_chip}{burst_chip}{acts}</div>")


def pcol(page: str, no) -> str:
    """One page plus its number and subtle whole-page swap trigger underneath."""
    if no != "" and str(no).isdigit():
        sw_tip = "החלף עמוד שלם עם עמוד אחר (2 קליקים)" if LANG == "he" else "Swap this whole page with another page (2 clicks)"
        sw_lbl = "⇄ החלף עמוד" if LANG == "he" else "⇄ Swap page"
        return (
            f"<div class='pcol'>{page}"
            f"<div class='pno' data-pno='{no}'>"
            f"<span class='pno-num'>{no}</span>"
            f"<button type='button' class='pswap-btn' data-page='{no}' title='{sw_tip}'>{sw_lbl}</button>"
            f"<span class='pswap-badge' data-page='{no}'></span>"
            f"</div></div>"
        )
    return f"<div class='pcol'>{page}<div class='pno'>{no}</div></div>"


def page_html(pg: dict[str, Any] | None, side: str, bg: int | None = None) -> str:
    """One album page (PW x PH_CM cm) drawn to scale. bg = photo whose blur runs across the whole open spread."""
    white_bg = EFF_PAGE_BG_WHITE
    if pg is None:
        if side == "r" and OFF == 1 and COVER_ONLY and OPENING_TEXT_HE:  # Lupa's opening-words page faces page 1 (free extra page)
            ops = globals().get("OPENING_PHOTOS") or ([OPENING_PHOTO] if globals().get("OPENING_PHOTO") else [])
            op_html = "".join(tile(op["n"], op["x"], op["y"], op["w"], op["h"]) for op in ops)
            if globals().get("OPENING_BG") and os.path.exists(globals().get("OPENING_BG") or ""):  # faded photo behind the page
                op_html = (f"<img src='data:image/jpeg;base64,{img_b64(OPENING_BG, 900, 80)}' alt='page 1 background' "
                           f"style='position:absolute;inset:0;width:100%;height:100%;object-fit:cover;z-index:0'>") + op_html
            words = ("" if globals().get("OPENING_BG") else  # no text on page 1 – space for handwriting
                     f"<div class='textpage opening he'><b>{escape(OPENING_TITLE_HE)}</b>{OPENING_SPAN}<i>{escape(OPENING_SIGN_HE)}</i></div>")
            tag = "Page 1 · faded photo background, space for handwriting" if globals().get("OPENING_BG") else "Opening words · Lupa's editable text page (extra page, no charge)"
            return pcol(f"<div class='page opening {side}'>{words}{op_html}<div class='kindtag'>{tag}</div></div>", 1)
        return pcol(f"<div class='page empty {side}'><span>Inside cover</span></div>", "")
    no, kind = pg["no"], pg["kind"]
    title = page_titles.get(no, "")
    shift = pg.get("shift", 0.0)
    used = [False]
    if EFF_NO_TITLES:
        head = ""
    elif pg.get("merged") and kind == "intro":
        head = f"<div class='ptitle'>{symbol_once(pg['sec'])}{escape(title)}</div>" if shift else ""
    elif pg.get("merged"):
        head = ""
        for t in pg["titles"]:
            if t["sec"] in globals().get("HIDDEN_TITLES", {}).get(no, []) and (t["right"] <= PW + 6) == (shift == 0):
                continue  # header the user removed
            on_left = t["right"] <= PW + 6  # a title near the fold goes on the left page so it isn't cut
            if (shift == 0) == on_left:
                r = min(t["right"], PW - 0.7) if on_left else t["right"] - shift
                th = title_html(t.get('secs', [t['sec']]), used)
                if no in globals().get("TITLE_RIGHT_ALIGN", set()):
                    head += f"<div class='ptitle' style='right:3.4%'>{th}</div>" if th else ""
                else:
                    head += f"<div class='ptitle' style='right:{pct(PW - r, PW)}'>{th}</div>" if th else ""
    elif title == "PLACE":
        th = title_html(pg['secs'], used)
        if no in globals().get("TITLE_RIGHT_ALIGN", set()):
            head = f"<div class='ptitle' style='right:3.4%'>{th}</div>" if th else ""
        else:
            head = f"<div class='ptitle'>{th}</div>" if th else ""
    else:
        head = f"<div class='ptitle'>{escape(title)}</div>" if title else ""
    if no in globals().get("TITLE_SCALE", {}) and head:  # smaller header so it fits beside a QR
        head = head.replace("class='ptitle'", f"class='ptitle' style='font-size:calc(clamp(11px,1.45vw,17px)*{globals()['TITLE_SCALE'][no]})'", 1)
    if no in globals().get("TITLE_BOTTOM", set()) and head:  # header moved to the page bottom
        head = head.replace("class='ptitle'", "class='ptitle pbottom'")
    extra = globals().get("EXTRA_TITLES", {}).get(no)
    if extra and extra not in head:
        head += f"<div class='ptitle'><span class='tt' dir='auto'>{escape(extra)}</span></div>"
    body = ""
    if kind == "title":
        r = pg["rects"][0]
        blur_el = f"<div class='blur' data-bg='{r['n']}'></div>" if not white_bg else ""
        body = blur_el + tile(r["n"], r["x"], r["y"], r["w"], r["h"])
        body += f"<div class='covertitle he'>{escape(COVER_TITLE_HE)}<small>{escape(COVER_SUB_HE)}</small></div><div class='kindtag'>Opening page · one family photo</div>"
        return pcol(f"<div class='page {kind} {side}' data-page='{no + OFF}'>{body}</div>", no + OFF)
    # blurred fill that continues across the facing page (when not white background)
    wide_blur = (f"<div class='blur spreadblur' data-bg='{bg}' style='background-position:{'100% 50%' if side == 'r' else '0% 50%'}'></div>"
                 if (bg and not white_bg) else "")
    if kind == "hero":
        r = pg["rects"][0]
        if white_bg:
            body = tile(r["n"], r["x"], r["y"], r["w"], r["h"])
            body += "<div class='kindtag'>Full page · white background</div>"
        else:
            body = (wide_blur or f"<div class='blur' data-bg='{r['n']}'></div>") + tile(r["n"], r["x"], r["y"], r["w"], r["h"])
            body += "<div class='kindtag'>Full page · blurred fill</div>"
            kind += " " + (ink(bg, side) if bg else ink(r["n"]))
    elif kind == "spread":
        r = pg["rects"][0]
        shift = 0 if pg["half"] == "left" else PW  # spread coords: left page = 0–30 cm, right page = 30–60 cm
        if white_bg:
            body = tile(r["n"], r["x"] - shift, r["y"], r["w"], r["h"])
            body += "<div class='kindtag'>Double-page spread · white background</div>"
        else:
            pos = "0% 50%" if pg["half"] == "left" else "100% 50%"
            body = f"<div class='blur spreadblur' data-bg='{r['n']}' style='background-position:{pos}'></div>"
            body += tile(r["n"], r["x"] - shift, r["y"], r["w"], r["h"])
            body += "<div class='kindtag'>Double-page spread · blurred fill</div>"
            kind += " " + ink(r["n"], "l" if pg["half"] == "left" else "r")
    elif kind == "map":
        body = "<img class='mapimg' src='data:image/jpeg;base64,MAPIMG' alt='Route map'><div class='kindtag'>Route map · full page</div>"
    elif kind == "opening":
        body = (f"<div class='textpage opening he'><b>{escape(OPENING_TITLE_HE)}</b>{OPENING_SPAN}"
                f"<i>{escape(OPENING_SIGN_HE)}</i></div><div class='kindtag'>Opening words · editable text page</div>")
    elif kind in ("text", "closing"):
        note = globals().get("CLOSING_TEXT_HE") or ("Closing page: a few words + QR code to the trip videos" if kind == "closing" else "Short text page (a few words, or leave for notes)")
        body = f"<div class='textpage'>{escape(note)}</div>"
    else:
        body = "".join(tile(r["n"], r["x"] - shift, r["y"], r["w"], r["h"]) for r in pg["rects"])
        if kind == "feature":
            body += f"<div class='kindtag'>Big photo · room for text in {escape(str(COMPANY))}</div>"
        if pg.get("merged") and kind != "intro":
            body += "<div class='kindtag'>Lay-flat spread</div>" if pg["shift"] == 0 else ""
        if kind == "intro" and pg.get("shift") and INTRO_TEXT_BOX:
            body += f"<div class='introtext he'><b>{escape(INTRO_TITLE_HE)}</b>{escape(INTRO_TEXT_HE)}</div>"
        th = TEXT_HALF.get(pg["sec"]) if pg.get("textbox") else None
        if th and (th.get("title") or th.get("text")):  # empty = space left for handwriting
            body += (f"<div class='introtext he' style='left:{pct(1.0, PW)};top:{pct(2.4, PH_CM)};width:{pct(PW - 16.4, PW)};height:{pct(18.6, PH_CM)}'>"
                     f"<b>{escape(th['title'])}</b>{escape(th['text'])}</div>")
    for idx, q in enumerate(QR_CODES):  # QR code overlays (scan to open the linked video / album)
        if q["page"] == no:
            q_title = resolve_qr_title(q)
            vn = q.get("video_n")
            vn_attr = f" data-video-n='{vn}'" if vn is not None else ""
            qx = float(q.get("x", 1.0))
            qy = float(q.get("y", EFF_QR_DEFAULT_Y))
            qs = float(q.get("s", EFF_QR_DEFAULT_SIZE))
            side_cls = " qr-left" if (qx + qs / 2 > PW * 0.55) else ""
            lbl = f"<span class='qr-label he' dir='auto'>{escape(q_title)}</span>" if q_title else ""
            qr_url = escape(QR_URL_MAP.get(idx) or q.get("url", ""))
            q_note = q.get("note") or q_title
            body += (f"<div class='qr-wrap{side_cls}' data-qr-idx='{idx}'{vn_attr} data-init-title='{escape(q_title)}' data-url='{qr_url}' "
                     f"style='left:{pct(qx, PW)};top:{pct(qy, PH_CM)};width:{pct(qs, PW)}'>"
                     f"<img class='qr' title='QR · {escape(q_note)}' data-url='{qr_url}' src='data:image/jpeg;base64,{img_b64(q['file'], 900, 95)}'>"
                     f"{lbl}</div>")
    if bg and not white_bg and kind not in ("hero", "title", "spread"):
        body = wide_blur + body
        kind += " onblur " + ink(bg, side)
    tex = globals().get("BG_TEXTURES", {}).get(no // 2)  # sharp texture photo running across this whole open spread
    if tex:
        soft = globals().get("BG_TEXTURE_SOFTEN", 0.18)
        body = f"<div class='texbg' data-bg='tex{no // 2}' style='--soft:{soft}'></div>" + (body.replace(wide_blur, "", 1) if wide_blur else body)
        kind = " ".join(c for c in kind.split() if not c.startswith("ink-") and c != "onblur") + " onblur " + ink(tex, side)
    return pcol(f"<div class='page {kind} {side}' data-page='{no + OFF}'>{head}{body}</div>", no + OFF)


# openings in right-to-left order: [inside cover | page 1], then (2 right, 3 left) ... [100 | inside back cover]
openings: list[tuple[Any, Any]] = [(None, PAGES[0])]
for k in range(1, n_pages // 2):
    openings.append((PAGES[2 * k - 1], PAGES[2 * k]))
openings.append((PAGES[-1], None))
def shared_blur(right: Any, left: Any) -> int | None:
    """If one page of the open spread is a full-page photo, its blur runs across the facing page too (when PAGE_BG_WHITE is False)."""
    if EFF_PAGE_BG_WHITE:
        return None
    if not right or not left:
        return None
    for a, b in ((right, left), (left, right)):
        if a["kind"] == "hero" and b["kind"] in ("photos", "text", "closing"):
            return a["photos"][0]
    return None


spread_html = "".join(
    f"<div class='opening'><div class='pages'>{page_html(r, 'r', shared_blur(r, l))}{page_html(l, 'l', shared_blur(r, l))}</div></div>"
    for r, l in openings).replace("MAPIMG", map_img)

route, seen = [], []
for pg in PAGES:
    for s in pg.get("secs", []):
        if s not in seen and any(p["sec"] == s for p in photos):
            seen.append(s)
            route.append((s, pg["no"] + OFF))
sec_rows = []
for s, first_page in route:
    ph = [p for p in photos if p["sec"] == s]
    k = [p for p in ph if p["keep"]]
    nums = [p["n"] for p in ph]
    sec_rows.append(
        f"<tr><td class='he'>{escape(SEC[s]['he'])}</td><td class='muted'>{escape(SEC[s]['en'])}</td>"
        f"<td>{local_date(ph[0]['n'])}</td><td>{first_page}</td><td>{len(ph)}</td><td>{len(k)}</td>"
        f"<td class='muted'>{min(nums)}–{max(nums)}</td></tr>")

theme_html = []
for i, (key, he, en, tag, why, fs) in enumerate(globals().get("THEMES", [])):
    pics = "".join(f"<img src='data:image/jpeg;base64,{theme_imgs[f]}' alt='{escape(en)} sample'>" for f in fs if f in theme_imgs)
    theme_html.append(
        f"<div class='theme {'top' if i == 0 else ''}'><div class='thead'><span class='rank'>{i + 1}</span>"
        f"<div><div class='he big'>{escape(he)}</div><div class='muted'>{escape(en)}</div></div><span class='tag'>{escape(tag)}</span></div>"
        f"<p>{escape(why)}</p><div class='tpics'>{pics}</div></div>")

out_reasons: dict[str, int] = {}
for p in out:
    r = p["out_reason"].lower()
    key = ("Cut to fit the page limit" if p.get("space_cut") else
           "Near-duplicate / similar shot" if any(w in r for w in ["duplicate", "similar", "better", "burst", "copy", "same"]) else
           "Blurry / soft" if any(w in r for w in ["blur", "soft", "shake", "motion"]) else
           "Too dark / exposure" if any(w in r for w in ["dark", "exposed", "exposure", "backlit", "bright"]) else
           "Low value / mundane" if any(w in r for w in ["mundane", "weak", "low", "filler", "generic", "repetitive", "plain"]) else
           "Document / screenshot / other")
    out_reasons[key] = out_reasons.get(key, 0) + 1
reason_rows = "".join(f"<tr><td>{escape(k)}</td><td>{v}</td></tr>" for k, v in sorted(out_reasons.items(), key=lambda x: -x[1]))
fills = [pg["fill"] for pg in PAGES if "fill" in pg]
avg_fill_pct = (sum(fills) / len(fills) * 100) if fills else 0.0
km = json.load(open("map/route_stats.json"))["km"] if os.path.exists("map/route_stats.json") else 0
km_actual = (ROUTE_MILES_ACTUAL * 1.609344) if globals().get("ROUTE_MILES_ACTUAL") else None

CSS = open("plan.css").read() + "\n" + sym_css()
JS = open("plan.js").read()

# Page list for Move-to-page, Whole-page swap, and Video QR page assignment selectors
page_list = []
for _pg in PAGES:
    _sec_id = _pg.get("sec", "")
    _sec_lbl = SEC.get(_sec_id, {}).get("he" if LANG == "he" else "en", "") if _sec_id else ""
    page_list.append({
        "no": _pg["no"] + OFF,
        "planNo": _pg["no"],
        "kind": _pg["kind"],
        "sec": _sec_id,
        "label": _sec_lbl,
    })

# Cover & Spine Live Studio (Picabook flat wrap: Front left · Spine center · Back right)
_spine_default = (str(globals().get("SPINE_TEXT_HE", "") or "").strip()
                  or " · ".join(x for x in (str(COVER_TITLE_HE or "").strip(), str(COVER_SUB_HE or "").strip()) if x))
_spine_size_pt = int(globals().get("SPINE_SIZE_PT", 12) or 12)
_spine_color = str(globals().get("SPINE_COLOR", "#1F2328") or "#1F2328")
_cover_bg = str(globals().get("COVER_BG_COLOR", "#FFFFFF") or "#FFFFFF")
_cover_title_color = str(globals().get("COVER_TITLE_COLOR", "#FFFFFF") or "#FFFFFF")
_cover_img_src = ""
if globals().get("COVER_IMAGE") and os.path.exists(str(globals().get("COVER_IMAGE") or "")):
    _cover_img_src = str(globals().get("COVER_IMAGE"))
elif COVER and os.path.exists(f"thumbs/{COVER:03d}.jpg"):
    _cover_img_src = f"thumbs/{COVER:03d}.jpg"
_back_img_src = ""
if globals().get("BACK_COVER_IMAGE") and os.path.exists(str(globals().get("BACK_COVER_IMAGE") or "")):
    _back_img_src = str(globals().get("BACK_COVER_IMAGE"))

cover_defaults = {
    "cover_title_he": str(COVER_TITLE_HE or "").strip(),
    "cover_sub_he": str(COVER_SUB_HE or "").strip(),
    "spine_text_he": _spine_default,
    "spine_size_pt": _spine_size_pt,
    "spine_color": _spine_color,
    "cover_bg_color": _cover_bg,
    "cover_title_color": _cover_title_color,
    "has_front_img": bool(_cover_img_src),
    "has_back_img": bool(_back_img_src),
}

cover_html = ""
if COVER_ONLY or _cover_img_src or COVER_TITLE_HE or _spine_default:
    _front_img_tag = f"<img src='data:image/jpeg;base64,{img_b64(_cover_img_src, 900)}' alt='front cover'>" if _cover_img_src else ""
    _back_img_tag = f"<img src='data:image/jpeg;base64,{img_b64(_back_img_src, 900)}' alt='back cover'>" if _back_img_src else ""
    _cov_title_vis = "" if (COVER_TITLE_HE or COVER_SUB_HE) else " style='display:none'"
    _is_he = LANG == "he"
    _studio_title = "סטודיו כריכה ושדרה (תצוגה חיה — פריסת Picabook)" if _is_he else "Cover & Spine Live Studio (Picabook flat wrap)"
    _spine_swatches = "".join(
        f"<button type='button' class='cswatch' data-target='cov-spine-color' data-color='{c}' style='background:{c}' title='{c}'></button>"
        for c in ("#1F2328", "#FFFFFF", "#D4AF37", "#173F35", "#6B7B3A", "#1E3A8A")
    )
    _bg_swatches = "".join(
        f"<button type='button' class='cswatch' data-target='cov-bg-color' data-color='{c}' style='background:{c}' title='{c}'></button>"
        for c in ("#FFFFFF", "#F6F4EF", "#E8DFD1", "#173F35", "#1E293B", "#0F172A")
    )
    cover_html = (
        f"<div class='card coverprev' id='cover-studio'>"
        f"  <div class='cover-studio-head'>"
        f"    <h3>{escape(_studio_title)}</h3>"
        f"    <button type='button' id='cover-reset' class='cover-reset-btn' style='display:none'>{'↩ איפוס כריכה' if _is_he else '↩ Reset cover'}</button>"
        f"  </div>"
        f"  <div class='cover-wrap' id='cover-wrap' dir='ltr' style='background:{escape(_cover_bg)}'>"
        f"    <div class='cover-panel cover-front' id='cover-front-panel' style='background:{escape(_cover_bg)}'>"
        f"      {_front_img_tag}"
        f"      <div class='covertitle he' id='cover-front-title' style='color:{escape(_cover_title_color)}'{_cov_title_vis}>"
        f"        <span id='cover-title-text'>{escape(COVER_TITLE_HE)}</span>"
        f"        <small id='cover-sub-text'>{escape(COVER_SUB_HE)}</small>"
        f"      </div>"
        f"      <span class='cover-side-lbl'>{'כריכה קידמית · Front' if _is_he else 'Front Cover (Left)'}</span>"
        f"    </div>"
        f"    <div class='cover-spine' id='cover-spine' style='background:{escape(_cover_bg)}' title='{'שדרה · Spine' if _is_he else 'Spine'}'>"
        f"      <span class='spine-text he' id='cover-spine-text' style='color:{escape(_spine_color)};font-size:{_spine_size_pt}px'>{escape(_spine_default)}</span>"
        f"    </div>"
        f"    <div class='cover-panel cover-back' id='cover-back-panel' style='background:{escape(_cover_bg)}'>"
        f"      {_back_img_tag}"
        f"      <div class='cover-barcode' title='Be&apos;eri / Picabook barcode zone'></div>"
        f"      <span class='cover-side-lbl'>{'כריכה אחורית · Back' if _is_he else 'Back Cover (Right)'}</span>"
        f"    </div>"
        f"  </div>"
        f"  <div class='cover-controls' dir='{'rtl' if _is_he else 'ltr'}'>"
        f"    <div class='cover-field'><label for='cov-title-in'>{'כותרת כריכה קידמית (COVER_TITLE_HE)' if _is_he else 'Front cover title (COVER_TITLE_HE)'}</label>"
        f"      <input type='text' id='cov-title-in' dir='auto' value='{escape(COVER_TITLE_HE)}' placeholder='{'כותרת ראשית (ריק = ללא טקסט)' if _is_he else 'Main title (blank = none)'}'></div>"
        f"    <div class='cover-field'><label for='cov-sub-in'>{'כותרת משנה (COVER_SUB_HE)' if _is_he else 'Front cover subtitle (COVER_SUB_HE)'}</label>"
        f"      <input type='text' id='cov-sub-in' dir='auto' value='{escape(COVER_SUB_HE)}' placeholder='{'תאריכים / תת-כותרת' if _is_he else 'Dates / subtitle'}'></div>"
        f"    <div class='cover-field'><label for='cov-spine-in'>{'טקסט שדרה (SPINE_TEXT_HE)' if _is_he else 'Spine text (SPINE_TEXT_HE)'}</label>"
        f"      <input type='text' id='cov-spine-in' dir='auto' value='{escape(_spine_default)}' placeholder='{'טקסט שדרה...' if _is_he else 'Spine text...'}'></div>"
        f"    <div class='cover-field'><label for='cov-spine-size'><span>{'גודל גופן שדרה (SPINE_SIZE_PT)' if _is_he else 'Spine font size (SPINE_SIZE_PT)'}</span><b id='cov-spine-size-val'>{_spine_size_pt} pt</b></label>"
        f"      <input type='range' id='cov-spine-size' min='8' max='24' step='1' value='{_spine_size_pt}'></div>"
        f"    <div class='cover-field'><label for='cov-spine-color'>{'צבע טקסט שדרה (SPINE_COLOR)' if _is_he else 'Spine text color (SPINE_COLOR)'}</label>"
        f"      <div class='cover-color-row'><input type='color' id='cov-spine-color' value='{escape(_spine_color)}'>{_spine_swatches}</div></div>"
        f"    <div class='cover-field'><label for='cov-bg-color'>{'צבע רקע כריכה ושדרה (COVER_BG_COLOR)' if _is_he else 'Cover & spine background (COVER_BG_COLOR)'}</label>"
        f"      <div class='cover-color-row'><input type='color' id='cov-bg-color' value='{escape(_cover_bg)}'>{_bg_swatches}</div></div>"
        f"  </div>"
        f"  <p class='muted' style='margin:10px 0 0'>{escape(str(globals().get('COVER_NOTE', 'The cover photo fills the front cover; in Picabook the title and spine stay editable native text boxes.')))}</p>"
        f"</div>"
    )

qr_sheet_rel = _V_PATHS["rel_to_root"] + "ready/qr-test-sheet.html"
has_qr_sheet = os.path.exists("ready/qr-test-sheet.html") or bool(QR_CODES)
qr_sheet_btn_html = (
    f'<a class="btn btn-qr-sheet" href="{escape(qr_sheet_rel)}" target="_blank">📱 {"גיליון בדיקת QR 1:1" if LANG == "he" else "1:1 QR Scan-Test"}</a>'
    if has_qr_sheet else ""
)

trip_plan_url = globals().get("TRIP_PLAN_URL", "")
trip_plan_qr = globals().get("TRIP_PLAN_QR", "")
trip_plan_title = globals().get("TRIP_PLAN_TITLE", "תוכנית הטיול המלאה" if LANG == "he" else "Full Trip Plan")
trip_plan_desc = globals().get("TRIP_PLAN_DESC", "התוכנית המפורטת מקושרת באמצעות קוד QR באלבום, וזמינה לצפייה ישירה או הדפסה." if LANG == "he" else "Detailed itinerary linked via QR code in the album, available to view or print.")
trip_plan_html = ""
if trip_plan_url and trip_plan_qr and os.path.exists(trip_plan_qr):
    trip_plan_qr_b64 = img_b64(trip_plan_qr, 400, 95)
    btn_text = "פתח תוכנית טיול ב-Drive ↗" if ("drive.google.com" in trip_plan_url and LANG == "he") else ("פתח תוכנית טיול ↗" if LANG == "he" else "Open Trip Plan ↗")
    trip_plan_html = (
        f"<div class='card trip-plan-banner' style='display:flex;align-items:center;justify-content:space-between;gap:20px;background:linear-gradient(135deg,#173f35 0%,#0f2923 100%);color:#fff;border-radius:10px;padding:16px 22px;margin:18px 0;box-shadow:0 4px 14px rgba(0,0,0,0.15)'>"
        f"  <div style='display:flex;align-items:center;gap:18px'>"
        f"    <div style='background:#fff;padding:6px;border-radius:8px;line-height:0;flex-shrink:0'>"
        f"      <img src='data:image/jpeg;base64,{trip_plan_qr_b64}' style='width:74px;height:74px;display:block' alt='Trip Plan QR'>"
        f"    </div>"
        f"    <div dir='{'rtl' if LANG == 'he' else 'ltr'}' style='text-align:{'right' if LANG == 'he' else 'left'}'>"
        f"      <div style='font-size:18px;font-weight:800;color:#ffd400'>{escape(trip_plan_title)}</div>"
        f"      <div style='font-size:13.5px;color:#e2e8f0;margin-top:4px'>{escape(trip_plan_desc)}</div>"
        f"    </div>"
        f"  </div>"
        f"  <div style='display:flex;gap:10px;align-items:center;flex-shrink:0'>"
        f"    <a href='{trip_plan_url}' target='_blank' style='background:#ffd400;color:#000;font-weight:700;padding:10px 18px;border-radius:6px;text-decoration:none;font-size:13.5px;box-shadow:0 2px 6px rgba(0,0,0,0.2)'>{btn_text}</a>"
        f"  </div>"
        f"</div>"
    )

facts_html = (f"<div class='card facts' dir='{'rtl' if LANG == 'he' else 'ltr'}' lang='{LANG}'><h3>{'עובדות מהטיול' if LANG == 'he' else 'Trip facts'} <small dir='ltr'>· from your trip documents"
              " – use them for captions or the closing page</small></h3><ol>"
              + "".join(f"<li>{escape(t)}<span class='src'>{escape(src)}</span></li>" for t, src in TRIP_FACTS)
              + "</ol></div>") if TRIP_FACTS else ""

if LANG == "he":
    vid_h2 = f"גלריית סרטונים — כל {len(video_list)} הסרטונים מהטיול"
    vid_sub = "כל הסרטונים שצולמו בטיול: אלו ששולבו באלבום (עם קוד QR) ואלו שמחוץ לאלבום. לחצו על סרטון לצפייה בסטוריבורד, שייכו/העבירו לעמוד הרצוי, הגדירו או אשרו בקליק כותרת מוצעת ליד ה-QR, או סמנו בכוכב (★) / בסימן שאלה (?)."
    vf_all = f"כל הסרטונים ({len(video_list)})"
    vf_in = f"באלבום (קוד QR) ({len(in_album_vids)})"
    vf_out = f"מחוץ לאלבום ({len(out_album_vids)})"
    vf_lively = f"🔥 הכי חיים ({n_lively_vids})"
    vf_gp_star = f"★ מועדפי גוגל ({n_gp_star_vids})"
    vf_star = "★ שסימנתי" if n_gp_star_vids else "★ מועדפים"
    vf_q = "? שאלות"
    vf_marked = "הסימונים שלי"
    vf_search = "חיפוש סרטון (#, מקום, תמלול, כותרת)"
    vsort_lbl = "מיון: הכי חיים 🔥"
    jump_vids = "גלריית סרטונים 🎬 ↓"
else:
    vid_h2 = f"Videos Gallery — All {len(video_list)} trip videos"
    vid_sub = "All videos taken on the trip: featured with QR codes or outside the album. Click to inspect the multi-frame storyboard & audio score, assign/move a video QR to any page, apply a suggested QR title in 1 click, or mark with ★ / ?."
    vf_all = f"All videos ({len(video_list)})"
    vf_in = f"In album (QR) ({len(in_album_vids)})"
    vf_out = f"Outside album ({len(out_album_vids)})"
    vf_lively = f"🔥 Lively picks ({n_lively_vids})"
    vf_gp_star = f"★ GP Starred ({n_gp_star_vids})"
    vf_star = "★ My stars" if n_gp_star_vids else "★ Starred"
    vf_q = "? Questions"
    vf_marked = "My marks"
    vf_search = "Search video (#, place, transcript, title)"
    vsort_lbl = "Sort: Liveliness 🔥"
    jump_vids = "Videos index 🎬 ↓"

video_section_html = f"""
<div class="video-section" id="videos">
  <h2>{escape(vid_h2)}</h2>
  <div class="muted">{escape(vid_sub)}</div>
  <div class="toolbar vtoolbar">
    <button class="vf on" data-vf="all">{vf_all}</button>
    <button class="vf" data-vf="in_album">{vf_in}</button>
    <button class="vf" data-vf="not_in_album">{vf_out}</button>
    {f'<button class="vf" data-vf="lively">{vf_lively}</button>' if n_lively_vids else ''}
    {f'<button class="vf" data-vf="gp_star">{vf_gp_star}</button>' if n_gp_star_vids else ''}
    <button class="vf" data-vf="star">{vf_star}</button>
    <button class="vf" data-vf="question">{vf_q}</button>
    <button class="vf" data-vf="marked">{vf_marked}</button>
    {f'<button type="button" id="vsort" class="vsort on" data-sort="liveliness">{vsort_lbl}</button>' if n_analyzed_vids else ''}
    <input type="search" id="vq" placeholder="{escape(vf_search)}">
  </div>
  <div class="vgrid" id="vgrid"></div>
</div>
""" if video_list else ""

videolb_html = f"""
<!-- Fullscreen / Modal Video Viewer -->
<div class="videolb" id="videolb">
  <div class="videolb-card" dir="{'rtl' if LANG == 'he' else 'ltr'}">
    <button type="button" class="videolb-close" id="videolb-close" title="סגור (Esc)">✕</button>
    <div class="videolb-preview" id="videolb-preview">
      <img id="videolb-img" src="" alt="Video thumbnail">
      <div class="videolb-play-badge" id="videolb-play-badge">▶</div>
      <span class="videolb-dur-pill" id="videolb-dur-pill"></span>
    </div>
    <div class="videolb-strip-wrap" id="videolb-strip-wrap" style="display:none">
      <div class="videolb-strip-lbl">{'סטוריבורד (6 פריימים + גל שמע):' if LANG == 'he' else 'Multi-frame storyboard (6 frames + audio waveform):'}</div>
      <img id="videolb-strip" class="videolb-strip" src="" alt="Video multi-frame storyboard">
    </div>
    <div class="videolb-meta">
      <div class="videolb-title-row">
        <span class="videolb-num" id="videolb-num">#---</span>
        <span class="videolb-status" id="videolb-status"></span>
        <span class="videolb-gpstar" id="videolb-gpstar" style="display:none"></span>
        <span class="videolb-live-pill" id="videolb-live-pill" style="display:none"></span>
      </div>
      <div class="videolb-place" id="videolb-place"></div>
      <div class="videolb-scene" id="videolb-scene"></div>
      <div class="videolb-details" id="videolb-details"></div>
      <div class="videolb-tags" id="videolb-tags" style="display:none"></div>
      <div class="videolb-transcript" id="videolb-transcript" style="display:none"></div>
    </div>
    <div class="videolb-title-edit">
      <label for="videolb-qr-title">{'כותרת שתופיע ליד קוד ה-QR:' if LANG == 'he' else 'Title to appear next to QR code:'}</label>
      <input type="text" id="videolb-qr-title" dir="auto" placeholder="{'הקלד כותרת קצרה לסרטון (ליד ה-QR)...' if LANG == 'he' else 'Enter a short title to print next to the QR...'}">
      <button type="button" class="vc-sug-chip" id="videolb-sug-chip" style="display:none"></button>
    </div>
    <div class="videolb-page-edit">
      <label for="videolb-qr-page">{'מיקום קוד ה-QR באלבום (עמוד יעד):' if LANG == 'he' else 'QR code target page in album:'}</label>
      <div class="videolb-page-row">
        <select id="videolb-qr-page"></select>
        <button type="button" class="vc-qr-rm-btn" id="videolb-remove-qr" style="display:none">{'✕ הסר QR מהאלבום' if LANG == 'he' else '✕ Remove QR'}</button>
      </div>
    </div>
    <div class="videolb-actions">
      <a class="videolb-open-btn" id="videolb-open-btn" target="_blank" rel="noopener noreferrer">
        <span class="videolb-icon">▶</span>
        <span class="videolb-text">{'צפה בסרטון ב-Google Photos ↗' if LANG == 'he' else 'Watch video on Google Photos ↗'}</span>
      </a>
      <div class="videolb-mark-btns" id="videolb-mark-btns">
        <button type="button" class="videolb-btn star" id="vlb-btn-star">{'★ סמן כמועדף' if LANG == 'he' else '★ Star favorite'}</button>
        <button type="button" class="videolb-btn question" id="vlb-btn-q">{'? הוסף שאלה / הערה' if LANG == 'he' else '? Add question / note'}</button>
      </div>
    </div>
  </div>
</div>
""" if video_list else ""

if LANG == "he":
    guide_note = """<div class="note" dir="rtl" style="text-align:right"><b>איך לסמן ולערוך ישירות בתוכנית האלבום:</b>
<ul style="margin:6px 0 0;padding-inline-start:20px;line-height:1.6">
<li><b>עריכה חזותית בדף (במעבר עכבר או בגרירה):</b> העבירו עכבר מעל תמונה לחשיפת כפתורי <b>✕</b> (החלפה חכמה מאותו יום/מקום או הסרה), <b>?</b> (שאלה), <b>↪</b> (העברה לעמוד אחר — או גררו את התמונה ישירות לעמוד היעד!), <b>⬆</b> (הגדל), <b>🖼</b> (עמוד שלם), <b>✂</b> (חיתוך ידני אינטראקטיבי על <i>כל</i> תמונה) ו-<b>🔍</b> (הגדלה מלאה).</li>
<li><b>מיקום בתוך העמוד והחלפת עמודים שלמים:</b> לחצו על תמונה כדי לבחור עמוד יעד, מיקום RTL (<b>ימין / מרכז / שמאל</b>), הדגשה (<b>⬆ גדול יותר / ⬇ קטן יותר / 🖼 עמוד שלם</b>), או להחליף מקומות (Swap). מתחת לכל מספר עמוד לחצו <b>⇄ החלף עמוד</b> להחלפת שני עמודים שלמים ב-2 קליקים.</li>
<li><b>חיתוך אינטראקטיבי בגרירה (✂):</b> פתחו את חלון החיתוך (דרך תווית <b>✂ הצעת חיתוך</b> או כפתור <b>✂</b> על כל תמונה) וגררו את הידיות של המסגרת הצהובה לקבלת תצוגת אחרי חיה ומדויקת — תמיד באישור שלכם בלבד.</li>
<li><b>מועדפי Google Photos (★) ורצפי צילומים (⧉):</b> תמונות מועדפות מסומנות בזהב <b>★</b>, ותמונות מרצף צילומים מציעות כפתור <b>⧉ +N</b> להחלפה בקליק אחד (וגם מקודמות בראש חלון ההחלפה החכמה).</li>
<li><b>סרטונים, שיוך QR לעמוד וכריכה חיה:</b> בגלריית הסרטונים למטה (ממוינת לפי <b>הכי חיים 🔥</b> עם סטוריבורד של 6 פריימים וכותרות מוצעות בקליק) או בחלון ה-QR ניתן לשייך/להעביר/להסיר קוד QR מכל עמוד ולערוך כותרות. למעלה מחכה <b>סטודיו כריכה ושדרה</b> חי וגיליון <b>בדיקת סריקת QR בקנה מידה 1:1</b>.</li>
</ul>
התמונות מוצגות בגרסה המשופרת (<b>After tuning</b>). כאשר פועל <code>serve_plan.py</code>, כל הסימונים נשמרים אוטומטית לקובץ <code>marks.json</code> בדיסק (וניתנים גם להעתקה דרך <b>Copy my marks</b>).
</div>"""
else:
    guide_note = """<div class="note"><b>How to edit and mark directly inside the album plan:</b>
<ul style="margin:6px 0 0;padding-inline-start:20px;line-height:1.6">
<li><b>Visual page &amp; photo editing (hover or drag):</b> Hover over any photo for Smart Replace (<b>✕</b> — opens candidates from the same day &amp; place, same-burst &amp; ★ starred first), Question (<b>?</b>), Move page (<b>↪</b> — or drag-and-drop onto another page!), Bigger (<b>⬆</b>), Full Page (<b>🖼</b>), Interactive Crop (<b>✂</b> on <i>any</i> photo), and Zoom (<b>🔍</b>).</li>
<li><b>Within-page position &amp; whole-page swaps:</b> Click a photo to pick target page, RTL position (<b>Right / Center / Left</b>), prominence (<b>⬆ Bigger / ⬇ Smaller / 🖼 Full Page</b>), or page Swap. Under any page number, click <b>⇄ Swap page</b> twice to swap two whole pages.</li>
<li><b>Draggable interactive crop (✂):</b> Click a <b>✂ Suggested crop</b> chip or <b>✂ Crop</b> on any photo to drag corners/edges of the yellow frame with live pixel &amp; aspect preview (strictly opt-in until you click Approve).</li>
<li><b>Google Photos Starred (★) &amp; 1-Click Bursts (⧉):</b> Starred favorites show gold <b>★</b> badges; burst shots offer <b>⧉ +N</b> 1-click live switching.</li>
<li><b>Video liveliness, QR page assignment &amp; Cover Studio:</b> Sort videos by <b>Liveliness 🔥</b> with 6-frame storyboards &amp; 1-click title chips, assign/move/remove any video QR page right from the Video Gallery, Video Modal, or enlarged QR modal; customize front cover &amp; spine live above, and print the <b>1:1 QR Scan-Test</b> sheet.</li>
</ul>
Photos default to <b>After tuning</b>. When served via <code>serve_plan.py</code>, marks auto-save directly to <code>marks.json</code> on disk (and <b>Copy my marks</b> always exports the structured summary).
</div>"""

n_gp_starred_idx = sum(1 for p in photos if p["n"] in gp_starred_set)
gp_star_kpi_html = (
    f'<div class="card kpi gpstar"><b>★ {n_gp_starred}</b><span>{"מועדפי Google Photos" if LANG == "he" else "Google Photos starred"} · {n_gp_starred_kept} {"באלבום" if LANG == "he" else "kept"}</span></div>'
    if n_gp_starred else ""
)
idx_gp_star_btn = (
    f'<button class="f" data-f="gp_star">★ {"מועדפי גוגל" if LANG == "he" else "GP Starred"} ({n_gp_starred_idx})</button>'
    if n_gp_starred_idx else ""
)
idx_burst_btn = (
    f'<button class="f" data-f="burst">⧉ {"רצפי צילום" if LANG == "he" else "Bursts"} ({n_burst_clusters})</button>'
    if n_burst_clusters else ""
)
idx_my_star_lbl = ("★ שסימנתי" if LANG == "he" else "★ My stars") if n_gp_starred_idx else "★ Starred"

has_map_page = any(pg["kind"] == "map" for pg in PAGES)
map_page_no = next((pg["no"] + OFF for pg in PAGES if pg["kind"] == "map"), None)
map_section_html = (
    f"<h2>Route map · page {map_page_no}</h2>\n"
    f"<div class='card'>\n"
    f"<img class='mapfull' src='data:image/jpeg;base64,{map_img}' alt='Route map of the trip'>\n"
    f"<p class='muted'>Built from your photos' own locations, 3 photos per place. The route follows real roads between stops: about {km:,.0f} km ({km / 1.609:,.0f} miles) stop to stop"
    + (f"; the map shows the real total from the RV bill, about {km_actual:,.0f} km ({km_actual / 1.609344:,.0f} miles), because the line misses driving inside the parks" if km_actual else "")
    + f". {globals().get('MAP_NOTE', '')} Print file: <code>map/route_map.png</code> ({PW:g}×{PH_CM:g} cm at 300 dpi), ready to drop in as a full-page photo.</p>\n"
    f"</div>"
) if (has_map_page and map_img) else ""

# Phase 2 Section 5: People / Family Balance Card (+ optional face_report.json backlit/burst alerts)
def _build_people_balance_html() -> str:
    kept_stills = [p for p in keep if not p.get("is_video")]
    if not kept_stills:
        return ""
    total_k = len(kept_stills)
    cat_defs = [
        ("family group", "קבוצה משפחתית" if LANG == "he" else "Family group", "#15803d"),
        ("some family", "חלק מהמשפחה" if LANG == "he" else "Some family", "#2563eb"),
        ("one person", "אדם אחד" if LANG == "he" else "One person", "#d97706"),
        ("none", "נוף / ללא אנשים" if LANG == "he" else "Scenery / none", "#64748b"),
    ]
    cat_counts = {k: 0 for k, _, _ in cat_defs}
    for p in kept_stills:
        raw_p = str(p.get("people") or "none").strip().lower()
        if raw_p in cat_counts:
            cat_counts[raw_p] += 1
        elif "group" in raw_p or "all" in raw_p:
            cat_counts["family group"] += 1
        elif "some" in raw_p or "couple" in raw_p or "kids" in raw_p:
            cat_counts["some family"] += 1
        elif "one" in raw_p or "solo" in raw_p or "portrait" in raw_p:
            cat_counts["one person"] += 1
        else:
            cat_counts["none"] += 1

    bar_segs = "".join(
        f"<span class='pbal-seg' style='width:{cat_counts[k] / total_k * 100:.1f}%;background:{col}' title='{escape(lbl)}: {cat_counts[k]} ({cat_counts[k] / total_k * 100:.0f}%)'></span>"
        for k, lbl, col in cat_defs if cat_counts[k] > 0
    )
    legend_items = "".join(
        f"<span class='pbal-leg'><i style='background:{col}'></i><b>{cat_counts[k]}</b> {escape(lbl)} <small>({cat_counts[k] / total_k * 100:.0f}%)</small></span>"
        for k, lbl, col in cat_defs
    )

    # Named / role-based family member counts from scene notes
    cfg_members = globals().get("FAMILY_MEMBERS") or {}
    if isinstance(cfg_members, dict) and cfg_members:
        member_specs = [(str(label), [str(k).lower() for k in (kws or [])]) for label, kws in cfg_members.items()]
    else:
        member_specs = [
            ("אבא" if LANG == "he" else "Dad", ["dad", "father", "אבא"]),
            ("אמא" if LANG == "he" else "Mom", ["mom", "mum", "mother", "wife", "אמא"]),
            ("ילדים" if LANG == "he" else "Kids", ["kids", "children", "child", "boys", "girls", "son", "daughter", "ילד", "ילדים", "ילדה", "בנים", "בנות"]),
        ]

    member_counts: list[tuple[str, int]] = []
    for label, kws in member_specs:
        pats = [re.compile(rf"(?<!\w){re.escape(kw)}(?!\w)", re.IGNORECASE) for kw in kws if kw]
        cnt = sum(1 for p in kept_stills if any(pat.search(str(p.get("scene") or "")) for pat in pats))
        if cnt > 0 or (isinstance(cfg_members, dict) and cfg_members):
            member_counts.append((label, cnt))

    # Balance alert if one parent appears in noticeably fewer kept photos than the other
    balance_warn = ""
    dad_lbl = "אבא" if LANG == "he" else "Dad"
    mom_lbl = "אמא" if LANG == "he" else "Mom"
    mc_map = dict(member_counts)
    if not cfg_members and (mc_map.get(dad_lbl, 0) >= 3 or mc_map.get(mom_lbl, 0) >= 3):
        dc, mc = mc_map.get(dad_lbl, 0), mc_map.get(mom_lbl, 0)
        hi, lo = max(dc, mc), min(dc, mc)
        if hi >= 3 and lo <= hi * 0.35:
            less_lbl = dad_lbl if dc < mc else mom_lbl
            more_lbl = mom_lbl if dc < mc else dad_lbl
            balance_warn = (
                f"<div class='pbal-warn'>⚠️ {escape(less_lbl)} מופיע/ה ב-{lo} תמונות בלבד לעומת {escape(more_lbl)} ({hi}) — שווה לבדוק מועמדות נוספות באינדקס כדי לאזן!</div>"
                if LANG == "he"
                else f"<div class='pbal-warn'>⚠️ {escape(less_lbl)} appears in only {lo} kept photo(s) vs {escape(more_lbl)} ({hi}) — check candidate photos in the index to balance!</div>"
            )

    members_html = ""
    if member_counts:
        m_pills = "".join(f"<span class='pbal-mpill'><b>{cnt}</b> {escape(lbl)}</span>" for lbl, cnt in member_counts)
        m_title = "אזכורים לפי בן משפחה בתיאורי התמונות:" if LANG == "he" else "Mentions in kept photo notes:"
        members_html = f"<div class='pbal-members'><span class='muted'>{m_title}</span> {m_pills}</div>"

    # Optional face_report.json backlit / burst-sharpness callout
    face_html = ""
    if os.path.exists("face_report.json"):
        try:
            frep = json.load(open("face_report.json", encoding="utf-8"))
            bl_items = [b for b in (frep.get("backlit") or []) if not b.get("already_tuned")]
            sf_items = list(frep.get("softer_than_burst") or [])
            f_notes: list[str] = []
            if bl_items:
                nums = ", ".join(f"#{b['n']}" for b in bl_items[:10])
                f_notes.append(
                    f"☀️ {'פנים מוצללות (תאורה אחורית) — הוצע חיזוק צללים:' if LANG == 'he' else 'Backlit faces detected (shadow lift suggested):'} <b>{nums}</b>"
                )
            if sf_items:
                pairs = ", ".join(f"#{s['n']} → #{s['better_n']}" for s in sf_items[:8])
                f_notes.append(
                    f"🔍 {'חלופה חדה יותר בפנים באותו רצף:' if LANG == 'he' else 'Sharper face take available in same burst:'} <b>{pairs}</b>"
                )
            if f_notes:
                face_html = "<div class='pbal-faces'>" + " · ".join(f_notes) + "</div>"
        except Exception:
            pass

    title = "איזון משפחתי ותמונות אנשים באלבום" if LANG == "he" else "People & Family Balance in Kept Photos"
    dir_attr = " dir='rtl'" if LANG == "he" else ""
    return (
        f'<div class="card pbal-card" id="people-balance"{dir_attr}>'
        f"<div class='pbal-head'><b>👨‍👩‍👧‍👦 {escape(title)}</b><span class='muted'>{total_k} {'תמונות באלבום' if LANG == 'he' else 'kept photos'}</span></div>"
        f"<div class='pbal-bar'>{bar_segs}</div>"
        f"<div class='pbal-legend'>{legend_items}</div>"
        f"{members_html}{balance_warn}{face_html}"
        f"</div>"
    )


people_balance_html = _build_people_balance_html()

html = f"""<!doctype html>
<html lang="{LANG}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(ALBUM_TAB_TITLE)}</title>
<style>:root{{--page-ar:{PW:g}/{PH_CM:g}}}
{CSS}
.facts ol{{columns:2 380px;column-gap:28px;margin:6px 0 0;padding-inline-start:22px;font-size:15px;line-height:1.5}}
.facts li{{break-inside:avoid;margin:0 0 6px}}
.facts .src{{display:block;direction:ltr;text-align:right;color:var(--muted);font-size:11.5px}}
.textpage.opening{{display:flex;flex-direction:column;gap:8px;justify-content:center;text-align:center;padding:8% 12%;line-height:1.5}}
.textpage.opening b{{font-size:1.4em}} .textpage.opening i{{font-style:normal;color:var(--muted)}}
.facts h3 small{{font-weight:400;color:var(--muted);font-size:13px}}</style>
</head>
<body class="after">
<div class="wrap">
<h1>{escape(ALBUM_TITLE)}</h1>
<div class="muted">{ALBUM_LINE} · book reads <b>right to left</b>, place names in {LANG_NAME}</div>

<div class="kpis">
  <div class="card kpi"><b>{len(photos)}</b><span>Candidates, numbered 1–{len(photos)} by camera time</span></div>
  <div class="card kpi keep"><b>{len(keep)}</b><span>Kept in the album</span></div>
  {gp_star_kpi_html}
  <div class="card kpi out"><b>{len(out) - len(space)}</b><span>Left out for quality / duplicates</span></div>
  <div class="card kpi cut"><b>{len(space)}</b><span>Good but cut to fit the page limit — easy to add back</span></div>
  <div class="card kpi"><b>{n_pages}</b><span>Pages · {n_hero} full-page + {n_spread} double-page spreads{' + route map' if has_map_page else ''}</span></div>
</div>

{people_balance_html}
{facts_html}
{cover_html}
{trip_plan_html}
{guide_note}

<div class="cols">
{PRODUCT_HTML.replace("__ROOM__", str(len(keep) + len(space)))}
<div class="card">
<h3>Layout rules in this version</h3>
<ul class="tight">
<li><b>No cropping.</b> Each frame has the photo's own shape (16:9, 4:3, portrait, panorama). Pages are drawn to scale; average page fill is {avg_fill_pct:.0f}%.</li>
<li><b>In {escape(str(COMPANY))}:</b> {'frames use exact cm coordinates and titles/captions stay editable native text boxes (no boxes behind text).' if _comp_lower == 'picabook' else 'resize each frame to the size shown in the photo&apos;s details (cm), or turn off &quot;fill frame&quot;. Frames are exact, so nothing gets cut.'}</li>
<li><b>Full pages and spreads</b> keep the photo's original ratio{' on a pure white page background' if globals().get('PAGE_BG_WHITE', True) else '. A blurred copy of the same photo fills the rest of the page and continues across the facing page'}.</li>
<li><b>Portraits stay portrait.</b></li>
<li><b>Lay-flat spreads:</b> when both pages show the same place, they're designed as one {2 * PW:g}×{PH_CM:g} cm canvas and photos may cross the middle. When a spread holds two places, each place gets its own area, and the border between them may sit off the fold.</li>
<li><b>Place names in {LANG_NAME}</b>, plain text with no icons or symbols.</li>
<li><b>Margins:</b> to close wide empty margins, a frame may trim at most 5% off one side of a photo. No important detail is lost at that size. Average page fill: {avg_fill_pct:.0f}%.</li>
<li><b>Order:</b> camera time{globals().get('ORDER_NOTE', ', with wrong camera clocks fixed')}. Photos from the same place (drone shots too) are grouped.</li>
<li><b>Big photo every 5–7 pages</b> ({n_hero} full pages, {n_spread} spreads{f', map on page {map_page_no}' if map_page_no else ''}).</li>
<li><b>Tuning:</b> per-photo brightness / contrast / saturation (shown <b>After tuning</b> by default; click <b>Show: After tuning</b> to compare with Before).</li>
</ul>
<table>{reason_rows}</table>
</div>
</div>

{map_section_html}

<h2>{escape(str(globals().get('COMPANY', 'Picabook')))} theme recommendations</h2>
<div class="note">{globals().get('THEME_NOTE', 'Check in the album editor that the theme works with your chosen book and size before you start.')}</div>
{''.join(theme_html)}

<h2>Route & sections</h2>
<div class="card tablewrap"><table>
<tr><th>Place (page title)</th><th>English</th><th>Date</th><th>First page</th><th>Photos</th><th>Kept</th><th>Photo #</th></tr>
{''.join(sec_rows)}
</table></div>

<h2>Page-by-page plan</h2>
<div class="muted">Each row is one open spread as the book reads: <b>right page first</b>, then left. Pages are drawn to scale ({PW:g}×{PH_CM:g} cm). The yellow tag is the photo number.</div>
<div class="toolbar">
  <button id="ba" class="on">Show: After tuning</button>
  <span class="muted">Jump to page</span><input type="search" id="jump" placeholder="e.g. 48">
  {f'<button type="button" id="jump-crop" class="btn-crop-jump">✂ {n_scrops} {"הצעות חיתוך" if LANG == "he" else "suggested crops"}</button>' if n_scrops else ''}
  {qr_sheet_btn_html}
  <a class="btn" href="#index">Photo index ↓</a>
  <a class="btn" href="#videos" style="background:#047857;color:#fff">{jump_vids}</a>
</div>
<div id="spreads">{spread_html}</div>

{new_html}
<h2 id="index">Photo index — all {len(photos)}</h2>
<div class="toolbar">
  <button class="f on" data-f="all">All {len(photos)}</button>
  <button class="f" data-f="keep">Kept {len(keep)}</button>
  {idx_gp_star_btn}
  {idx_burst_btn}
  <button class="f" data-f="out">Out {len(out) - len(space)}</button>
  <button class="f" data-f="cut">Cut for space {len(space)}</button>
  <button class="f" data-f="hero">Full page / spread</button>
  {f'<button class="f" data-f="crop">✂ {"הצעות חיתוך" if LANG == "he" else "Suggested crops"} ({n_scrops})</button>' if n_scrops else ''}
  <button class="f" data-f="star">{idx_my_star_lbl}</button>
  <button class="f" data-f="question">? Questions</button>
  <button class="f" data-f="marked">My marks</button>
  <input type="search" id="q" placeholder="Photo # or word">
</div>
<div class="index" id="grid"></div>
{video_section_html}
</div>

<div class="markbar" id="markbar"><span id="markcount">No marks yet</span><span id="save-status" class="save-status"></span><button id="copy">Copy my marks</button><button id="clear">Clear</button></div>

<!-- Fullscreen High-Res Photo Lightbox -->
<div class="photolb" id="photolb">
  <button type="button" class="photolb-prev" id="photolb-prev" title="הקודם (חץ שמאלה)">‹</button>
  <button type="button" class="photolb-next" id="photolb-next" title="הבא (חץ ימינה)">›</button>
  <div class="photolb-content">
    <button type="button" class="photolb-close" id="photolb-close" title="סגור (Esc)">✕</button>
    <div class="photolb-imgwrap">
      <img id="photolb-img" src="" alt="Photo preview">
      <div class="photolb-spinner" id="photolb-spinner">Loading high-res...</div>
    </div>
    <div class="photolb-caption">
      <div class="photolb-title">
        <span id="photolb-n" style="font-weight:800;font-size:17px;color:#ffd400">#---</span>
        <span id="photolb-tag" class="photolb-tag"></span>
        <span id="photolb-date" style="color:#94a3b8;font-size:13px"></span>
      </div>
      <div class="photolb-desc" id="photolb-desc"></div>
      <div class="photolb-bar">
        <div class="photolb-actions" id="photolb-actions"></div>
        <a id="photolb-gp" class="photolb-link" target="_blank" href="#" style="display:none">Open in Google Photos ↗</a>
      </div>
    </div>
  </div>
</div>

{videolb_html}

<!-- 1-Click Burst Alternatives Switcher Modal -->
<div class="burstlb" id="burstlb">
  <div class="burstlb-card" dir="{'rtl' if LANG == 'he' else 'ltr'}">
    <div class="burstlb-head">
      <div>
        <div class="burstlb-title" id="burstlb-title"></div>
        <div class="burstlb-sub muted" id="burstlb-sub"></div>
      </div>
      <button type="button" class="burstlb-close" id="burstlb-close" title="Close (Esc)">✕</button>
    </div>
    <div class="burstlb-grid" id="burstlb-grid"></div>
    <div class="burstlb-foot">
      <button type="button" class="burstlb-revert" id="burstlb-revert" style="display:none">{'↩ חזור לתמונה המקורית' if LANG == 'he' else '↩ Revert to original'}</button>
      <span class="muted burstlb-hint">{'בחירה בחלופה מעדכנת מיד את התצוגה בדף ומתווספת ל-Copy my marks' if LANG == 'he' else 'Picking an alternative updates the page preview live and exports via Copy my marks'}</span>
      <button type="button" class="burstlb-done" id="burstlb-done">{'סגור' if LANG == 'he' else 'Done'}</button>
    </div>
  </div>
</div>

<!-- Interactive Draggable Crop Before / After Modal -->
<div class="croplb" id="croplb">
  <div class="croplb-card" dir="{'rtl' if LANG == 'he' else 'ltr'}">
    <div class="croplb-head">
      <div>
        <div class="croplb-title" id="croplb-title"></div>
        <div class="croplb-reason" id="croplb-reason"></div>
        <div class="croplb-meta muted" id="croplb-meta"></div>
      </div>
      <div class="croplb-head-acts">
        <button type="button" class="croplb-guide-toggle" id="croplb-guide-toggle">{'הסתר מסגרת' if LANG == 'he' else 'Hide crop frame'}</button>
        <button type="button" class="croplb-close" id="croplb-close" title="Close (Esc)">✕</button>
      </div>
    </div>
    <div class="croplb-cmp">
      <div class="crop-panel">
        <div class="crop-panel-lbl">{'לפני · גררו את המסגרת או הידיות לדיוק החיתוך' if LANG == 'he' else 'Before · Drag box or handles to adjust crop'}</div>
        <div class="crop-canvas-wrap">
          <div class="crop-stage" id="croplb-stage">
            <img id="croplb-before" src="" alt="Before crop" draggable="false">
            <div class="crop-guide" id="croplb-guide">
              <div class="crop-thirds"></div>
              <span class="ch ch-nw" data-h="nw"></span>
              <span class="ch ch-ne" data-h="ne"></span>
              <span class="ch ch-sw" data-h="sw"></span>
              <span class="ch ch-se" data-h="se"></span>
              <span class="ch ch-n" data-h="n"></span>
              <span class="ch ch-s" data-h="s"></span>
              <span class="ch ch-w" data-h="w"></span>
              <span class="ch ch-e" data-h="e"></span>
            </div>
          </div>
        </div>
      </div>
      <div class="crop-panel">
        <div class="crop-panel-lbl crop-after-lbl">{'אחרי · תצוגת חיתוך חיה (אופציונלי)' if LANG == 'he' else 'After · Live crop preview (optional)'}</div>
        <div class="crop-canvas-wrap">
          <canvas class="crop-after-canvas" id="croplb-after-canvas"></canvas>
          <img class="crop-after-img" id="croplb-after" src="" alt="After crop" style="display:none">
        </div>
        <div class="crop-live-coords" id="croplb-coords"></div>
      </div>
    </div>
    <div class="croplb-foot">
      <input type="text" id="croplb-note" dir="auto" placeholder="{'הערה אופציונלית על החיתוך (למשל: להשאיר יותר שמיים למעלה)...' if LANG == 'he' else 'Optional note on crop (e.g. leave more sky on top)...'}">
      <div class="croplb-actions">
        <button type="button" class="croplb-btn approve" id="croplb-approve">{'✓ אשר חיתוך' if LANG == 'he' else '✓ Approve crop'}</button>
        <button type="button" class="croplb-btn decline" id="croplb-decline">{'✕ שמור מקורי (ללא חיתוך)' if LANG == 'he' else '✕ Keep original (no crop)'}</button>
        <button type="button" class="croplb-btn reset-sug" id="croplb-reset-sug" style="display:none">{'↩ איפוס להצעה המקורית' if LANG == 'he' else '↩ Reset to suggested box'}</button>
        <button type="button" class="croplb-btn reset" id="croplb-reset">{'איפוס' if LANG == 'he' else 'Reset'}</button>
      </div>
    </div>
  </div>
</div>

<div class="lb" id="lb"><div class="lbin" id="lbin"></div></div>
<textarea id="copybox" aria-label="Marks to copy"></textarea>
<script>
const STORE_KEY = {json.dumps(STORE_KEY)};
const LANG = {json.dumps(LANG)};
const D = {json.dumps(data, ensure_ascii=False)};
const I = {json.dumps(imgs)};
const CROP_IMGS = {json.dumps(crop_imgs)};
const V_STRIPS = {json.dumps(v_strips)};
const S = {json.dumps(SEC, ensure_ascii=False)};
const V = {json.dumps(video_list, ensure_ascii=False)};
const PAGE_LIST = {json.dumps(page_list, ensure_ascii=False)};
const COVER_DEFAULTS = {json.dumps(cover_defaults, ensure_ascii=False)};
{JS}
</script>
</body>
</html>
"""
os.makedirs(os.path.dirname(OUTPUT_HTML) or ".", exist_ok=True)
open(OUTPUT_HTML, "w", encoding="utf-8").write(html)
print("ok", OUTPUT_HTML, round(len(html) / 1e6, 1), "MB")


