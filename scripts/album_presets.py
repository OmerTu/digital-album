"""Shared album style presets and layout/margin defaults for /digital-album.

Supported presets (set ALBUM_PRESET in album_config.py):
  - "road_trip":  Multi-stop travel book — route map, opening/closing pages, section headers,
                  up to 5 photos/page, clean white background.
  - "resort":     Single-location / beach / hotel vacation — no route map, no opening/closing
                  filler pages, no page titles by default, up to 5 photos/page, symmetric clean margins.
  - "minimalist": Milestone / baby / gallery book — no map, no titles, no filler pages,
                  1–2 photos/page, generous airy margins.

Every individual option in album_config.py (NO_MAP_PAGE, NO_OPENING_PAGE, NO_CLOSING_PAGE,
NO_PAGE_TITLES, MAX_PHOTOS_PER_PAGE, PAGE_BG_WHITE, CLEAN_MARGIN_Y, MARGIN_X, etc.) overrides
the preset when explicitly set (not None). When ALBUM_PRESET is unset/None, defaults match
"road_trip" for full backwards compatibility with existing album configs.
"""
from typing import Any

PRESETS: dict[str, dict[str, Any]] = {
    "road_trip": {
        "NO_MAP_PAGE": False,
        "NO_OPENING_PAGE": False,
        "NO_CLOSING_PAGE": False,
        "NO_PAGE_TITLES": False,
        "MAX_PHOTOS_PER_PAGE": 5,
        "PAGE_BG_WHITE": True,
        "MARGIN_X": 1.0,
        "MARGIN_BOTTOM": 1.0,
        "CLEAN_MARGIN_Y": 1.2,
        "HEADER_MARGIN_TOP": 2.4,
        "QR_DEFAULT_Y": 0.65,
        "QR_DEFAULT_SIZE": 2.5,
        "QR_CLEAR_BELOW": 0.28,
        "ALIGN_SPREAD_MARGINS": True,
    },
    "resort": {
        "NO_MAP_PAGE": True,
        "NO_OPENING_PAGE": True,
        "NO_CLOSING_PAGE": True,
        "NO_PAGE_TITLES": True,
        "MAX_PHOTOS_PER_PAGE": 5,
        "PAGE_BG_WHITE": True,
        "MARGIN_X": 1.0,
        "MARGIN_BOTTOM": 1.0,
        "CLEAN_MARGIN_Y": 1.2,
        "HEADER_MARGIN_TOP": 2.4,
        "QR_DEFAULT_Y": 0.65,
        "QR_DEFAULT_SIZE": 2.5,
        "QR_CLEAR_BELOW": 0.28,
        "ALIGN_SPREAD_MARGINS": True,
    },
    "minimalist": {
        "NO_MAP_PAGE": True,
        "NO_OPENING_PAGE": True,
        "NO_CLOSING_PAGE": True,
        "NO_PAGE_TITLES": True,
        "MAX_PHOTOS_PER_PAGE": 2,
        "PAGE_BG_WHITE": True,
        "MARGIN_X": 1.4,
        "MARGIN_BOTTOM": 1.4,
        "CLEAN_MARGIN_Y": 1.6,
        "HEADER_MARGIN_TOP": 2.5,
        "QR_DEFAULT_Y": 0.65,
        "QR_DEFAULT_SIZE": 2.5,
        "QR_CLEAR_BELOW": 0.28,
        "ALIGN_SPREAD_MARGINS": True,
    },
}


def resolve_preset(cfg: dict[str, Any] | Any) -> dict[str, Any]:
    """Return effective preset values merged with explicit non-None overrides from cfg (dict or module)."""
    get = cfg.get if isinstance(cfg, dict) else (lambda k, d=None: getattr(cfg, k, d))
    raw_name = get("ALBUM_PRESET", None)
    key = str(raw_name).strip().lower().replace("-", "_").replace(" ", "_") if raw_name else "road_trip"
    base = dict(PRESETS.get(key, PRESETS["road_trip"]))
    base["ALBUM_PRESET"] = key if key in PRESETS else "road_trip"
    for k in list(base.keys()):
        if k == "ALBUM_PRESET":
            continue
        val = get(k, None)
        if val is not None:
            base[k] = val
    base["MAX_PHOTOS_PER_PAGE"] = max(1, min(5, int(base["MAX_PHOTOS_PER_PAGE"])))
    return base
