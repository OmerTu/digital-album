# Date-Range Intake from Both Google Photos Accounts (No Google Drive Folders Needed)

Instead of manually creating a shared Google Photos album or exporting Google Drive folders, pull trip photos & videos directly by **date range** from both partners' Google Photos accounts while signed into Chrome (via Antigravity `/browser`, Chrome DevTools MCP, or Chrome Console).

## Choose Your Intake Path

### Path A · Two Signed-In Library Pulls (Recommended — Captures BOTH Partners' ★ Stars & Full Originals)
Why Path A is best: Google Photos Partner Sharing does **not** carry over your partner's `★ Favorites` stars, and WhatsApp/AirDrop forwards lose resolution. Pulling from both accounts captures every original camera file AND both partners' `★` stars, then merges & deduplicates them automatically!

1. Open `https://photos.google.com` in Chrome signed into **Account 1** (e.g. your account, `/u/0/`).
2. Load `scripts/gphotos_pull.js` in the page and run:
   ```js
   const me = await gphotosPull.pullDateRange({
     startDate: '2026-07-10',
     endDate: '2026-07-24',
     accountLabel: 'me',
     includeFavorites: true,
   });
   gphotosPull.downloadJson(me, 'me.json');
   ```
3. Switch to **Account 2** (your wife's Google Photos tab, `/u/1/` or her browser profile), load `scripts/gphotos_pull.js`, and run:
   ```js
   const wife = await gphotosPull.pullDateRange({
     startDate: '2026-07-10',
     endDate: '2026-07-24',
     accountLabel: 'wife',
     includeFavorites: true,
   });
   gphotosPull.downloadJson(wife, 'wife.json');
   ```
4. Move both JSON files into `<ALBUM FOLDER>/sources/` and run:
   ```bash
   python3 fetch_album.py --sources sources/me.json sources/wife.json --start 2026-07-10 --end 2026-07-24
   ```

### Path B · Single Account + Partner Sharing
If your wife's account already shares with yours via **Partner Sharing**:
- **Auto-save enabled ("Save to your account"):** All partner photos already live in your main library timeline (`lcxiM`), tagged with `partner_saved: true`. A single `pullDateRange({ startDate, endDate, accountLabel: 'me', includeFavorites: true })` pulls both phones at once!
- **Auto-save OFF (feed only):** Open `https://photos.google.com/sharing` → click your partner's feed (`/sharing/<PARTNER_ACTOR_ID>`), then run:
  ```js
  const both = await gphotosPull.pullDateRange({
    startDate: '2026-07-10',
    endDate: '2026-07-24',
    accountLabel: 'me',
    includePartner: true,
    partnerLabel: 'wife',
    includeFavorites: true,
  });
  gphotosPull.downloadJson(both, 'trip_combined.json');
  ```
  Then run `python3 fetch_album.py --sources sources/trip_combined.json --start 2026-07-10 --end 2026-07-24`.

### Path C · Shared Google Photos Album Link (Legacy / Public)
Still fully supported — no sign-in required:
```bash
python3 fetch_album.py "https://photos.app.goo.gl/XXXX"
```
To still get **Google Photos Starred (★)** prioritization on a shared album link, pass either an exported Favorites JSON (`--starred favs.json`) OR a public Favorites shared album link (`--favorites-link`, matched by item ID or perceptual `dHash`):
```bash
python3 fetch_album.py "https://photos.app.goo.gl/XXXX" --starred favs.json
python3 fetch_album.py "https://photos.app.goo.gl/XXXX" --favorites-link "https://photos.app.goo.gl/FAVS"
```

### Incremental Sync (`--sync` — Stable Photo Numbers)
Re-running `fetch_album.py` inside an existing album folder (works for **both** `--sources` date-range pulls and shared links!) automatically preserves every existing photo's `#n` by Google Photos `id`, `dedup_key`, or perceptual `dHash`, refreshes CDN URLs & `★` stars, and appends only newly added items as `max_n + 1..` with dedicated `sheets/sheet_new_*.jpg` contact sheets. Pass `--fresh` only if you want to renumber `1..N` from scratch.

---

## Automatic Cross-Phone Duplicate Resolution (Higher-Res Original Wins)
When `fetch_album.py` ingests multiple sources (or Partner Sharing + WhatsApp/AirDrop forwards):
1. **Pass 1 (Exact key dedup):** Merges items sharing the same `mediaKey` (`id`) or Google `dedup_key` before downloading thumbnails.
2. **Pass 2 (Visual cross-phone dedup):** Computes 128-bit H+V dHash + 64-bit 2D-DCT pHash + 128-bin HSV histogram on previews to detect identical photos sent across phones (e.g. a 1.9 MP WhatsApp copy vs the 12.2 MP camera original, even when timestamps drifted).
3. **Winner selection:** Always keeps the **higher-resolution original** (pixel count `w × h` with ≥5% tier preference, then `file_size`, `is_owned`, GPS presence, sharpness).
4. **Metadata union:**
   - If **either** account starred the photo (`★`), the surviving higher-res original inherits `gp_starred = true` and `gp_starred_by = ["me", "wife"]`!
   - GPS coordinates (`geo`) and descriptions are preserved from whichever copy has them.
   - Every merged duplicate is audited in `dedup_report.json` (and `merged_dups` on the surviving item in `items.json`).

---

## Automatic WhatsApp, Screenshot & Off-Trip GPS Quarantine
Date-range intake pulls everything backed up to Google Photos during the trip dates — which often includes unrelated WhatsApp photos/videos received from friends, memes, screenshots, or photos synced from home.

`gphotos_pull.js` + `fetch_album.py` filter these out **automatically** (after cross-phone dedup merges any WhatsApp copies of your spouse's originals, so real spouse photos never clutter quarantine!):
1. **Batch filename lookup (`EWgK9e`)**: Fetches original filenames across all pulled items in ~1–3 fast RPCs to catch Android/iOS WhatsApp (`IMG-YYYYMMDD-WA####`, `VID-YYYYMMDD-WA####`, `WhatsApp Image/Video`, `PHOTO-YYYY-MM-DD-...`), screenshots (`Screenshot_...`, `Screen Shot`, `RPReplay_`, `צילום מסך`, iPhone `IMG_####.PNG`), and social/messaging downloads (`FB_IMG_`, `IG_`, `received_`, `telegram`, `TikTok`, etc.).
2. **Targeted camera-EXIF & GPS check (`fDcn4b`)**: On borderline no-GPS, non-Live-Photo items (such as iPhone WhatsApp saves stored under UUID or generic names), checks camera EXIF (`camera_model`) and fallback GPS — keeping real camera/DSLR shots while catching stripped-EXIF messaging-sized photos and low-bitrate/≤864p WhatsApp videos.
3. **Automatic Trip GPS Geofence**: Auto-detects the trip's main geographic cluster(s) from geotagged items (supports multi-city road trips!) and quarantines middle-day items geotagged >500 km away (e.g. back home in Israel during an abroad trip). **Travel-day protection:** Day 1 and the last day are never auto-quarantined for GPS (keeping home airport / departure photos with a subtle `HOME?` badge).
4. **`★` Starred Override & Safe Quarantine**:
   - Any item you **Starred (`★`) in Google Photos** automatically bypasses quarantine (so a group photo a tour guide WhatsApped you that you starred always makes the album).
   - Quarantined items are **never deleted** — they are saved to `quarantined.json`, `thumbs_quarantined/`, and a quick-glance contact sheet **`sheets/quarantined_01.jpg`** (labeled `Q001`, `Q002`, ... with `WA` / `SCRN` / `GPS` / `MSG` badges) and excluded from review chunks, bursts, and `analyze_videos.py`.
   - **1-command rescue:** Glance at `sheets/quarantined_01.jpg`; if any genuine trip photo landed there (e.g., `Q003`), rescue it immediately without re-downloading:
     ```bash
     python3 fetch_album.py --rescue Q003
     ```
   - Useful flags: `--keep-whatsapp` (keep WhatsApp files, still filter screenshots & off-trip GPS), `--no-geofence`, `--trip-radius-km 800`, `--trip-center 41.9,12.5`, `--no-trip-filter`. *(Legacy shared-album links skip auto-quarantine by default unless `--trip-filter` is passed.)*

---

## Next Step Before Review: Pre-Review Burst Deduplication
Right after `fetch_album.py` (and after glancing at `sheets/quarantined_01.jpg` if any items were quarantined), run cross-camera & cross-chunk burst deduplication **before** launching review subagents:
```bash
python3 dedup_bursts.py
```
- Groups rapid bursts AND simultaneous cross-camera shots across the entire trip (crossing both camera and 140-photo chunk boundaries).
- Ranks each burst with **Google Photos Starred (`★`) first**, then sharpness, exposure health, and megapixels.
- Writes `bursts.json`, enriches `items.json`, and creates **deduplicated review contact sheets** in `sheets_review/review_XXX-YYY.jpg` (typically 25–45% fewer photos to review!).
- Review subagents inspect `sheets_review/` (representatives + singletons); `build_plan.py` automatically expands notes to burst alternatives and exposes every burst shot in `album-plan.html` behind a **1-click `⧉ +N` burst switcher**!
