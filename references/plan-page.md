# The HTML plan page

`make_html.py` writes one self-contained page (`OUTPUT_HTML`): photos are embedded as base64 previews, with direct links to full-resolution Google Photos CDN images. It stays **100% self-contained and offline-compatible over `file://`**, while gaining live disk auto-save when served via `serve_plan.py`:

```bash
python3 serve_plan.py
```

`serve_plan.py` binds to `127.0.0.1`, remembers a stable per-album port in `.plan_server.json`, reuses an already-running healthy server for the same folder, disables HTML caching (`Cache-Control: no-store`) so rebuilds appear immediately on reload, and persists marks atomically to **`marks.json`** via `GET /api/marks` and `POST /api/marks` (showing a subtle **`Saved to disk ✓`** / **`נשמר לדיסק ✓`** status pill in `#markbar`).

## What it shows
- Title line, counts (candidates / kept / out / cut for space / pages, full pages, spreads).
- Trip facts from the family's documents (`TRIP_FACTS`), and the **Cover & Spine Live Studio**:
  - Renders the exact **Picabook flat wrap layout** (**Front Cover `כריכה קידמית` on the left · Spine `שדרה` in the center · Back Cover `כריכה אחורית` on the right**) so spine orientation and wrap margins match the print press.
  - Interactive live controls for **`COVER_TITLE_HE`**, **`COVER_SUB_HE`**, **`SPINE_TEXT_HE`**, **`SPINE_SIZE_PT`** (9–18 pt slider), **`SPINE_COLOR`**, and **`COVER_BG_COLOR`** (with quick swatches and a **Reset** button). Edits preview immediately on the flat wrap and export cleanly via `marks.json` / **Copy my marks**.
- Recommended product and price table (`PRODUCT_HTML`), layout rules, reasons for left-out photos.
- The route map, theme recommendations with sample images.
- **Trip Plan card** (when `TRIP_PLAN_URL`/`TRIP_PLAN_QR` are configured): prominent banner linking to the full itinerary doc.
- **Toolbar link to the 1:1 QR Scan-Test Sheet** (`📱 בדיקת סריקת QR 1:1` / `📱 1:1 QR Scan Test`) opening `ready/qr-test-sheet.html` when QR codes exist.
- **Review instruction banner** (bilingual Hebrew/English): explains visual editing controls, interactive crop, cover studio, mark types, and shortcuts.
- **Every page** in book order, as open spreads (right page first), drawn to scale:
  - Clean white page backgrounds (`PAGE_BG_WHITE = True`) by default.
  - Photos render in their enhanced **After tuning** view by default (`<body class="after">`, merging `EXTRA_TUNE` overrides); click **Show: After tuning** in the toolbar to toggle back to **Before**.
  - Photos support **HTML5 drag-and-drop between pages** (`draggable="true"`), show their number badge, aspect-ratio framing, gold **`★` / `★★`** badge on **Google Photos Starred** items, clickable **`⧉ +N`** chip on photos with **1-click burst alternatives**, compact visual edit badges (`.ph-edit-badges` for moved page `↪ p.N`, RTL position, size), hover-only action buttons (`↪` Move, `⬆` Bigger, `🖼` Full Page, `✂` Crop, `✕` Replace, `?` Question, `🔍` Zoom), and an always-visible clickable **`✂ Suggested crop`** chip on photos with a proposed crop (or an approved custom crop).
  - Under every page number: a 2-click **`⇄ Swap page`** button (`.pswap-btn`) and active swap badge (`.pswap-badge`) for whole-page reordering.
  - Page titles, QR codes with titles next to them (`VIDEO_TITLES` / `title_he`), plus live QR move/remove badges (`↪ p.N` / `✕ QR removed`), and text pages. Editor page numbers under each page.
- **Photo index of all candidates**:
  - Full-opacity thumbnails for unkept photos (not dimmed, making them easy to review), displayed in **After tuning** view by default.
  - Gold **`★ GP`** badges + dedicated **`★ GP Starred`** filter button (plus a KPI summary card) and **`⧉ Bursts`** filter button, alongside **`✂ Suggested crops`**, **`★ My stars`**, **`? Questions`**, and **`My marks`**.
  - Hover-only overlay buttons on each photo (`★` Star on unkept candidates, `🔍` Zoom for fullscreen high-res lightbox), plus the **`✂ Suggested crop`** and **`⧉ +N`** chips.
- **Video Gallery (`#videos`) at the bottom**:
  - Displays all videos captured during the trip, clearly distinguishing between those **part of the album** (linked via QR code with page number and title) and those **outside the album**.
  - When `analyze_videos.py` has been run, sorts by **Liveliness 🔥** by default (toggleable with **Trip order**), shows each clip's liveliness badge (`🔥 86/100`), gold **`★ GP`** badge, acoustic tags (`קולות ודיבור`, `צחוק והתלהבות`, `מוזיקה`), and a **1-click clickable Suggested Hebrew Title chip** (`💡 הצעה: "..."`) right beneath the inline QR title input.
  - Inline **Title next to QR** input **and Target Page (`QR page`) selector + Remove QR toggle** on every video card (synced live with `#videolb` and the enlarged `.qrbig` modal on album pages) so the user can assign any unassigned video to a page, move an existing QR to another page, or remove a QR from the book.
  - Hover-only overlay buttons on video thumbnails (`★`, `?`, `▶`), plus direct watch links (`▶ צפה בסרטון ↗`) and `#videolb` modal (showing the **6-frame storyboard + audio waveform strip** and optional speech transcript). Once the user finalizes which videos go in the book, update each selected video's link in Google Photos (**Share → Create link → Create link → Copy**) into `VIDEO_LINKS` so QR codes open the specific video on Android as well as iOS/Web.
  - Toolbar filters: All videos, In album (with QR), Outside album, **`🔥 Lively picks`**, **`★ GP Starred`**, My stars, Questions, My marks (includes videos with edited titles or QR page edits), **Liveliness/Order sort toggle**, and real-time search (including transcripts & audio tags).

## Interactive Tools and Marks (`plan.js`)
- **Visual Page, Photo & Video Editing**:
  - **Move photo to another page:** pick any page from the **`↪ Move to page`** dropdown in the photo detail modal (`show(n)`), click the hover **`↪`** button on any spread photo, or **drag-and-drop** any spread photo directly onto another page (drop targets highlight cleanly).
  - **Optional RTL within-page position:** choose **`Right`** / **`Center`** / **`Left`** in `show(n)` to express preferred horizontal placement (`PHOTO_POSITIONS`).
  - **Size / Prominence toggles:** mark any photo **`⬆ Bigger`** (`BIGGER`), **`⬇ Smaller`** (`SMALLER`), **`🖼 Full Page`** (`FORCE_HERO`), or **`Not Full Page`** (`NO_HERO`) from `show(n)` or hover quick-buttons.
  - **Whole-page swap (`⇄ Swap page`):** click `⇄ Swap page` under page A, then click page B to mark `Swap page A <-> page B` (`PAGE_SWAPS`; press `Esc` to cancel, or click the active badge to undo).
  - **Video & QR page assignment:** assign any outside-album video to a target page, move any placed QR to a different page, or mark a QR for removal from the Video Gallery card, `#videolb`, or `.qrbig`.
- **Interactive Draggable Crop Box (`#croplb`) + On-Demand Crop for Any Photo**:
  - Strictly opt-in and independent of the global **Before / After tuning** toggle — unapproved suggestions or untouched frames never alter print files.
  - Open `#croplb` from any **`✂ Suggested crop`** chip, OR click **`✂ Crop`** on **any** photo (from the spread hover bar, `show(n)`, or fullscreen `#photolb` — starting at `[0.05, 0.05, 0.95, 0.95]` when no suggestion exists).
  - Drag any of the **4 corner handles (`nw, ne, sw, se`), 4 edge handles (`n, s, e, w`), or the box interior** (clamped to `[0..1]`, minimum 8% width/height) while watching the live `<canvas>` **After** preview, resulting pixel dimensions (`cw × ch`), aspect ratio, low-res warning (< 1600 px), and normalized `box [x0, y0, x1, y1]` update in real time.
  - Includes **↩ Reset to suggested box** (when modified from the initial suggestion), **✓ Approve crop**, **✕ Keep original (no crop)**, **Reset**, and an optional note. Approving renders a live custom-cropped preview right on the album spread tile and exports the exact dragged `box [x0, y0, x1, y1]` via `marks.json` and **Copy my marks**.
- **1-Click Burst Alternatives (`⧉ +N` chip & `#burstlb` Switcher Modal)**:
  - Clicking **`⧉ +N`** on any spread photo or Photo Index card (or inside `#lb` / `#photolb`) opens `#burstlb`, showing every shot from that burst (including cross-camera shots from both phones) side-by-side with `★ GP`, account, MP, sharpness, and timestamp pills + per-shot `🔍` high-res zoom.
  - Clicking **"Use #N instead"** immediately live-previews the chosen alternative right on the album spread page, turns the burst chip green (`⧉ → #N`), and exports a standard `Replace #orig (page P) with #alt [burst Bxxx]` entry. Click **Revert to original** to undo in 1 click.
- **Cover & Spine Live Studio (`#cover-studio`)**:
  - Edits `COVER_TITLE_HE`, `COVER_SUB_HE`, `SPINE_TEXT_HE`, `SPINE_SIZE_PT`, `SPINE_COLOR`, and `COVER_BG_COLOR` with instant visual feedback on the flat Picabook cover wrap (Front left · Spine center · Back right).
- **Enlarged QR Code Modal (`.qrbig`)**:
  - Clicking any QR code (or its label) on album pages opens an enlarged view with inline **Title next to QR** editing, **Move to page / Remove QR** controls, and a prominent **"פתח קישור ישיר בדפדפן ↗"** button.
- **Fullscreen High-Res Photo Lightbox (`#photolb`)**:
  - Click the **🔍** button on any photo tile or in the candidate index.
  - Instantly shows the local thumbnail, while asynchronously fetching the high-resolution (`=w2048-h1600`) image directly from Google Photos CDN with an animated spinner.
  - **Keyboard navigation**: Left/Right arrow keys navigate between photos; `Escape` closes the lightbox.
  - Shows metadata (dimensions, megapixels, timestamp, account, GP Starred status, review note, tuning parameters) and a direct "Open in Google Photos ↗" link.
  - In-modal quick action buttons (Smart Replace ✕, Star ★, Question ?, Add back, Bigger ⬆, Full Page 🖼, Burst ⧉, and on-demand Crop ✂ — available for every photo).
- **Marks, Smart Replacement Picker & 1-Click Burst Switch (`⧉`)**:
  - **Replace (✕)**: Clicking `✕` on any album photo (or from the fullscreen lightbox) immediately opens a **Smart Replacement Picker** with 4 tabs — **Same day & place** (default), **Same day**, **Same place**, and **All candidates** — excluding videos, putting **Same burst / other takes** at the very top, boosting `★ GP` Google Photos Starred & user `★` starred candidates, sorting by closest camera time (`±min` / `same moment` chips), offering hover zoom (`🔍`) on every candidate, plus a 1-click **"Remove without replacement"** button. Clicking `✕` on an already-marked photo unmarks it in one click.
  - **1-Click Burst Switch (`⧉`)**: Clicking `⧉ +N` on any spread tile or index card opens `#burstlb` to compare every shot in the burst (including cross-camera shots) and live-swap right on the spread in 1 click.
  - **Question Mark (?)**: Flag any photo or video with an amber question mark badge and review question/note.
  - **Star (★)**: Star candidate photos in the Photo Index or videos in the Video Gallery to mark favorites to add to the book (distinct from gold `★ GP` badges imported from Google Photos).
  - **Swap**: Swap two photos on the same page or spread ("Swap with").
  - **Add back**: Bring back a left-out or cut-for-space photo.
- **People & Family Balance Card (`#people-balance`)**: Summarizes family member & parent representation across kept photos plus backlit-face / sharper-burst-face alerts from `check_faces.py`.
- **Toolbar Filters**:
  - Filter photos by **`★ GP Starred`**, **`⧉ Bursts`**, **`✂ Suggested crops`**, **`★ My stars`**, or **`? Questions`**.
  - Filter videos by in-album, outside album, **`🔥 Lively picks`**, **`★ GP Starred`**, starred, or questions, and toggle **Liveliness vs Trip order** sorting.
- **Saving & Exporting**:
  - Marks persist in `localStorage` (`STORE_KEY`) **and** auto-save with 350 ms debounce (+ `sendBeacon` on `pagehide`) to **`marks.json`** whenever served via `serve_plan.py`. On reload, `plan.js` gracefully merges `localStorage` and `/api/marks` (newer timestamp wins), while staying 100% functional offline over `file://`.
  - **Copy my marks** generates a clean structured summary containing replacements (including `[burst Bxxx]`), removals, swaps, add-backs, **photo page moves & RTL positions**, **size/prominence**, **whole-page swaps**, **exact crop approvals & boxes**, **video & QR page assignments/removals/titles**, and **Cover & Spine Studio settings**.

## Applying a round
1. Read **`marks.json`** directly (via `python3 read_chrome_marks.py` or `python3 read_chrome_marks.py --file marks.json`) when using `serve_plan.py`, OR ask for the pasted **"Copy my marks"** text (or `read_chrome_marks.py <STORE_KEY> --chrome` fallback).
2. Apply into `album_config.py`:
   - `REPLACE`, `FORCE_OUT`, `FORCE_KEEP`, `SWAPS`, `NOTES`
   - `PAGE_CHUNKS` / `FORCE_SECTION` / `ORDER_BEFORE` for photo page moves (`PAGE_MOVES`), `PHOTO_POSITIONS` for RTL hints, `BIGGER` / `SMALLER` / `FORCE_HERO` / `NO_HERO` for size toggles, and `PAGE_SWAPS` for whole-page swaps
   - `APPROVED_CROPS` for user-approved crops (including custom dragged `box` tuples — remove from `SUGGESTED_CROPS`; for declined crops, simply remove from `SUGGESTED_CROPS` and never apply unapproved crops)
   - `VIDEO_TITLES` and `QR_CODES` (adding/moving/removing entries per `VIDEO_QR_PAGES` / `VIDEO_QR_REMOVALS` / `QR_MOVES` / `QR_REMOVALS`)
   - `COVER_TITLE_HE`, `COVER_SUB_HE`, `SPINE_TEXT_HE`, `SPINE_SIZE_PT`, `SPINE_COLOR`, `COVER_BG_COLOR` for Cover & Spine Studio edits
   - Bump `STORE_KEY` for the next review round.
3. A swap marked again means "put them back": remove the old swap, don't add a new one.
4. Rebuild (`build_plan.py → layout_pages.py → prepare_originals.py` if any new `APPROVED_CROPS` / `EXTRA_TUNE` → `make_qr.py` if QR changes → `make_html.py`), then verify each mark really took effect. Back up `plan.json` and `album_config.py` first.
5. When the user approves the book, set `LOCK_FILE` so later rounds change only what they ask.

## Chat requests (no marks needed)
The user may simply say "page 42: swap 165 and 172", "straighten 328", "make 498 a full page like 496", "clean white background", "move the title to page 75", "enhance 433". Translate editor page numbers to plan page numbers (`plan == editor` for Picabook where `EDITOR_OFFSET = 0`; `plan = editor − 1` for Lupa where `EDITOR_OFFSET = 1`), update `album_config.py`, rebuild, and verify on the plan.
