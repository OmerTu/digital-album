"""Shared multi-format variant & selection.json helpers for the digital-album pipeline.

Allows generating a second book format (e.g. Picabook 22x30 Portrait alongside 29x22 Panoramic)
from one shared photo/video curation (`selection.json`) without duplicating review work.

CLI conventions (supported by build_plan.py, layout_pages.py, make_upload_set.py,
picabook_layout.py, make_html.py, check_book.py):
    --variant <name>              Use VARIANTS[name] in album_config.py, album_config_<name>.py,
                                  or a built-in Picabook preset (portrait / 22x30, panoramic / 29x22,
                                  square_large / 29x30, square_small / 21.5x22, portfolio / 40x30).
    --selection <path>            Load shared photo/video curation from selection.json.
    --export-selection [path]     Write shared photo/video curation to selection.json (default).

When no variant is active (default), all paths stay identical to the root album layout:
    plan.json, ready/upload/, ready/picabook_layout.json, album-plan.html.
When a variant `<v>` is active, variant-specific artifacts go cleanly under `variants/<v>/`
while sharing `items.json`, `notes/`, `originals/`, `thumbs/`, `ready/photos/`, `qr-codes/`,
and `selection.json` at the album root.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
from typing import Any

# Built-in Picabook / standard format overrides (cm)
FORMAT_PRESETS: dict[str, dict[str, Any]] = {
    "panoramic": {"PW": 29.0, "PH": 22.0, "COVER_RATIO": 29.0 / 22.0, "FORMAT_LABEL": "Panoramic"},
    "29x22": {"PW": 29.0, "PH": 22.0, "COVER_RATIO": 29.0 / 22.0, "FORMAT_LABEL": "Panoramic"},
    "portrait": {"PW": 22.0, "PH": 30.0, "COVER_RATIO": 22.0 / 30.0, "FORMAT_LABEL": "Portrait"},
    "22x30": {"PW": 22.0, "PH": 30.0, "COVER_RATIO": 22.0 / 30.0, "FORMAT_LABEL": "Portrait"},
    "square_large": {"PW": 29.0, "PH": 30.0, "COVER_RATIO": 29.0 / 30.0, "FORMAT_LABEL": "SquareLarge"},
    "29x30": {"PW": 29.0, "PH": 30.0, "COVER_RATIO": 29.0 / 30.0, "FORMAT_LABEL": "SquareLarge"},
    "square_small": {"PW": 21.5, "PH": 22.0, "COVER_RATIO": 21.5 / 22.0, "FORMAT_LABEL": "SquareSmall"},
    "21.5x22": {"PW": 21.5, "PH": 22.0, "COVER_RATIO": 21.5 / 22.0, "FORMAT_LABEL": "SquareSmall"},
    "portfolio": {"PW": 40.0, "PH": 30.0, "COVER_RATIO": 40.0 / 30.0, "FORMAT_LABEL": "Portfolio"},
    "40x30": {"PW": 40.0, "PH": 30.0, "COVER_RATIO": 40.0 / 30.0, "FORMAT_LABEL": "Portfolio"},
}


def sanitize_variant_name(name: str) -> str:
    """Safe directory slug for a variant name."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", str(name or "").strip()).strip("._-")
    return cleaned


def parse_variant_args(argv: list[str] | None = None) -> dict[str, Any]:
    """Parse --variant, --selection, and --export-selection without breaking script-specific flags."""
    args = list(sys.argv[1:] if argv is None else argv)
    variant = os.environ.get("ALBUM_VARIANT", "").strip()
    selection_in = ""
    export_selection = ""

    i = 0
    while i < len(args):
        a = args[i]
        if a == "--variant" and i + 1 < len(args):
            variant = args[i + 1].strip()
            i += 2
            continue
        if a.startswith("--variant="):
            variant = a.split("=", 1)[1].strip()
            i += 1
            continue
        if a == "--selection" and i + 1 < len(args):
            selection_in = args[i + 1].strip()
            i += 2
            continue
        if a.startswith("--selection="):
            selection_in = a.split("=", 1)[1].strip()
            i += 1
            continue
        if a == "--export-selection":
            if i + 1 < len(args) and not args[i + 1].startswith("-"):
                export_selection = args[i + 1].strip()
                i += 2
            else:
                export_selection = "selection.json"
                i += 1
            continue
        if a.startswith("--export-selection="):
            export_selection = a.split("=", 1)[1].strip() or "selection.json"
            i += 1
            continue
        i += 1

    return {
        "variant": sanitize_variant_name(variant) if variant else "",
        "raw_variant": variant,
        "selection_in": selection_in,
        "export_selection": export_selection,
    }


def variant_paths(variant: str) -> dict[str, str]:
    """Return output paths for the active variant (or default root paths when variant is empty)."""
    if not variant:
        return {
            "variant": "",
            "root": ".",
            "plan": "plan.json",
            "upload_dir": "ready/upload",
            "picabook_layout": "ready/picabook_layout.json",
            "picabook_pushed": "ready/picabook_pushed.json",
            "picabook_progress": "ready/picabook_progress.json",
            "qr_test_sheet": "ready/qr-test-sheet.html",
            "output_html_default": "album-plan.html",
            "rel_to_root": "",
        }
    base = os.path.join("variants", variant)
    return {
        "variant": variant,
        "root": base,
        "plan": os.path.join(base, "plan.json"),
        "upload_dir": os.path.join(base, "ready", "upload"),
        "picabook_layout": os.path.join(base, "ready", "picabook_layout.json"),
        "picabook_pushed": os.path.join(base, "ready", "picabook_pushed.json"),
        "picabook_progress": os.path.join(base, "ready", "picabook_progress.json"),
        "qr_test_sheet": "ready/qr-test-sheet.html",
        "output_html_default": os.path.join(base, "album-plan.html"),
        "rel_to_root": "../../",
    }


def load_variant_overrides(variant: str, base_cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Resolve config overrides for `variant` from built-in presets, VARIANTS dict, and album_config_<v>.py."""
    if not variant:
        return {}
    overrides: dict[str, Any] = {}
    key_lower = variant.lower()

    # 1. Built-in format preset (if name matches a known format)
    if key_lower in FORMAT_PRESETS:
        overrides.update(FORMAT_PRESETS[key_lower])

    # 2. VARIANTS[variant] dict inside album_config.py
    variants_map = (base_cfg or {}).get("VARIANTS") or {}
    if isinstance(variants_map, dict):
        matched = variants_map.get(variant) or variants_map.get(key_lower)
        if isinstance(matched, dict):
            preset_ref = str(matched.get("preset") or matched.get("format") or "").lower()
            if preset_ref in FORMAT_PRESETS:
                overrides.update(FORMAT_PRESETS[preset_ref])
            for k, v in matched.items():
                if k not in ("preset", "format"):
                    overrides[k] = v

    # 3. Dedicated file album_config_<variant>.py (highest precedence)
    cfg_file = f"album_config_{variant}.py"
    if os.path.exists(cfg_file):
        spec = importlib.util.spec_from_file_location(f"album_config_{variant}", cfg_file)
        if spec and spec.loader:
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            for k in dir(mod):
                if not k.startswith("_"):
                    overrides[k] = getattr(mod, k)

    # Ensure variant gets its own STORE_KEY & OUTPUT_HTML unless explicitly set
    if "STORE_KEY" not in overrides and base_cfg and base_cfg.get("STORE_KEY"):
        overrides["STORE_KEY"] = f"{base_cfg['STORE_KEY']}-{variant}"
    if "OUTPUT_HTML" not in overrides:
        overrides["OUTPUT_HTML"] = variant_paths(variant)["output_html_default"]

    return overrides


def apply_variant_to_namespace(ns: dict[str, Any], variant: str) -> dict[str, str]:
    """Apply variant overrides directly into a script's global namespace dict and return its paths."""
    paths = variant_paths(variant)
    if variant:
        overrides = load_variant_overrides(variant, ns)
        ns.update(overrides)
        if not overrides and variant.lower() not in FORMAT_PRESETS:
            print(f"Note: variant '{variant}' has no explicit preset/config override; using base album_config.py into {paths['root']}/")
    return paths


def apply_variant_to_module(mod: Any, variant: str) -> dict[str, str]:
    """Apply variant overrides onto an imported `album_config` module object and return its paths."""
    paths = variant_paths(variant)
    if variant:
        base_dict = {k: getattr(mod, k) for k in dir(mod) if not k.startswith("_")}
        overrides = load_variant_overrides(variant, base_dict)
        for k, v in overrides.items():
            setattr(mod, k, v)
    return paths


def format_tag(pw: float, ph: float) -> str:
    """Human-readable format label for Picabook layout JSON based on page dimensions."""
    if abs(pw - ph) <= 1.5:
        kind = "Square"
    elif pw > ph:
        kind = "Panoramic" if pw < 35 else "Portfolio"
    else:
        kind = "Portrait"
    return f"{kind}_{pw:g}x{ph:g}"


def export_selection(plan: dict[str, Any], cfg_ns: dict[str, Any], out_path: str = "selection.json") -> dict[str, Any]:
    """Export shared curated photo/video selection so other book formats reuse all curation work."""
    photos = plan.get("photos", [])
    kept = [p["n"] for p in photos if p.get("keep")]
    heroes = [p["n"] for p in photos if p.get("keep") and p.get("hero")]
    spreads = sorted({
        pg["photos"][0]
        for pg in plan.get("pages", [])
        if pg.get("kind") == "spread" and pg.get("photos")
    })
    out_reasons = {
        str(p["n"]): p.get("out_reason", "")
        for p in photos
        if not p.get("keep") and not p.get("space_cut") and p.get("out_reason")
    }
    doc = {
        "schema_version": 1,
        "kept": kept,
        "heroes": heroes,
        "spreads": spreads,
        "cover": cfg_ns.get("COVER"),
        "departure": list(cfg_ns.get("DEPARTURE") or []),
        "intro_photos": list(cfg_ns.get("INTRO_PHOTOS") or []),
        "approved_crops": {str(k): v for k, v in (cfg_ns.get("APPROVED_CROPS") or {}).items()},
        "captions": {str(k): v for k, v in (cfg_ns.get("CAPTIONS") or {}).items()},
        "video_titles": {str(k): v for k, v in (cfg_ns.get("VIDEO_TITLES") or {}).items()},
        "video_links": {str(k): v for k, v in (cfg_ns.get("VIDEO_LINKS") or {}).items()},
        "gp_starred": sorted({p["n"] for p in photos if p.get("gp_starred")}),
        "out_reasons": out_reasons,
    }
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=2)
    return doc


def load_selection(path: str) -> dict[str, Any] | None:
    """Load a shared selection.json if present."""
    if not path or not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)
