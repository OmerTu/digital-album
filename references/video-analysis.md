# Multi-Frame + Audio Video Analysis (Liveliness Ranking & Hebrew Titles)

Instead of guessing from frame 0 of each video, `scripts/analyze_videos.py` inspects **6 evenly spaced keyframes** AND the **audio track** of every candidate trip video so you can pick the liveliest clips and suggest accurate, printable Hebrew titles next to each QR code.

## 1. Run Automated Analysis
Run inside the album folder (after `fetch_album.py`; even better after review notes or `SECTIONS` exist so place names match the book):
```bash
python3 analyze_videos.py
# Optional flags:
#   --only 14,27,55        analyze specific video numbers
#   --video-dir videos     use/cache local MP4/MOV files in videos/NNN.mp4
#   --cookies cookies.txt  if private Google Photos streams need session cookies
#   --transcribe           run local Whisper / faster-whisper ASR for speech transcripts
```

### What `analyze_videos.py` Does
1. **Lightweight download:** Tries Google Photos' fast `=m18` (360p MP4 with audio) first, falling back to `=m22` (720p) and `=dv`, or reads already-cached files in `videos/NNN.mp4`.
2. **Multi-frame visual analysis:**
   - Extracts **6 keyframes** (8% → 92% of duration, skipping shaky 0% starts) into `video_analysis/vNNN/frame_1..6.jpg`.
   - Picks the sharpest, best-lit, face-rich keyframe as `video_analysis/vNNN_best.jpg` (used automatically as the crisp Video Gallery thumbnail in `album-plan.html`!).
   - Measures **motion energy** (`motion_score`), **scene variety** (`scene_variety`), and **face presence** (`face_frames_pct` / `max_faces`).
3. **Acoustic liveliness analysis** (`ffmpeg` → 16 kHz mono WAV → pure NumPy DSP):
   - **Voices / speech ratio** (`300–3400 Hz` vocal formants + `2.5–8.5 Hz` syllable-rate envelope modulation).
   - **Laughter & excitement bursts** (`excitement_peaks` / `excitement_score`: sharp vocal/high-band spikes above floor).
   - **Music & singing** (`music_score`: tonal harmonic frames with low spectral flatness).
   - **Wind / static noise penalty** (`wind_noise_ratio`: sub-bass `<180 Hz` rumble or flat hiss).
   - Optional local **Whisper speech transcript** (`--transcribe`) capturing exact spoken Hebrew/English phrases!
4. **Composite Liveliness Score (`0–100`) & Ranking:**
   - Combines audio liveliness (44%), visual liveliness (44%), ideal QR clip duration 5–45 s (12%), and a **Google Photos Starred (`★`) boost** (+15 single-star, +20 double-star).
   - Classifies every clip into: `🔥 Top lively pick` (≥68 or starred ≥52), `✨ Lively` (44–67), `🌿 Scenic / calm` (24–43), or `🔇 Quiet / weak` (<24).
5. **Storyboard Strips:** Renders a compact 3×2 storyboard JPEG (`video_analysis/vNNN_strip.jpg`) with frame timestamps, face counts, liveliness score, acoustic tags, and a 48-bar audio waveform along the bottom!

## 2. Multimodal Hebrew Title Refinement Pass (High Accuracy!)
`analyze_videos.py` writes a smart baseline `suggested_title_he` (using place + scene + audio cues) to `video_analysis/video_report.json`. To upgrade the top candidate clips to truly memorable, specific Hebrew titles:
1. Open the top 10–20 `video_analysis/vNNN_strip.jpg` storyboards with your vision tool alongside their `audio_tags_he` and `transcript` from `video_analysis/video_report.json`.
2. Write a crisp, concrete 2–5 word Hebrew title (≤ 26 characters so it prints cleanly next to the QR code!) for each top clip — e.g.:
   - `"קפיצה למים בנהר"` instead of `"סרטון נהר"`
   - `"הילדים רוקדים בכיכר"` instead of `"מוזיקה ברומא"`
   - `"אומגה וצעקות אושר"` instead of `"אקשן בפארק"`
3. Save the refined `suggested_title_he` into `video_analysis/video_report.json` (and pre-fill selected QR clips in `VIDEO_TITLES` in `album_config.py`).

## 3. Inside `album-plan.html`
When you rebuild with `python3 make_html.py`:
- The **Video Gallery (`#videos`)** sorts by **Liveliness 🔥** by default (with a 1-click toggle back to Trip order) and adds a **`🔥 הכי חיים` / `🔥 Lively picks`** filter plus **`★ מועדפי גוגל` / `★ GP Starred`** filter.
- Each video card shows its liveliness badge (`🔥 86/100`), audio tags (`קולות ודיבור`, `צחוק והתלהבות`), and a clickable **`💡 הצעה: "<title>"`** chip that applies the suggested Hebrew QR title in 1 click!
- Clicking a video card opens `#videolb` showing the full **6-frame storyboard + audio waveform strip** and speech transcript right inside the planner.
