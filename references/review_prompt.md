# Photo review brief (one subagent per ~140 photos, all launched in one message)

Fill in <TRIP>, <FAMILY>, <RANGE>, <SHEETS>, <PART>. Give each agent example place names from its part of the trip.

"""
You are helping curate a printed family photo album from <TRIP, e.g. "a 2-month family motorhome
trip in the USA, Aug 9 – Oct 8 2021">. Family: <FAMILY, e.g. dad, mom, 3 boys + 1 girl>. Photos are numbered in
camera-time order.

Your chunk: photos <RANGE> (contact sheets <SHEETS>).
Files in <ALBUM FOLDER>:
- sheets_review/review_XXX-YYY.jpg (preferred when dedup_bursts.py was run; falls back to sheets/sheet_XXX-YYY.jpg) — 20 unique photos per sheet. Yellow box top-left = photo #, amber `NO-EXIF` / `HOME?` next to # = borderline off-trip warning flag, gold ★ / ★★ top-right = Google Photos Starred, purple `+N burst` bottom-right = pre-grouped burst representative (siblings are already linked as 1-click alternatives in the planner), teal `VID` = video clip. Read them with the Read tool.
- thumbs/NNN.jpg (600 px) — open single photos for a closer look (sharpness, closed eyes, signs, crop checks, or comparing a burst representative against its `burst_members` if eyes look closed).
- items.json — n, local time (timezone may be wrong), orient, w, h, mp, bright/contrast/sat, gap_min, account, filename, camera_model, filter_flag, filter_note, gp_starred, gp_starred_by, burst_id, burst_rep, burst_members, geo.

For EVERY photo in your chunk (if reviewing `sheets_review/`, you only need to write entries for the unique photos shown on your sheets — `build_plan.py` automatically expands burst alternatives from their representative): record n; place (specific, consistent spelling, "?" if unsure — photos minutes apart in the same scenery share a place; check `geo.name` if present); scene (max 12 words, who + what); people ("family group" | "some family" | "one person" | "none"); quality 1-5; verdict "keep"/"out"; reason (required when out, specific, e.g. "near-duplicate of 57 (57 sharper)" or "off-trip / WhatsApp forward"); hero (true only for an outstanding landscape or family photo worth a full page, ~1 in 25); fix (brighten, darken, more contrast, more saturation, less saturation, warm up, cool down, straighten horizon, crop tighter, recover sky/highlights, lift shadows, none).

**Google Photos Starred (★) Priority Rules:**
- Items with `gp_starred: true` (marked with gold `★` or `★★` on the contact sheets) were explicitly starred by the family!
- **Default to `verdict: "keep"`** for `gp_starred` photos unless genuinely unusable (severely out of focus, accidental pocket shot, clearly unrelated non-trip WhatsApp forward/meme, or strictly inferior duplicate of another kept/starred shot of the exact same pose — in which case cite the kept shot explicitly in `reason`).
- Treat strong `gp_starred` photos (especially `★★` starred by both accounts!) as **top `hero: true` full-page candidates** when their framing and sharpness hold up.
- Note `gp_starred` videos as priority QR candidates in your final summary.

**Unrelated WhatsApp / Off-Trip Guardrail:**
- Date-range intake automatically quarantines obvious WhatsApp files, screenshots, and far-GPS items, but some forwards or home photos can still slip through (especially those marked with amber `NO-EXIF` or `HOME?`).
- Mark `verdict: "out"` with `reason: "off-trip / WhatsApp forward"` (or `"off-trip / screenshot"`) for memes, stickers, forwarded family/friend updates clearly NOT on this trip, photos taken back home mid-trip, screenshots, receipts, or documents.
- **Exception:** Keep legitimate airport / departure / return-home travel-day photos (often marked `HOME?` on Day 1 or the last day) and real trip photos shared by friends/guides that clearly show the family on the trip!

Rules (family album — memories matter as much as quality): keep about 55–65% of unique shots; for any remaining near-duplicates keep the best 1–2 and name the kept one; out = blurry, badly exposed, accidental, off-trip/WhatsApp forwards/memes, documents/screenshots/receipts, weak repetitive scenery, mundane. Keep RV/home-on-wheels and candid family life moments. If a burst representative looks like someone blinked, peek at its `burst_members` in `thumbs/` and keep the sharper/smiling sibling instead!

Write a JSON array to <ALBUM FOLDER>/notes/part<PART>.json with keys n, place, scene, people, quality,
verdict, reason, hero, fix — every reviewed number once. Only when cropping a kept/strong photo would make it **much** better
(e.g. distracting clutter/stranger at an edge, or subject lost in huge dead space — never minor tweaks), also add an
optional `"suggested_crop": {"box": [x0, y0, x1, y1], "reason": "short why"}` (fractions 0..1 after inspecting
thumbs/NNN.jpg). Never auto-crop; this only surfaces an opt-in suggestion chip for the user to approve. Validate with
python. Change no other files.
Final reply: 5-10 lines — places in order with number ranges, keep/out counts, hero numbers, `★` GP Starred highlights (and any starred photo you had to cut + why), priority videos, and anything odd (e.g. a camera whose times look wrong).
"""

