"""Cross-camera & cross-chunk burst deduplication BEFORE photo review (Phase 2).

Usage (run inside an album folder right after fetch_album.py, before launching review subagents):
    python3 dedup_bursts.py
    python3 dedup_bursts.py --chunk-size 140   # compute exact review subagent chunks over unique shots

What it does:
  1. Computes multi-signal visual fingerprints (128-bit H+V dHash, 64-bit 2D-DCT pHash, 128-bin HSV
     color histogram) for every photo across the entire trip — crossing both camera/account boundaries
     (e.g. your phone + your wife's phone) AND review chunk boundaries!
  2. Clusters interchangeable burst shots with medoid verification (preventing transitive chaining).
  3. Picks the best representative shot per burst, prioritizing:
       - Google Photos Starred (★) items (double-starred > single-starred)
       - Sharpness, exposure health, resolution (MP), and contrast
  4. Writes burst metadata onto items.json (burst_id, burst_rep, burst_best, burst_members, burst_size,
     burst_cross_camera, burst_cross_chunk, burst_score) and saves a full report to bursts.json.
  5. Renders deduplicated review contact sheets in sheets_review/ containing only burst representatives,
     singletons, and videos — saving 25–45% of review subagent work while keeping every burst
     alternative available as a 1-click switcher inside album-plan.html!
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

import numpy as np
from PIL import Image

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from fetch_album import compute_dhash, compute_hsv_hist, compute_phash, draw_contact_sheets  # noqa: E402


def _camera_sig(r: dict[str, Any]) -> tuple[str, float]:
    """Coarse camera signature: (account, rounded megapixels)."""
    return (str(r.get("account") or "default"), round(float(r.get("mp") or 0.0), 1))


def _is_burst_pair(
    ri: dict[str, Any],
    rj: dict[str, Any],
    dh: int,
    ph: int,
    hs: float,
    *,
    dt_s: float | None = None,
    same_cam_window_s: float = 120.0,
    cross_cam_window_s: float = 300.0,
    same_stop_window_s: float = 900.0,
    clock_skew_window_s: float = 14 * 3600.0,
) -> bool:
    """Decide whether two still photos belong to the same interchangeable burst."""
    # Never group different orientations (portrait vs landscape) unless nearly square
    if ri.get("orient") != rj.get("orient") and "S" not in (ri.get("orient"), rj.get("orient")):
        return False

    if dt_s is None:
        dt_s = abs(int(ri.get("ts") or 0) - int(rj.get("ts") or 0)) / 1000.0
    cross_cam = _camera_sig(ri) != _camera_sig(rj)

    if not cross_cam:
        # Case A: Rapid same-camera burst (within 2 min)
        if dt_s <= same_cam_window_s:
            if (dh <= 22 and ph <= 14 and hs >= 0.78) or (dh <= 16 and hs >= 0.82) or (ph <= 10 and hs >= 0.82):
                return True
        # Case B: Same-stop near-duplicate (within 15 min)
        if dt_s <= same_stop_window_s:
            if dh <= 14 and ph <= 10 and hs >= 0.86:
                return True
        return False

    # Case C: Cross-camera burst taken at the same moment (within 5 min) — slightly wider tolerance for phone lens/color diffs
    if dt_s <= cross_cam_window_s:
        if (ph <= 14 and dh <= 26 and hs >= 0.75) or (ph <= 11 and hs >= 0.80):
            return True
    # Case D: Cross-camera same stop (within 15 min)
    if dt_s <= same_stop_window_s:
        if dh <= 16 and ph <= 11 and hs >= 0.84:
            return True
    # Case E: Cross-camera with unfixed camera clock skew (up to +-14 hours) — strict visual match
    if dt_s <= clock_skew_window_s:
        if dh <= 14 and ph <= 9 and hs >= 0.87:
            return True
    return False


def _cohesive_split(
    indices: list[int],
    dhashes: np.ndarray,
    phashes: np.ndarray,
    hists: np.ndarray,
    max_size: int = 16,
) -> list[list[int]]:
    """Split oversized or transitively chained clusters around visual medoids so every member is truly similar."""
    if len(indices) <= 2:
        return [indices]

    remaining = list(indices)
    clusters: list[list[int]] = []
    while remaining:
        if len(remaining) == 1:
            clusters.append(remaining)
            break
        # Find the medoid (member minimizing mean normalized distance to all others in remaining)
        sub_d = dhashes[remaining]
        sub_p = phashes[remaining]
        sub_h = hists[remaining]
        m = len(remaining)
        best_pos = 0
        best_cost = float("inf")
        for a in range(m):
            dh = np.count_nonzero(sub_d != sub_d[a], axis=1) / 128.0
            ph = np.count_nonzero(sub_p != sub_p[a], axis=1) / 64.0
            hd = 1.0 - (sub_h @ sub_h[a])
            cost = float(np.mean(dh + ph + hd))
            if cost < best_cost:
                best_cost = cost
                best_pos = a
        seed = remaining[best_pos]
        # Keep members visually close to the medoid
        dh_s = np.count_nonzero(sub_d != dhashes[seed], axis=1)
        ph_s = np.count_nonzero(sub_p != phashes[seed], axis=1)
        hs_s = sub_h @ hists[seed]
        scored = [
            (float(dh_s[k]) / 128.0 + float(ph_s[k]) / 64.0 + (1.0 - float(hs_s[k])), remaining[k])
            for k in range(m)
            if remaining[k] == seed or (dh_s[k] <= 28 and ph_s[k] <= 16 and hs_s[k] >= 0.72)
        ]
        scored.sort(key=lambda t: t[0])
        group = [idx for _, idx in scored[:max_size]]
        group_set = set(group)
        clusters.append(sorted(group))
        remaining = [idx for idx in remaining if idx not in group_set]
    return clusters


def score_burst_member(r: dict[str, Any], max_sharp: float, max_mp: float) -> float:
    """Rank score for selecting the best representative inside a burst (higher = better)."""
    sharp = float(r.get("sharp") or 0.0)
    mp = float(r.get("mp") or 0.0)
    bright = float(r.get("bright") or 125.0)
    contrast = float(r.get("contrast") or 50.0)

    sharp_rel = (sharp / max_sharp) if max_sharp > 0 else 1.0
    score = sharp_rel * 42.0
    score += (mp / max_mp) * 18.0 if max_mp > 0 else 0.0
    score += min(contrast, 75.0) * 0.18

    # Penalize severe under/over-exposure
    if bright < 45.0 or bright > 225.0:
        score -= 22.0
    elif bright < 65.0 or bright > 205.0:
        score -= 8.0

    # Google Photos Starred (★) gets decisive priority unless completely ruined/out-of-focus
    if r.get("gp_starred"):
        n_by = len(r.get("gp_starred_by") or [])
        star_bonus = 1000.0 if n_by >= 2 else 500.0
        if sharp < 35.0 and sharp_rel < 0.25:
            star_bonus = 150.0  # still boosted, but visibly blurred star won't beat a tack-sharp sibling
        score += star_bonus

    return round(score, 2)


def cluster_bursts(
    rows: list[dict[str, Any]],
    *,
    thumb_dir: str = "thumbs",
    chunk_size: int = 140,
    max_burst_size: int = 16,
    same_cam_window_s: float = 120.0,
    cross_cam_window_s: float = 300.0,
    same_stop_window_s: float = 900.0,
    clock_skew_window_s: float = 14 * 3600.0,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Annotate rows in-place with burst_* fields and return (rows, burst_records)."""
    # Clear any stale burst fields so re-runs are cleanly idempotent
    for r in rows:
        for k in (
            "burst_id",
            "burst_rep",
            "burst_best",
            "burst_members",
            "burst_size",
            "burst_cross_camera",
            "burst_cross_chunk",
            "burst_score",
        ):
            r.pop(k, None)

    photo_indices = [i for i, r in enumerate(rows) if not r.get("is_video")]
    m = len(photo_indices)
    if m < 2:
        return rows, []

    dhashes = np.zeros((m, 128), dtype=np.uint8)
    phashes = np.zeros((m, 64), dtype=np.uint8)
    hists = np.zeros((m, 128), dtype=np.float32)
    valid = np.zeros(m, dtype=bool)

    for k, row_idx in enumerate(photo_indices):
        tp = os.path.join(thumb_dir, f"{rows[row_idx]['n']:03d}.jpg")
        if not os.path.exists(tp):
            continue
        try:
            with Image.open(tp) as im:
                rgb = im.convert("RGB")
                dhashes[k] = compute_dhash(rgb).astype(np.uint8)
                phashes[k] = compute_phash(rgb).astype(np.uint8)
                hists[k] = compute_hsv_hist(rgb)
                valid[k] = True
        except Exception:
            continue

    parent = list(range(m))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    def _load_clock_fixes() -> list[dict[str, Any]]:
        if not os.path.exists("album_config.py"):
            return []
        try:
            ns: dict[str, Any] = {}
            exec(open("album_config.py", encoding="utf-8").read(), ns)
            return list(ns.get("CLOCK_FIXES") or [])
        except Exception:
            return []

    def _effective_ts(r: dict[str, Any], fixes: list[dict[str, Any]]) -> int:
        ts = int(r.get("ts") or 0)
        for fx in fixes:
            if abs(float(r.get("mp") or 0) - float(fx.get("mp", -1))) < 0.2 and abs(float(r.get("tz") or 0) - float(fx.get("tz_hours", 0)) * 3600000) < 60000:
                ts += int(float(fx.get("shift_hours", 0)) * 3600000)
        return ts

    clock_fixes = _load_clock_fixes()
    ts_arr = np.array([_effective_ts(rows[i], clock_fixes) for i in photo_indices], dtype=np.int64)
    max_dt_ms = int(clock_skew_window_s * 1000)

    for a in range(m):
        if not valid[a]:
            continue
        b_idx = np.arange(a + 1, m)
        if len(b_idx) == 0:
            continue
        # Time window prefilter (up to clock_skew_window_s)
        mask = valid[b_idx] & (np.abs(ts_arr[b_idx] - ts_arr[a]) <= max_dt_ms)
        if not np.any(mask):
            continue
        cands = b_idx[mask]
        dh = np.count_nonzero(dhashes[cands] != dhashes[a], axis=1)
        ph = np.count_nonzero(phashes[cands] != phashes[a], axis=1)
        near = (dh <= 26) & (ph <= 14)
        if not np.any(near):
            continue
        cands = cands[near]
        dh = dh[near]
        ph = ph[near]
        hs = hists[cands] @ hists[a]
        ri = rows[photo_indices[a]]

        for pos, b in enumerate(cands):
            if hs[pos] < 0.75:
                continue
            rj = rows[photo_indices[int(b)]]
            dt_s = abs(int(ts_arr[int(b)]) - int(ts_arr[a])) / 1000.0
            if _is_burst_pair(
                ri,
                rj,
                int(dh[pos]),
                int(ph[pos]),
                float(hs[pos]),
                dt_s=dt_s,
                same_cam_window_s=same_cam_window_s,
                cross_cam_window_s=cross_cam_window_s,
                same_stop_window_s=same_stop_window_s,
                clock_skew_window_s=clock_skew_window_s,
            ):
                union(a, int(b))

    raw_components: dict[int, list[int]] = {}
    for k in range(m):
        raw_components.setdefault(find(k), []).append(k)

    # Split any oversized / transitively chained components via medoid cohesion check
    final_groups: list[list[int]] = []
    for comp in raw_components.values():
        if len(comp) < 2:
            continue
        for sub in _cohesive_split(comp, dhashes, phashes, hists, max_size=max_burst_size):
            if len(sub) >= 2:
                final_groups.append(sub)

    # Sort bursts chronologically by their earliest photo number
    final_groups.sort(key=lambda grp: min(rows[photo_indices[k]]["n"] for k in grp))

    burst_records: list[dict[str, Any]] = []
    for b_idx, grp in enumerate(final_groups, start=1):
        bid = f"B{b_idx:03d}"
        grp_rows = [rows[photo_indices[k]] for k in grp]
        max_sharp = max((float(r.get("sharp") or 0.0) for r in grp_rows), default=1.0)
        max_mp = max((float(r.get("mp") or 0.0) for r in grp_rows), default=1.0)

        scored = [(score_burst_member(r, max_sharp, max_mp), -r["n"], r) for r in grp_rows]
        scored.sort(reverse=True)

        ranked_nums = [r["n"] for _, _, r in scored]
        best_n = ranked_nums[0]
        cams = {_camera_sig(r) for r in grp_rows}
        accts = sorted({str(r.get("account") or "default") for r in grp_rows})
        chunks = {(r["n"] - 1) // chunk_size for r in grp_rows}
        cross_cam = len(cams) > 1
        cross_chunk = len(chunks) > 1
        has_star = any(r.get("gp_starred") for r in grp_rows)

        for sc, _, r in scored:
            r["burst_id"] = bid
            r["burst_rep"] = r["n"] == best_n
            r["burst_best"] = best_n
            r["burst_members"] = ranked_nums
            r["burst_size"] = len(ranked_nums)
            r["burst_cross_camera"] = cross_cam
            r["burst_cross_chunk"] = cross_chunk
            r["burst_score"] = sc

        burst_records.append(
            {
                "burst_id": bid,
                "best": best_n,
                "members": ranked_nums,
                "size": len(ranked_nums),
                "cross_camera": cross_cam,
                "cross_chunk": cross_chunk,
                "accounts": accts,
                "has_gp_starred": has_star,
                "local_start": min(r.get("local", "") for r in grp_rows),
                "local_end": max(r.get("local", "") for r in grp_rows),
                "scores": {str(r["n"]): sc for sc, _, r in scored},
            }
        )

    return rows, burst_records


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Cross-camera & cross-chunk burst deduplication before photo review.")
    p.add_argument("--chunk-size", type=int, default=140, help="Target photos per review subagent chunk (default: 140)")
    p.add_argument("--max-burst", type=int, default=16, help="Maximum photos per burst cluster (default: 16)")
    p.add_argument("--same-cam-window", type=float, default=120.0, help="Rapid same-camera burst window in seconds (default: 120)")
    p.add_argument("--cross-cam-window", type=float, default=300.0, help="Cross-camera simultaneous burst window in seconds (default: 300)")
    p.add_argument("--no-sheets", action="store_true", help="Skip regenerating sheets_review/ contact sheets")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if not os.path.exists("items.json"):
        sys.exit("items.json not found — run fetch_album.py first from the album folder.")
    rows = json.load(open("items.json", encoding="utf-8"))

    rows, bursts = cluster_bursts(
        rows,
        chunk_size=args.chunk_size,
        max_burst_size=args.max_burst,
        same_cam_window_s=args.same_cam_window,
        cross_cam_window_s=args.cross_cam_window,
    )
    json.dump(rows, open("items.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    review_rows = [r for r in rows if r.get("burst_rep", True)]
    skipped_alts = [r for r in rows if r.get("burst_rep") is False]
    n_cross_cam = sum(1 for b in bursts if b["cross_camera"])
    n_cross_chunk = sum(1 for b in bursts if b["cross_chunk"])
    n_star_bursts = sum(1 for b in bursts if b["has_gp_starred"])

    # Compute recommended review subagent chunks over the deduplicated review set
    chunks_plan: list[dict[str, Any]] = []
    for idx in range(0, len(review_rows), args.chunk_size):
        sub = review_rows[idx : idx + args.chunk_size]
        chunks_plan.append(
            {
                "part": len(chunks_plan) + 1,
                "count": len(sub),
                "first_n": sub[0]["n"],
                "last_n": sub[-1]["n"],
                "numbers": [r["n"] for r in sub],
                "gp_starred": [r["n"] for r in sub if r.get("gp_starred")],
            }
        )

    report = {
        "total_items": len(rows),
        "review_items": len(review_rows),
        "burst_alternatives_skipped_before_review": len(skipped_alts),
        "reduction_pct": round(len(skipped_alts) / max(1, len(rows)) * 100, 1),
        "burst_count": len(bursts),
        "cross_camera_bursts": n_cross_cam,
        "cross_chunk_bursts": n_cross_chunk,
        "starred_bursts": n_star_bursts,
        "review_chunks": chunks_plan,
        "bursts": bursts,
    }
    json.dump(report, open("bursts.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    if not args.no_sheets:
        accounts = sorted({r.get("account", "") for r in rows if r.get("account")})
        show_acct = len(accounts) > 1
        n_rev_sheets = draw_contact_sheets(review_rows, out_dir="sheets_review", prefix="review", show_account=show_acct)
        draw_contact_sheets(rows, out_dir="sheets", prefix="sheet", show_account=show_acct)
        print(f"wrote {n_rev_sheets} deduplicated review contact sheets to sheets_review/ (and refreshed sheets/)")

    print(
        f"burst dedup: {len(bursts)} bursts found ({n_cross_cam} cross-camera, {n_cross_chunk} cross-chunk, "
        f"{n_star_bursts} with ★ GP Starred)"
    )
    print(
        f"review workload: {len(rows)} total -> {len(review_rows)} unique shots to review "
        f"({len(skipped_alts)} burst alternatives pre-grouped, -{report['reduction_pct']}%; all 1-click switchable in planner)"
    )
    for ch in chunks_plan:
        st_note = f", {len(ch['gp_starred'])} ★" if ch["gp_starred"] else ""
        print(f"  part{ch['part']}: {ch['count']} unique items (#{ch['first_n']}..#{ch['last_n']}{st_note})")


if __name__ == "__main__":
    main()
