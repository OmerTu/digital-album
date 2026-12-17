---
name: digital-album
description: Turn a trip's Google Photos (date-range intake from both partners' Google Photos accounts via Partner Sharing or two signed-in library pulls, OR a shared Google Photos album link — no Google Drive folders needed) into a printed photo book, end to end. It resolves cross-phone duplicates keeping the higher-res original, prioritizes Google Photos Starred (★) items, runs cross-camera & cross-chunk burst deduplication before review with 1-click burst alternatives in the planner, runs multi-frame + audio analysis on candidate videos to rank the liveliest clips and suggest accurate Hebrew QR titles, researches the album maker's books/sales/vouchers, suggests the best book and theme, picks and enhances the best photos, builds an interactive HTML plan the user marks up, drives the album editor in the browser (first-class automated support for Picabook / picabook.co.il with native editable text boxes, exact cm frame placement & native QR codes, plus Lupa and guided support for other makers), places Android-safe QR codes for videos, and runs a final print check. Use it whenever someone wants a photo album, photo book, "אלבום", "ספר תמונות", "פיקאבוק", "picabook", "לופה" or a printed trip book, shares trip dates or a photos.app.goo.gl / photos.google.com album link for a book, asks which album maker or deal is best, or continues work on an album folder ("page 42…", "swap 165 and 172", "straighten 328", "add a QR to page 12") — even if they never say "skill".
---

# Digital album: from Google Photos (date range or link) to a printed book

The user is usually not technical. Do all the technical work yourself, explain in plain words, show results
visually (the HTML plan, screenshots), and verify before saying something is done. End each reply with 2–3 short
next-step options. Ask only for decisions that are the user's: the book, the theme, the photos, the texts, the
price option. Never order, never add to cart, never enter passwords or payment details, decline non-essential
cookies. Edit nothing in the album editor before the user says go for that round.

Read before starting: `references/design-rules.md` (the look and the rules), then the reference for the stage.

## Stage 0 · Setup (first time on this computer)
Ask for (or create) one folder per album. Copy `scripts/*` and `assets/plan.css`, `assets/plan.js` into it, and
`assets/album_config_template.py` as `album_config.py` (defaults to `COMPANY = "Picabook"`, `PW = 29.0`, `PH = 22.0`,
`BOOK_PAGE_STEP = 4`, `EDITOR_OFFSET = 0`; set `COMPANY = "Lupa"`, `PW = 30.0`, `EDITOR_OFFSET = 1` for Lupa).
Run the checks in `references/cowork-setup.md`.
Ask once:
1. The book's text language (Hebrew or English titles; the book reads right to left either way).
2. The **Album Style Preset (`ALBUM_PRESET`)**: `road_trip` (route map + section headers + opening/closing pages), `resort` (clean white, no route map, no page titles, no filler pages), or `minimalist` (1–2 photos/page, generous airy margins, no titles).
3. Optional **target page range (`TARGET_PAGES`)** upfront (e.g., 48–60 pages) so Round 1 already curates to the desired length.

## Stage 1 · Learn the trip (date-range intake from both accounts OR shared link)
1. **Intake (`references/intake.md` — no Google Drive folders needed):**
   - **Preferred (Date-range from both Google Photos accounts):** In signed-in Google Photos tabs (either two accounts `me` + `wife` so both partners' `★` Favorites & full originals are captured, OR one account with Partner Sharing), run `scripts/gphotos_pull.js` for `[startDate, endDate]` (automatically enriches filenames via `EWgK9e` + targeted camera EXIF/GPS via `fDcn4b`), save to `sources/*.json`, then run:
     `python3 fetch_album.py --sources sources/me.json sources/wife.json --start YYYY-MM-DD --end YYYY-MM-DD`
     This merges both phones, resolves cross-phone / WhatsApp duplicates **keeping the higher-resolution original**, unions Google Photos **Starred (`★`)** flags from both accounts, automatically **quarantines unrelated WhatsApp forwards, screenshots, and far-GPS home photos** into `quarantined.json` + `sheets/quarantined_01.jpg` (always exempting `★` Starred items and airport travel days; rescue any false positive with `python3 fetch_album.py --rescue Q001`), preserves GPS `geo`, generates 600 px previews & contact sheets (stamped with gold `★`, video & warning tags), and writes `items.json` + `dedup_report.json`.
   - **Shared album link (legacy):** `python3 fetch_album.py "<link>" [dest_dir]` (optionally `--starred favs.json` or `--favorites-link "<favs_share_url>"` to attach Google Photos `★` Favorites).
   - **Incremental sync (`--sync`):** Re-running `fetch_album.py` in an existing album folder (works for BOTH date-range `--sources` and shared links!) automatically preserves every existing photo's `#n` by Google Photos item ID (never renumbering), refreshes CDN URLs & `★` stars, and appends only newly added photos as `max_n+1..` with dedicated `sheets/sheet_new_*.jpg` contact sheets. (Pass `--fresh` only to rebuild numbering from scratch.)
   - Report: photo count, video count, dates, accounts/cameras, cross-phone duplicates merged, quarantined WhatsApp/off-trip count (glance at `sheets/quarantined_01.jpg` so nothing real was missed), and `★` Google Photos Starred count.
2. **Pre-review cross-camera & cross-chunk burst deduplication:**
   - Run `python3 dedup_bursts.py` BEFORE launching review subagents!
   - Clusters interchangeable bursts across cameras/phones AND across review chunk boundaries, picks the best representative per burst (prioritizing `★` Google Photos Starred, then sharpness/exposure/MP), writes `bursts.json` + `items.json` burst fields, and generates deduplicated review sheets in `sheets_review/` (saving 25–45% of review work while keeping every sibling 1-click switchable in the planner).
3. **Review unique photos** with parallel subagents, all launched in one message, ~140 unique photos each (using the chunk ranges printed by `dedup_bursts.py` over `sheets_review/`), with `references/review_prompt.md` (they write `notes/part<N>.json`). Subagents default Google Photos **`★` Starred** items to `keep` (unless genuinely defective) and treat strong starred shots as top hero candidates. Merge their places → `SECTIONS` in `album_config.py` (page title per place in the book's language; no 45-char cap in Picabook, ≤45 chars in Lupa).
4. `python3 clock_check.py` (needs the review notes): finds a camera whose clock was off (one is common). Put the
   fix in `CLOCK_FIXES` and tell the user in one line.
5. **Candidate video analysis (`references/video-analysis.md`):** Run `python3 analyze_videos.py` (supports `--transcribe` with `mlx-whisper` / `faster-whisper` / `whisper` CLI if installed) to extract 6 keyframes + audio waveform storyboard strips (`video_analysis/vNNN_strip.jpg`), score visual + acoustic liveliness (voices, laughter/cheering, music vs wind/silence, boosted by `★` GP Starred), rank the liveliest clips, and suggest accurate Hebrew QR titles. Visually inspect top strips to polish `suggested_title_he` in `video_analysis/video_report.json` / `VIDEO_TITLES`.
6. Locations: `references/locations.md` (signed-in date-range pulls already include `geo` on most items in `items.json`; use `fDcn4b` only for missing stops or shared-album links).
Show: the trip as a list of places with dates, photo counts, `★` Starred highlights, and top lively video clips.

## Stage 2 · Learn the album maker
Ask which company — **recommend Picabook (`www.picabook.co.il`, פנורמי 29×22 הדפסת יהלום)** first for Israel
(richer online editor with freeform editable Hebrew/English text boxes, exact `cm` frame sizing/positioning, and
native QR codes), or **Lupa (`www.lupa.co.il`)**. For Picabook read `references/picabook.md`; for Lupa read
`references/lupa.md`; for any other maker follow `references/other-companies.md`. Check live: books, sizes, page
limits (Picabook Diamond Lay-flat: 24–100 pp in `+4` steps; Classic: up to 144 pp), lay-flat, current sales, coupons
and vouchers (and whether they stack), shipping. Use a background subagent for the deal research while you work.
Show a price table with sources and the total for the likely page count.

## Stage 3 · Suggest the book and theme
- Page count from the photos: about 3–5 photos per page (strictly maximum 5 photos per page) plus a full page every 5–7 pages; round to the maker's
  page step (`BOOK_PAGE_STEP = 4` for Picabook Diamond); at most the product's maximum (100 pages for Picabook Diamond, 144 for Classic / Lupa).
- Shape from the photos (mostly landscape → panoramic: `29×22 cm` in Picabook, `30×22 cm` in Lupa). Lay-flat ("הדפסת יהלום" in Picabook, "הולנדי" in Lupa) if there are drone shots or panoramas.
- 3–5 themes that fit the trip's look, with sample pictures in `themes/`, one marked as the top pick.
Write PRODUCT_HTML and THEMES in the config. The user decides.

## Stage 4 · Build the HTML plan
1. Fill `album_config.py`: `COMPANY`, `ALBUM_PRESET`, `TARGET_PAGES`, `PW`, `PH`, `SECTIONS`, `COVER`, `DEPARTURE`, intro, texts, `EXTRA_TUNE`, `PROTECT_GP_STARRED = True`, `ASPECT_AWARE_SPLIT = True`, `NO_FACING_HEROES = True`, `ALIGN_SPREAD_MARGINS = True`, `STOPS`/`ROUTE` (supports `US_STATES = False` for non-US trips), `PAGE_BG_WHITE = True`, and optional `CAPTIONS`/`TRIP_PLAN_URL`/`PAGE_CHUNKS`/`GP_STARRED`/`FAMILY_MEMBERS`/`VARIANTS`.
   - **Optional suggested crops (`SUGGESTED_CROPS`):** Inspect photos flagged `crop tighter` (or any photo where cropping would genuinely make it **much better**, e.g. removing distracting edges or bringing a distant subject closer) by opening `thumbs/NNN.jpg` and writing normalized `SUGGESTED_CROPS[n] = {"box": (x0, y0, x1, y1), "reason": "..."}`. **Never** auto-apply crops or put unapproved crops in `APPROVED_CROPS` — suggested crops stay strictly optional behind a clickable **"✂ Suggested crop"** chip in the HTML plan (unlike automatic brightness/contrast tuning).
2. `python3 build_plan.py && python3 layout_pages.py` (`build_plan.py` expands pre-review burst alternatives, enforces cross-chunk burst exclusivity, protects `★` GP Starred photos from space cuts under `TARGET_PAGES`, boosts starred shots in hero scoring, runs aspect-ratio-aware `page_split` optimization, avoids back-to-back facing heroes unless both are in `FORCE_HERO`, applies `PAGE_SWAPS`, and attaches `video_analysis/video_report.json`), then `python3 check_faces.py` (optional backlit-face auto-detection & burst-sibling face-sharpness alerts → suggests face-region `EXTRA_TUNE` entries), `python3 prepare_originals.py` (full-size originals with native iPhone HEIC/HEIF auto-conversion, print tuning, straightening, and ONLY user-approved `APPROVED_CROPS`), `python3 make_map.py` (skip when `NO_MAP_PAGE` is active), `python3 make_html.py`.
   - **Multi-format variants (optional):** Pass `--export-selection` on the default build to save `selection.json`, configure e.g. `VARIANTS["portrait"] = {"PW": 22.0, "PH": 30.0, ...}` (or `album_config_portrait.py`), and run the pipeline with `--variant portrait --selection selection.json` to produce an isolated `variants/portrait/` book from the same curated photos/videos.
3. Check: every kept photo framed once, maximum 5 photos per page strictly respected, every left-out photo has a reason, `★` GP Starred photos kept/protected, page count right, a big photo every 5–7 pages (no accidental facing heroes), no crop beyond 5%.
4. Serve the folder on localhost with **`python3 serve_plan.py`** (remembers a stable port in `.plan_server.json`, reuses a running instance, disables stale HTML caching, and auto-saves marks atomically to **`marks.json`** while keeping `album-plan.html` 100% offline-compatible over `file://`) and open the plan in the browser pane. Screenshot pages yourself before showing it. What the page has: `references/plan-page.md`.

## Stage 5 · Changes (as many rounds as the user wants)
Read **`marks.json`** directly (`python3 read_chrome_marks.py`) when served via `serve_plan.py`, accept pasted **"Copy my marks"** text, or apply plain chat requests:
- **Interactive visual editing & review tools (`album-plan.html`):**
  - **Visual page, photo & video editing:** Move any photo to another page (dropdown in `show(n)`, hover `↪` button, or **drag-and-drop** onto another page), set optional RTL position (`Right / Center / Left`), toggle prominence/size (`⬆ Bigger`, `⬇ Smaller`, `🖼 Full Page` / `Not Full Page`), swap whole pages in 2 clicks (`⇄ Swap page` under each page number), and assign/move/remove video QR codes to any page from the Video Gallery, `#videolb`, or `.qrbig`.
  - **Interactive draggable crop box (`#croplb`) + on-demand crop for any photo:** Drag 4 corner + 4 edge handles or move the frame interior with live `<canvas>` After preview, live pixel dimensions, aspect ratio, and normalized `box [x0, y0, x1, y1]`, plus "Reset to suggested box" and an on-demand `✂ Crop` button for **any** photo (strictly opt-in until approved).
  - **Cover & Spine Live Studio:** Full Picabook flat wrap preview (Front Cover left · Spine center · Back Cover right) with live controls for `COVER_TITLE_HE`, `COVER_SUB_HE`, `SPINE_TEXT_HE`, `SPINE_SIZE_PT`, `SPINE_COLOR`, and `COVER_BG_COLOR`.
  - **Smart Replacement Picker, Bursts & People Balance:** Clicking **`✕`** opens the 4-tab **Smart Replacement Picker** (Same day & place, Same day, Same place, All candidates — same-burst takes, `★ GP` & user stars, and time proximity `±min` first, plus 1-click "Remove without replacement"). Also includes default **After tuning** view, hover-only photo actions, gold `★ GP` badges & filters, 1-click burst alternative switcher (`⧉ +N` / `#burstlb`), **People & Family Balance** card (`#people-balance`), fullscreen high-res lightbox (`🔍`, keyboard nav), Video Gallery sorted by **Liveliness 🔥** with 6-frame storyboards, 1-click suggested Hebrew QR titles, and inline QR title editing.
- Apply marks in `album_config.py` (`REPLACE`, `FORCE_OUT`, `FORCE_KEEP`, `PAGE_CHUNKS`, `PHOTO_POSITIONS`, `BIGGER`, `SMALLER`, `FORCE_HERO`, `NO_HERO`, `PAGE_SWAPS`, `CAPTIONS`, `VIDEO_TITLES`, `QR_CODES`, `APPROVED_CROPS` with exact dragged boxes, Cover/Spine settings, etc.), rebuild, check each change really happened, show it. Details: `references/plan-page.md`. Typical requests:
replace, swap, add back, move page, full page, background photo, straighten (test 3 angles on a grid, pick by eye),
enhance (show before/after), new photos from a new link or date pull (`fetch_album.py --sync`), move or reword a title, cover photo and cover/spine styling (`make_cover_photo.py`, `make_cover_title.py` — note Picabook places crisp native editable cover & spine text directly over `000_cover.jpg`).
No generative edits, ever. Back up `plan.json` and `album_config.py` before each round.

## Stage 6 · The album editor
Use Antigravity's built-in Browser Subagent (`/browser`) or Chrome DevTools / Playwright MCP tool to interact with the Google Photos tab and the web editor.
- **Picabook (`editor.picabook.co.il`, default):** the user signs in and creates a blank project (e.g., פנורמי 29×22 or variant format, הדפסת יהלום, פתיחה עברית). Run:
  `make_upload_set.py → make_qr.py → make_cover_photo.py → picabook_layout.py → make_html.py → check_book.py`.
  Then follow "Push Procedure" in `references/picabook.md`:
  - **Path B (Deterministic JS — preferred when DevTools/console eval is available):** inject `scripts/picabook_apply.js`, load `ready/picabook_layout.json`, run `claudePicabook.diffAll()` (compares live canvas against `ready/picabook_pushed.json` at `0.15 cm` tolerance and protects any `manually_edited` spread from overwrite), then run `await claudePicabook.applyAll({ saveEvery: 3, resume: true })` (persists checkpoint/resume to `ready/picabook_progress.json`, waits for `SaveProjectComplete` HTTP 200, and auto-dismisses `"הפרוייקט נשמר בהצלחה"` & 25-second auto-save prompts). Use surgical `claudePicabook.patchQRs({ sizeCm, yCm })` or `claudePicabook.patchMargins({ insetCm })` for global tweaks without resetting manual photo edits.
  - **Path A (`/browser` Playwright UI batching):** disable `עיצוב אוטומטי`, add extra pages (`+4` combobox), upload `ready/upload/*.jpg` in batches, push only `changed_editor_indices` from `ready/picabook_layout.json`, place frames at exact `x, y, w, h` in `cm`, add native editable `Heebo Unicode` text boxes (headers, stories, captions, cover title + subtitle, rotated spine title — **never** baked into title-tile JPEGs, and **never** with a background box), place native QR codes + Hebrew labels, save, screenshot every spread, and verify.
- **Lupa (`lupa.co.il`):** the user signs in and creates the book (product, size, pages, theme) and uploads one photo. Follow "Push procedure" in `references/lupa.md`:
  `lupa_layout.py → lupa_titles.py → restamp_tiles.py → make_html.py → check_book.py`, upload missing batches (≤10 MB), load `lupa_apply.js`, rebuild only changed spreads, save, reload, screenshot, check.
- **Other makers:** print-ready page/spread files and a guided upload (`references/other-companies.md`).

## Stage 7 · QR codes & 1:1 Scan-Test Sheet
1. **Pick liveliest clips & titles (`analyze_videos.py` + `references/video-analysis.md`):** Use the liveliness ranking, 6-frame storyboard strips, audio tags, target page selectors, and suggested Hebrew titles in `album-plan.html` to pick the best videos, assign them to pages, and set crisp Hebrew labels in `VIDEO_TITLES`.
2. **Finalize Android-safe per-video links once video selection is done (required before final QRs / editor push):**
   - Default `photos.google.com/share/<album>/photo/<item>?key=...` or private `/photo/<item>` URLs do not reliably open the specific video for all Android scanners — **a standalone `https://photos.app.goo.gl/...` link per selected video is mandatory**.
   - Once the user finishes choosing which videos go in the book, open each selected video in Google Photos (signed-in browser via `/browser` or Chrome DevTools MCP) and click **Share** (`שתף`) → **Create link** (`צור קישור`) → **Create link** (`צור קישור`) → **Copy** (`העתק`) to get a standalone `https://photos.app.goo.gl/...` link for that individual video.
   - Store each standalone link in `VIDEO_LINKS` (and/or `QR_CODES[...]["url"]`) in `album_config.py`, then re-run `make_qr.py` (auto-rebuilds source & upload QR images **and generates `ready/qr-test-sheet.html`** at exact physical `2.5 × 2.5 cm` print scale with a 10 cm calibration ruler and Android-safe badges), `picabook_layout.py`, `make_html.py`, and `check_book.py` (which blocks any remaining album-item `/share/.../photo/...` QR link).
3. Offer a QR code per place that has a video or itinerary doc (`make_qr.py` with dual-detector verification). Name each QR file from the linked item's own date and place, and place it in the top margin (`x=1.0, y=0.65, s=2.5` cm in Picabook — safely inside the cut line; `layout_pages.py` automatically aligns top margins across both facing pages of any spread carrying a top QR) or on background with the layering rules: `references/qr-rules.md`.
4. In Picabook (`PICABOOK_NATIVE_QR = True`), `picabook_layout.py` emits native vector QR codes (`הוסף קוד קישור`) plus a native `Heebo Unicode` caption (from `VIDEO_TITLES` or `title_he`) placed next to the QR code (falling back below if side margin is tight) and automatically shifts page headers to avoid collisions. A QR is always the top layer, never crosses a photo's edge, and opens direct links (with inline title & page editing) in the plan modal.

## Stage 8 · Final check, then the user orders
1. `python3 check_book.py`: sharpness of every photo, cropping, overlaps, duplicates, native text bounds & non-repetition, QR size / trim / top layer / straddling / **Android-safe standalone video URLs** (fails if any QR still points to `photos.google.com/share/.../photo/...`). Ask the user to scan-test **`ready/qr-test-sheet.html`** (linked from the planner toolbar) on both Android and iPhone. In Picabook also run `claudePicabook.check()`; in Lupa `claudeLupa.check()`.
2. Look at every spread in the editor (step through every `.pageArea` thumbnail in Picabook from `כריכה` down to `עמוד P`, or set page index in Lupa; screenshot each).
   Look for: hidden or cut text, boxes behind text, misplaced QR codes, empty areas, repeated headers.
3. Spell-check every page title, the cover title and the spine text; keep one spelling of each word.
4. Answer print-quality worries with evidence: the stored file size and dpi, and a 100% crop of the real file.
5. Price table again with the best option and its deadline. Stop at "ready to order".

## Files in this skill
- `scripts/`: the pipeline (`gphotos_pull.js`, `fetch_album.py`, `dedup_bursts.py`, `analyze_videos.py`, `clock_check.py`, `album_presets.py`, `variant_utils.py`, `build_plan.py`, `layout.py`, `layout_pages.py`, `check_faces.py`, `prepare_originals.py`, `make_map.py`, `make_html.py`, `serve_plan.py`, `picabook_layout.py`, `lupa_layout.py` + `lupa_titles.py`, `create_qr.py`, `make_qr.py`, `restamp_tiles.py`, `make_cover_photo.py`, `make_cover_title.py`, `make_upload_set.py`, `check_book.py`, `read_chrome_marks.py`) plus `picabook_apply.js` (deterministic diff-aware Picabook Web 4.0 driver) and `lupa_apply.js` (Lupa editor driver).
- `references/`: `design-rules`, `intake`, `video-analysis`, `picabook`, `lupa`, `other-companies`, `plan-page`, `qr-rules`, `locations`, `cowork-setup`, `review_prompt`.
- `assets/`: `album_config_template.py`, `plan.css`, `plan.js`.

## License

Version 2.2 is available for personal and other noncommercial use under the PolyForm Noncommercial License
1.0.0. Commercial use requires a separate written license from Idan Shenhav. See `LICENSE` and
`COMMERCIAL-LICENSE.md`; this includes copying, pitching, selling, licensing, or providing the skill to a print
house, album maker, photo-book company, or other business. The `LICENSE` file governs.

