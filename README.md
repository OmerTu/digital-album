# 📸 Digital Album Skill for Google Antigravity

An end-to-end skill for **Google Antigravity** that turns a shared Google Photos album of a trip or event into a professionally printed photo book (**Picabook / picabook.co.il** default, **Lupa**, Shutterfly, and more).

---

## ✨ Features

- **Dual-Account Date-Range Google Photos Intake & WhatsApp/Off-Trip Quarantine (No Google Drive Needed)**: Pull trip photos & videos directly by date range from both partners' Google Photos accounts (via Partner Sharing or two signed-in library pulls using `scripts/gphotos_pull.js`), automatically resolving cross-phone / WhatsApp duplicates by keeping the higher-resolution original while preserving GPS and unioning `★` Favorites from both accounts. Automatically quarantines unrelated WhatsApp forwards, screenshots, social downloads, and far-GPS home items into `quarantined.json` + `sheets/quarantined_01.jpg` (exempting `★` Starred items and travel days, with 1-command `--rescue Q001`). Also supports legacy shared Google Photos album links.
- **Google Photos Starred (`★`) Prioritization**: Extracts `★` Favorites from both accounts at intake, badges them on contact sheets, defaults them to `keep` during AI review, protects them from space cuts and boosts them in hero scoring (`build_plan.py`), and surfaces gold `★ GP` badges, KPI stats, and `★ GP Starred` filters in the interactive planner.
- **Cross-Camera & Cross-Chunk Burst Deduplication + 1-Click Alternatives**: `dedup_bursts.py` clusters rapid and simultaneous cross-phone bursts across the entire trip *before* review (cutting subagent workload by 25–45%), while exposing every burst sibling behind a clickable **`⧉ +N`** chip and visual switcher modal (`#burstlb`) for 1-click live swapping in `album-plan.html`.
- **Multi-Frame + Audio Video Analysis (`analyze_videos.py`)**: Extracts 6 keyframes + a labeled storyboard & audio waveform strip per video, analyzes visual motion, faces, voices, laughter/excitement bursts, music vs wind/silence (plus optional local Whisper transcription), ranks the liveliest clips, and suggests accurate Hebrew QR titles with 1-click apply chips.
- **Album Presets, Target Pages & Incremental Sync**: Choose `ALBUM_PRESET` (`road_trip`, `resort`, `minimalist`) and `TARGET_PAGES` upfront, synchronize facing spread margins (`ALIGN_SPREAD_MARGINS`) around `2.5×2.5 cm` QR codes, convert iPhone HEIC photos natively, and re-run `fetch_album.py --sync` to add new photos without shifting existing `#n` numbers.
- **Backlit-Face Check (`check_faces.py`) & People / Family Balance Card**: Auto-detects dark backlit faces (`face_lum < 90`, background gap `> 35`) to suggest face-region `EXTRA_TUNE` shadow lifts, flags kept photos with sharper faces in another burst take, and renders a **People & Family Balance** card in `album-plan.html` so you can spot at a glance if either parent is underrepresented.
- **Interactive Album Plan (`album-plan.html`)**:
  - **Spread & Page Layouts**: Enforces high-standard design rules (clean white backgrounds, max 5 photos per page, proper margins), defaults to the **After tuning** enhanced photo view (with Before/After toggle), and keeps photo action buttons hidden until hovering over a photo.
  - **Smart Replacement Picker + 1-Click Burst Switcher**: Clicking `✕` opens a 4-tab replacement picker (Same day & place, Same day, Same place, All candidates) prioritizing same-burst takes, `★ GP` & user stars, and time proximity (`±min`), while clicking `⧉ +N` opens `#burstlb` for 1-click live burst swapping.
  - **Opt-In Suggested Crops (`✂ Suggested crop` chip)**: For photos where cropping would dramatically improve framing, shows a clickable chip that opens a Before/After crop comparison modal with an exact crop-frame overlay — strictly optional and never auto-applied until you explicitly approve it.
  - **Full-Screen Lightbox**: Click any photo to view full resolution.
  - **Enlarged QR Codes with Direct Browser Link & Inline Title Edit**: Clicking any QR code (or its label) opens an enlarged card with a one-click browser link and inline title editor that previews live next to the QR code.
  - **Dedicated Video Gallery (`#videos`)**: Ranked by **Liveliness 🔥** (toggleable with trip order), displays 6-frame storyboard + audio waveform strips, acoustic tags, 1-click suggested Hebrew QR titles, direct watch links, star/question marking, and Android-safe standalone `photos.app.goo.gl/...` QR link upgrades (`VIDEO_LINKS`).
  - **Client-Side Review & Markups**: 1-click burst switching, replacement candidates, star favorites, video/QR titles, and export feedback with "Copy my marks" to paste back to Antigravity.
- **Itinerary Maps**: Generates route maps with OpenStreetMap support for international trips.
- **Print Pre-Flight Check**: Checks bleed margins, low-resolution warnings, QR readability, Android-safe video URLs, and face occlusions.
- **Picabook (`picabook.co.il`) & Lupa Automation**:
  - **Picabook Web 4.0 (Default)**: Native editable `Heebo Unicode` Hebrew/English text boxes (headers, stories, captions, cover & rotated spine text with zero background boxes), exact centimeter (`0.01 cm`) photo frame locations & sizes (`29×22 cm` Panoramic Diamond Lay-flat / `58×22 cm` spreads), and native vector QR codes + Hebrew captions (`picabook_layout.py` + `picabook_apply.js`).
  - **Lupa**: Full crop-ready assets, >800 px title tiles, and automated WebSocket/DOM driver scripts (`lupa_layout.py`, `lupa_titles.py`, `lupa_apply.js`).

---

## 🚀 Installation

### 1. Clone into your Antigravity Skills directory
```bash
git clone https://github.com/OmerTu/digital-album.git ~/.gemini/config/skills/digital-album
```

*(Alternatively, to install for a single workspace/project only, clone into `<project-root>/.agents/skills/digital-album`).*

### 2. Install Python Dependencies
```bash
pip install -r ~/.gemini/config/skills/digital-album/requirements.txt
```
Dependencies:
- `pillow`
- `numpy`
- `opencv-python-headless`
- `qrcode`

---

## 💡 How to Use

In any Antigravity conversation, simply invoke the skill:

1. **Paste your shared album link**:
   > *"I want to make a photo album from this trip: https://photos.app.goo.gl/..."*
   > or type `/digital-album`

2. **Antigravity will**:
   - Inspect the album photos, dates, locations, and videos.
   - Propose book sizes, themes, and page counts.
   - Generate `album-plan.html` for you to review, mark favorites, and inspect videos.
   - Apply your marks and export final print spreads or drive the album builder.

---

## 📄 License

This project is licensed under the [PolyForm Noncommercial License 1.0.0](LICENSE).  
For commercial licensing inquiries, see [COMMERCIAL-LICENSE.md](COMMERCIAL-LICENSE.md).
