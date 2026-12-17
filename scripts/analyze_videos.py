"""Multi-frame + audio analysis for candidate trip videos (Phase 2).

Downloads (or reads local) trip videos, extracts 6 evenly spaced keyframes + a labeled 3x2
storyboard strip with an audio waveform bar, analyzes visual motion, scene variety, faces,
and acoustic liveliness (speech/voices, laughter/excitement bursts, music vs wind/silence,
plus optional local Whisper transcription), ranks the liveliest clips, and suggests crisp
Hebrew & English titles to print beside each video's QR code.

Usage (inside an album folder, after fetch_album.py and optionally after review notes):
    python3 analyze_videos.py
    python3 analyze_videos.py --only 14,27,55
    python3 analyze_videos.py --video-dir videos --transcribe
    python3 analyze_videos.py --cookies cookies.txt

Writes:
  - video_analysis/video_report.json   (ranked clips, scores, audio tags, suggested Hebrew titles, transcripts)
  - video_analysis/vNNN_strip.jpg      (3x2 multi-frame storyboard + waveform bar for visual inspection & HTML planner)
  - video_analysis/vNNN_best.jpg       (sharpest/liveliest keyframe for each analyzed clip)
  - video_analysis/vNNN/frame_1..6.jpg (individual keyframes)
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import re
import shutil
import subprocess
import sys
import wave
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from fetch_album import compute_hsv_hist, load_font  # noqa: E402

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/128 Safari/537.36"
OUT_DIR = "video_analysis"


def _has_cmd(name: str) -> bool:
    return shutil.which(name) is not None


def _is_valid_video(path: str) -> bool:
    """Check that a file looks like a real MP4/MOV/MKV/WebM video (not an HTML error page)."""
    if not path or not os.path.exists(path) or os.path.getsize(path) < 8192:
        return False
    with open(path, "rb") as f:
        head = f.read(64)
    if head.lstrip().startswith((b"<", b"{", b"<!DOCTYPE", b"<html")):
        return False
    if b"ftyp" in head[:32] or b"moov" in head[:32] or head[:4] in (b"\x1a\x45\xdf\xa3", b"RIFF"):
        return True
    # Fallback check with OpenCV
    cap = cv2.VideoCapture(path)
    ok = cap.isOpened() and cap.get(cv2.CAP_PROP_FRAME_COUNT) > 0
    cap.release()
    return ok


def fetch_video(
    item: dict[str, Any],
    video_dir: str = "videos",
    cookies: str | None = None,
) -> tuple[str | None, str]:
    """Locate a local video or download a lightweight preview stream (=m18 -> =m22 -> =dv)."""
    n = int(item["n"])
    if item.get("local_video_path") and _is_valid_video(item["local_video_path"]):
        return item["local_video_path"], "local"

    os.makedirs(video_dir, exist_ok=True)
    for ext in ("mp4", "mov", "mkv", "webm", "m4v"):
        cand = os.path.join(video_dir, f"{n:03d}.{ext}")
        if _is_valid_video(cand):
            return cand, "cached"

    base_urls: list[str] = []
    if item.get("video_url"):
        base_urls.append(str(item["video_url"]).split("=")[0])
    if item.get("url"):
        u0 = str(item["url"]).split("=")[0]
        if u0 not in base_urls:
            base_urls.append(u0)

    dest = os.path.join(video_dir, f"{n:03d}.mp4")
    # Prefer =m18 (360p MP4 with audio — fast & small) before =m22 (720p) and =dv (full)
    for base in base_urls:
        for suffix in ("=m18", "=m22", "=dv"):
            url = base + suffix
            cmd = ["curl", "-sL", "--max-time", "90", "-A", UA]
            if cookies:
                cmd += ["-b", cookies]
            cmd += ["-o", dest, url]
            try:
                subprocess.run(cmd, check=False, capture_output=True, timeout=100)
            except subprocess.TimeoutExpired:
                continue
            if _is_valid_video(dest):
                return dest, f"downloaded({suffix})"
            if os.path.exists(dest):
                os.remove(dest)
    return None, "unavailable"


def _load_face_cascade() -> cv2.CascadeClassifier | None:
    try:
        path = os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml")
        if os.path.exists(path):
            clf = cv2.CascadeClassifier(path)
            if not clf.empty():
                return clf
    except Exception:
        pass
    return None


def _extract_frames_ffmpeg(video_path: str, timestamps_s: list[float], out_dir: str) -> list[tuple[float, np.ndarray]]:
    """Fallback keyframe extractor using ffmpeg if OpenCV cannot decode the codec (e.g. HEVC MOV)."""
    if not _has_cmd("ffmpeg"):
        return []
    frames: list[tuple[float, np.ndarray]] = []
    os.makedirs(out_dir, exist_ok=True)
    for idx, ts in enumerate(timestamps_s, start=1):
        out_jpg = os.path.join(out_dir, f"frame_{idx}.jpg")
        cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-ss", f"{ts:.2f}", "-i", video_path,
            "-frames:v", "1", "-q:v", "4", out_jpg,
        ]
        subprocess.run(cmd, check=False, capture_output=True, timeout=30)
        if os.path.exists(out_jpg):
            bgr = cv2.imread(out_jpg)
            if bgr is not None:
                frames.append((ts, bgr))
    return frames


def analyze_frames(
    video_path: str,
    n: int,
    num_keyframes: int = 6,
    fallback_dur_s: float = 0.0,
) -> dict[str, Any]:
    """Extract evenly spaced keyframes and compute motion, scene variety, faces, and sharpness."""
    frame_dir = os.path.join(OUT_DIR, f"v{n:03d}")
    os.makedirs(frame_dir, exist_ok=True)

    cap = cv2.VideoCapture(video_path)
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    vid_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    vid_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    dur_s = (frame_count / fps) if (fps > 0.5 and frame_count > 0) else fallback_dur_s

    if dur_s <= 0 and _has_cmd("ffprobe"):
        res = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nk=1:nw=1", video_path],
            capture_output=True, text=True, timeout=15,
        )
        try:
            dur_s = float(res.stdout.strip())
        except ValueError:
            dur_s = fallback_dur_s

    fracs = np.linspace(0.08, 0.92, max(2, num_keyframes))
    key_ts = [round(float(f * max(dur_s, 1.0)), 2) for f in fracs]

    keyframes: list[tuple[float, np.ndarray]] = []
    probe_grays: list[np.ndarray] = []

    if cap.isOpened() and frame_count > 0:
        # Sample up to 32 motion probe frames across the clip
        n_probes = min(32, max(6, frame_count))
        probe_indices = sorted({int(x) for x in np.linspace(0, max(0, frame_count - 1), n_probes)})
        for fi in probe_indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
            ok, bgr = cap.read()
            if ok and bgr is not None:
                small = cv2.resize(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), (160, 90))
                probe_grays.append(small.astype(np.float32))

        for ts in key_ts:
            fi = min(max(0, int(round(ts * fps))) if fps > 0 else 0, max(0, frame_count - 1))
            cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
            ok, bgr = cap.read()
            if ok and bgr is not None:
                keyframes.append((ts, bgr))
    cap.release()

    if not keyframes:
        keyframes = _extract_frames_ffmpeg(video_path, key_ts, frame_dir)
        for _, bgr in keyframes:
            small = cv2.resize(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), (160, 90))
            probe_grays.append(small.astype(np.float32))

    # Visual motion energy from probe frames
    motion_vals: list[float] = []
    for i in range(1, len(probe_grays)):
        diff = np.abs(probe_grays[i] - probe_grays[i - 1])
        # Combine mean pixel delta with localized spatial activity (dampens pure static sensor noise)
        mean_diff = float(diff.mean())
        local_std = float(diff.std())
        active_pct = float((diff > 14.0).mean())
        motion_vals.append(mean_diff * 0.55 + local_std * 0.45 + active_pct * 18.0)
    motion_raw = float(np.median(motion_vals)) if motion_vals else 0.0
    motion_peak = float(np.percentile(motion_vals, 90)) if motion_vals else 0.0
    motion_score = round(min(100.0, (motion_raw * 2.1 + motion_peak * 0.9)), 1)

    # Keyframe sharpness, exposure, histograms, and face detection
    face_clf = _load_face_cascade()
    hists: list[np.ndarray] = []
    frame_paths: list[str] = []
    frame_meta: list[dict[str, Any]] = []
    faces_frames = 0
    max_faces = 0

    for idx, (ts, bgr) in enumerate(keyframes, start=1):
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        im = Image.fromarray(rgb)
        im_save = im.copy()
        im_save.thumbnail((640, 640))
        fpath = os.path.join(frame_dir, f"frame_{idx}.jpg")
        im_save.save(fpath, "JPEG", quality=84)
        frame_paths.append(fpath)

        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        sharp = float(cv2.Laplacian(cv2.resize(gray, (320, 180)), cv2.CV_64F).var())
        bright = float(gray.mean())
        hists.append(compute_hsv_hist(im))

        n_faces = 0
        if face_clf is not None:
            g_face = cv2.resize(gray, (480, max(120, int(480 * gray.shape[0] / max(1, gray.shape[1])))))
            dets = face_clf.detectMultiScale(g_face, scaleFactor=1.15, minNeighbors=5, minSize=(28, 28))
            n_faces = len(dets)
            if n_faces > 0:
                faces_frames += 1
                max_faces = max(max_faces, n_faces)

        frame_meta.append(
            {
                "idx": idx,
                "ts": ts,
                "path": fpath,
                "sharp": round(sharp, 1),
                "bright": round(bright, 1),
                "faces": n_faces,
            }
        )

    # Scene variety = mean pairwise color-histogram dissimilarity across keyframes
    if len(hists) >= 2:
        mat = np.stack(hists)
        sim = mat @ mat.T
        triu = sim[np.triu_indices(len(hists), k=1)]
        mean_dissim = float(1.0 - np.mean(triu))
        scene_variety = round(min(100.0, mean_dissim * 260.0), 1)
    else:
        scene_variety = 0.0

    face_frames_pct = round(faces_frames / max(1, len(keyframes)) * 100.0, 1)

    # Pick sharpest, well-exposed keyframe (with face bonus) as best_frame
    best_frame = None
    best_frame_path = ""
    if frame_meta:
        max_sh = max((f["sharp"] for f in frame_meta), default=1.0) or 1.0

        def _fscore(fm: dict[str, Any]) -> float:
            exp_pen = -25.0 if (fm["bright"] < 45 or fm["bright"] > 225) else 0.0
            return (fm["sharp"] / max_sh) * 60.0 + min(fm["faces"], 3) * 18.0 + exp_pen

        best_frame = max(frame_meta, key=_fscore)
        best_frame_path = os.path.join(OUT_DIR, f"v{n:03d}_best.jpg")
        shutil.copy2(best_frame["path"], best_frame_path)

    return {
        "duration_s": round(dur_s, 1),
        "width": vid_w,
        "height": vid_h,
        "fps": round(fps, 1),
        "motion_score": motion_score,
        "scene_variety": scene_variety,
        "face_frames_pct": face_frames_pct,
        "max_faces": max_faces,
        "keyframes": frame_meta,
        "best_frame_path": best_frame_path,
    }


def analyze_audio(video_path: str, n: int) -> dict[str, Any]:
    """Extract 16 kHz mono WAV via ffmpeg and compute acoustic liveliness features in pure NumPy."""
    empty: dict[str, Any] = {
        "has_audio": False,
        "audio_rms_db": -90.0,
        "audio_dynamic_db": 0.0,
        "speech_ratio": 0.0,
        "excitement_peaks": 0,
        "excitement_score": 0.0,
        "music_score": 0.0,
        "wind_noise_ratio": 0.0,
        "audio_liveliness": 0.0,
        "audio_tags": ["no audio"],
        "audio_tags_he": ["ללא שמע"],
        "waveform_bars": [0.0] * 48,
        "wav_path": "",
    }
    if not _has_cmd("ffmpeg"):
        empty["audio_tags"] = ["ffmpeg missing"]
        empty["audio_tags_he"] = ["ניתוח שמע לא זמין"]
        return empty

    wav_dir = os.path.join(OUT_DIR, f"v{n:03d}")
    os.makedirs(wav_dir, exist_ok=True)
    wav_path = os.path.join(wav_dir, "audio.wav")

    res = subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", video_path, "-vn", "-ac", "1", "-ar", "16000",
            "-t", "180",  # cap analysis at first 3 minutes for speed
            "-f", "wav", wav_path,
        ],
        capture_output=True, text=True, timeout=60,
    )
    if res.returncode != 0 or not os.path.exists(wav_path) or os.path.getsize(wav_path) < 1024:
        if os.path.exists(wav_path):
            os.remove(wav_path)
        return empty

    try:
        with wave.open(wav_path, "rb") as wf:
            sr = wf.getframerate()
            n_frames = wf.getnframes()
            pcm = np.frombuffer(wf.readframes(n_frames), dtype=np.int16).astype(np.float32) / 32768.0
    except Exception:
        return empty

    if len(pcm) < sr // 4:
        return empty

    # Frame analysis: 50 ms window, 25 ms hop
    win = int(sr * 0.05)
    hop = int(sr * 0.025)
    n_win = max(1, (len(pcm) - win) // hop + 1)
    if n_win < 4:
        return empty

    # Vectorized framing via stride_tricks
    shape = (n_win, win)
    strides = (pcm.strides[0] * hop, pcm.strides[0])
    frames = np.lib.stride_tricks.as_strided(pcm, shape=shape, strides=strides)
    hann = np.hanning(win).astype(np.float32)
    windowed = frames * hann[None, :]

    rms = np.sqrt(np.mean(frames ** 2, axis=1) + 1e-10)
    rms_db = 20.0 * np.log10(rms + 1e-10)

    spec = np.abs(np.fft.rfft(windowed, axis=1)) ** 2 + 1e-12
    freqs = np.fft.rfftfreq(win, d=1.0 / sr)

    total_e = np.sum(spec, axis=1)
    sub_e = np.sum(spec[:, freqs < 180.0], axis=1) / total_e
    voice_e = np.sum(spec[:, (freqs >= 300.0) & (freqs <= 3400.0)], axis=1) / total_e
    high_e = np.sum(spec[:, (freqs > 3400.0) & (freqs <= 7500.0)], axis=1) / total_e

    # Spectral flatness (Wiener entropy): 0 = pure harmonic/tonal, 1 = white noise
    mid_spec = spec[:, (freqs >= 150.0) & (freqs <= 6000.0)]
    flatness = np.exp(np.mean(np.log(mid_spec), axis=1)) / (np.mean(mid_spec, axis=1) + 1e-12)

    active = rms_db > -44.0
    active_ratio = float(np.mean(active))
    mean_db = float(np.mean(rms_db[active])) if np.any(active) else float(np.mean(rms_db))
    p20 = float(np.percentile(rms_db, 20))
    p95 = float(np.percentile(rms_db, 95))
    dynamic_db = max(0.0, round(p95 - p20, 1))

    # Syllable-rate envelope modulation (3–8 Hz on 40 Hz frame rate -> speech/laughter signature!)
    env = rms - np.mean(rms)
    if len(env) >= 32:
        env_spec = np.abs(np.fft.rfft(env * np.hanning(len(env)))) ** 2 + 1e-12
        env_freqs = np.fft.rfftfreq(len(env), d=hop / sr)
        syllable_mod = float(
            np.sum(env_spec[(env_freqs >= 2.5) & (env_freqs <= 8.5)]) / (np.sum(env_spec[env_freqs >= 0.5]) + 1e-12)
        )
    else:
        syllable_mod = 0.0

    # Speech / voice activity frames
    speech_mask = active & (voice_e >= 0.40) & (sub_e < 0.55) & (flatness < 0.48)
    speech_ratio = round(float(np.mean(speech_mask)), 3)

    # Wind / rumble / flat hiss frames
    wind_mask = active & ((sub_e >= 0.56) | ((flatness >= 0.52) & (voice_e < 0.35)))
    wind_ratio = round(float(np.mean(wind_mask)), 3)

    # Excitement / laughter / cheering bursts: sharp vocal+high energy spikes above local floor
    med_db = float(np.median(rms_db))
    burst_mask = (rms_db > max(med_db + 5.5, -30.0)) & ((voice_e + high_e) >= 0.48) & (sub_e < 0.50)
    # Count distinct contiguous burst clusters (>= 2 frames, separated by gaps)
    peaks = 0
    in_burst = False
    burst_len = 0
    for b in burst_mask:
        if b:
            burst_len += 1
            if not in_burst and burst_len >= 2:
                peaks += 1
                in_burst = True
        else:
            in_burst = False
            burst_len = 0
    dur_audio = len(pcm) / sr
    peaks_per_10s = peaks / max(dur_audio / 10.0, 0.6)
    excitement_score = round(min(100.0, peaks_per_10s * 24.0 + syllable_mod * 42.0 + max(0.0, dynamic_db - 8.0) * 1.6), 1)

    # Music / singing score: sustained tonal/harmonic mid-band frames
    tonal_mask = active & (flatness < 0.22) & (voice_e >= 0.25) & (sub_e < 0.55)
    tonal_ratio = float(np.mean(tonal_mask))
    music_score = round(min(100.0, tonal_ratio * 115.0 if active_ratio > 0.35 else tonal_ratio * 60.0), 1)

    # Composite audio liveliness (0..100)
    dyn_pts = min(22.0, max(0.0, dynamic_db - 4.0) * 1.1)
    audio_live = (
        speech_ratio * 42.0
        + excitement_score * 0.36
        + music_score * 0.22
        + dyn_pts
        - wind_ratio * 32.0
    )
    if active_ratio < 0.08:
        audio_live *= 0.25
    audio_live = round(max(0.0, min(100.0, audio_live)), 1)

    # Human-readable acoustic tags (EN + HE)
    tags_en: list[str] = []
    tags_he: list[str] = []
    if active_ratio < 0.08 or mean_db < -42.0:
        tags_en.append("quiet")
        tags_he.append("שקט")
    else:
        if peaks >= 2 and excitement_score >= 45.0:
            tags_en.append("laughter / cheering")
            tags_he.append("צחוק והתלהבות")
        if speech_ratio >= 0.22:
            tags_en.append("voices")
            tags_he.append("קולות ודיבור")
        if music_score >= 48.0:
            tags_en.append("music / singing")
            tags_he.append("מוזיקה / שירה")
        if wind_ratio >= 0.38:
            tags_en.append("windy")
            tags_he.append("רוח / רעש רקע")
        if not tags_en:
            tags_en.append("ambient sound")
            tags_he.append("צלילי רקע")

    # 48-bar normalized waveform for strip visualization
    n_bars = 48
    chunks = np.array_split(rms, n_bars)
    bar_vals = [float(np.sqrt(np.mean(c ** 2))) if len(c) else 0.0 for c in chunks]
    max_bar = max(bar_vals) or 1e-6
    waveform_bars = [round(v / max_bar, 3) for v in bar_vals]

    return {
        "has_audio": True,
        "audio_rms_db": round(mean_db, 1),
        "audio_dynamic_db": dynamic_db,
        "speech_ratio": speech_ratio,
        "syllable_mod": round(syllable_mod, 3),
        "excitement_peaks": peaks,
        "excitement_score": excitement_score,
        "music_score": music_score,
        "wind_noise_ratio": wind_ratio,
        "audio_liveliness": audio_live,
        "audio_tags": tags_en,
        "audio_tags_he": tags_he,
        "waveform_bars": waveform_bars,
        "wav_path": wav_path,
    }


def transcribe_audio(wav_path: str) -> tuple[str, str]:
    """Optional local ASR transcription (mlx-whisper on Apple Silicon -> faster-whisper -> whisper CLI)."""
    if not wav_path or not os.path.exists(wav_path):
        return "", ""
    # 1. Apple Silicon mlx-whisper Python package (fastest on macOS M-series)
    try:
        import mlx_whisper  # type: ignore

        res = mlx_whisper.transcribe(wav_path, path_or_hf_repo="mlx-community/whisper-tiny")
        text = str((res or {}).get("text") or "").strip()
        lang = str((res or {}).get("language") or "")
        if text:
            return text[:180], lang
    except Exception:
        pass
    # 2. Apple Silicon mlx_whisper CLI
    if _has_cmd("mlx_whisper"):
        out_dir = os.path.dirname(wav_path)
        res = subprocess.run(
            ["mlx_whisper", wav_path, "--output-format", "txt", "--output-dir", out_dir],
            capture_output=True, text=True, timeout=120,
        )
        txt_path = os.path.splitext(wav_path)[0] + ".txt"
        if res.returncode == 0 and os.path.exists(txt_path):
            text = " ".join(open(txt_path, encoding="utf-8").read().split())
            if text:
                return text[:180], ""
    # 3. Python faster_whisper
    try:
        from faster_whisper import WhisperModel  # type: ignore

        model = WhisperModel("tiny", device="cpu", compute_type="int8")
        segments, info = model.transcribe(wav_path, beam_size=1)
        text = " ".join(seg.text.strip() for seg in segments).strip()
        return text[:180], str(getattr(info, "language", "") or "")
    except Exception:
        pass
    # 4. openai-whisper CLI
    if _has_cmd("whisper"):
        out_dir = os.path.dirname(wav_path)
        res = subprocess.run(
            ["whisper", wav_path, "--model", "tiny", "--output_format", "txt", "--output_dir", out_dir],
            capture_output=True, text=True, timeout=120,
        )
        txt_path = os.path.splitext(wav_path)[0] + ".txt"
        if res.returncode == 0 and os.path.exists(txt_path):
            text = " ".join(open(txt_path, encoding="utf-8").read().split())
            return text[:180], ""
    return "", ""


def compute_liveliness(
    visual: dict[str, Any],
    audio: dict[str, Any],
    dur_s: float,
    gp_starred: bool = False,
    gp_starred_by: list[str] | None = None,
) -> tuple[float, str, str, str]:
    """Compute composite liveliness score (0..100) and tier labels (tier_key, label_en, label_he)."""
    vis_score = (
        float(visual.get("motion_score", 0.0)) * 0.45
        + float(visual.get("scene_variety", 0.0)) * 0.30
        + float(visual.get("face_frames_pct", 0.0)) * 0.25
    )
    vis_score = min(100.0, vis_score)

    if audio.get("has_audio"):
        base = float(audio.get("audio_liveliness", 0.0)) * 0.44 + vis_score * 0.44
    else:
        base = vis_score * 0.72

    # Sweet-spot duration bonus (ideal QR clip: 5–45 seconds)
    if 5.0 <= dur_s <= 45.0:
        dur_pts = 12.0
    elif (3.0 <= dur_s < 5.0) or (45.0 < dur_s <= 90.0):
        dur_pts = 8.0
    elif dur_s > 90.0:
        dur_pts = 5.0
    else:
        dur_pts = 2.0

    star_pts = 0.0
    if gp_starred:
        star_pts = 20.0 if len(gp_starred_by or []) >= 2 else 15.0

    score = round(max(0.0, min(100.0, base + dur_pts + star_pts)), 1)
    if score >= 68.0 or (gp_starred and score >= 52.0):
        return score, "top", "Top lively pick", "מומלץ ביותר"
    if score >= 44.0:
        return score, "lively", "Lively clip", "קליפ חי ודינמי"
    if score >= 24.0:
        return score, "calm", "Scenic / calm", "נוף / רגוע"
    return score, "quiet", "Quiet / weak", "שקט / חלש"


def _load_sections_map() -> tuple[dict[str, tuple[str, str]], list[tuple[str, str, str, list[str]]]]:
    """Optionally load SECTIONS from album_config.py so suggested Hebrew titles match the book's exact place names."""
    try:
        sys.path.insert(0, os.getcwd())
        import album_config as C  # type: ignore

        secs = list(getattr(C, "SECTIONS", []) or [])
        return ({s[0]: (s[1], s[2]) for s in secs}, secs)
    except Exception:
        return {}, []


def _short_place_he(raw_place: str, sec_id: str, sec_map: dict[str, tuple[str, str]], sec_list: list[tuple]) -> tuple[str, str]:
    """Resolve concise Hebrew & English place name for a video."""
    if sec_id and sec_id in sec_map:
        he, en = sec_map[sec_id]
        # Strip long subtitles after – or ·
        return he.split("–")[0].split("·")[0].strip()[:22], en.split("–")[0].split("·")[0].strip()[:22]
    p = (raw_place or "").strip()
    pl = p.lower()
    best_match = None
    for _, he, en, kws in sec_list:
        for kw in kws:
            if kw.lower() in pl:
                if best_match is None or len(kw) > best_match[0]:
                    best_match = (len(kw), he, en)
    if best_match:
        _, he, en = best_match
        return he.split("–")[0].split("·")[0].strip()[:22], en.split("–")[0].split("·")[0].strip()[:22]
    clean = p.split("–")[0].split("(")[0].strip()[:22]
    return clean, clean


def suggest_titles(
    item: dict[str, Any],
    note: dict[str, Any],
    visual: dict[str, Any],
    audio: dict[str, Any],
    transcript: str,
    sec_map: dict[str, tuple[str, str]],
    sec_list: list[tuple],
) -> tuple[str, str, str]:
    """Generate concise, accurate baseline Hebrew & English QR titles from visual + audio + place context.

    Returns (suggested_title_he, suggested_title_en, title_basis).
    """
    place_raw = note.get("place") or (item.get("geo") or {}).get("name") or ""
    scene_raw = (note.get("scene") or item.get("description") or "").strip()
    sec_id = item.get("sec") or note.get("sec") or ""
    place_he, place_en = _short_place_he(place_raw, sec_id, sec_map, sec_list)
    scene_l = f"{scene_raw} {place_raw} {transcript}".lower()

    # Activity cue detection from scene keywords + audio + faces + motion
    activity_he = ""
    activity_en = ""
    basis_parts: list[str] = []

    keyword_rules = [
        (["pool", "swim", "splash", "water", "beach", "sea", "lake", "river", "waterfall", "בריכה", "מים", "ים", "מפל"],
         "שכשוך ומים", "Water fun"),
        (["dance", "dancing", "concert", "sing", "song", "music", "band", "רוקד", "שיר", "מוזיקה"],
         "מוזיקה וריקודים", "Music & dancing"),
        (["hike", "trail", "climb", "summit", "peak", "mountain", "cable car", "gondola", "רכבל", "פסגה", "טיול"],
         "בדרך לפסגה", "On the trail"),
        (["boat", "kayak", "ferry", "cruise", "ship", "סירה", "שייט", "קיאק"],
         "שייט", "Boat ride"),
        (["sunset", "sunrise", "שקיעה", "זריחה"],
         "שקיעה", "Sunset"),
        (["animal", "bear", "deer", "dolphin", "whale", "bird", "monkey", "horse", "dog", "כלב", "חיות"],
         "מפגש עם חיות", "Wildlife moment"),
        (["food", "dinner", "ice cream", "eat", "cafe", "pizza", "אוכל", "גלידה", "ארוחה"],
         "טעימות", "Food moment"),
        (["jump", "run", "slide", "play", "swing", "קפיצ", "משחק", "מגלש"],
         "משחקים ואקשן", "Play & action"),
    ]
    for kws, he_act, en_act in keyword_rules:
        if any(kw in scene_l for kw in kws):
            activity_he, activity_en = he_act, en_act
            basis_parts.append(f"scene:{en_act.lower()}")
            break

    if not activity_he:
        if audio.get("music_score", 0) >= 48.0:
            activity_he, activity_en = "מוזיקה חיה", "Live music"
            basis_parts.append("audio:music")
        elif audio.get("excitement_peaks", 0) >= 2 and audio.get("excitement_score", 0) >= 45.0:
            if visual.get("face_frames_pct", 0) >= 25.0:
                activity_he, activity_en = "צחוקים והתלהבות", "Laughs & cheers"
            else:
                activity_he, activity_en = "רגע מלא אקשן", "Lively moment"
            basis_parts.append("audio:excitement")
        elif audio.get("speech_ratio", 0) >= 0.25 and visual.get("face_frames_pct", 0) >= 25.0:
            activity_he, activity_en = "רגע משפחתי", "Family moment"
            basis_parts.append("audio:voices+faces")
        elif visual.get("motion_score", 0) >= 48.0:
            activity_he, activity_en = "תנועה ואקשן", "Action clip"
            basis_parts.append("visual:motion")
        else:
            activity_he, activity_en = "נוף ואווירה", "Scenic view"
            basis_parts.append("visual:scenic")

    # Combine concisely with place name (<= 26 chars for clean next-to-QR print label)
    if place_he:
        has_he = any("\u0590" <= ch <= "\u05ff" for ch in place_he)
        if has_he:
            prep = "ב" if not place_he.startswith("ב") else ""
            cand_he = f"{activity_he} {prep}{place_he}"
            if len(cand_he) > 26:
                cand_he = f"{activity_he.split()[0]} {prep}{place_he}"
            title_he = cand_he[:28].strip()
        else:
            title_he = f"{activity_he} · {place_he}"[:28].strip()
    else:
        title_he = activity_he

    title_en = f"{activity_en} — {place_en}"[:32].strip() if place_en else activity_en
    if transcript:
        basis_parts.append("asr")
    return title_he, title_en, ", ".join(basis_parts)


def render_storyboard_strip(
    n: int,
    keyframes: list[dict[str, Any]],
    waveform_bars: list[float],
    liveliness_score: float,
    tier_en: str,
    dur_s: float,
    audio_tags: list[str],
    gp_starred: bool,
) -> str:
    """Render a 3x2 multi-frame storyboard JPEG with timestamps + audio waveform bar at bottom."""
    if not keyframes:
        return ""
    COLS, ROWS = 3, 2
    TW, TH = 320, 180
    BAR_H = 74
    W, H = COLS * TW, ROWS * TH + BAR_H
    canvas = Image.new("RGB", (W, H), (15, 23, 42))
    draw = ImageDraw.Draw(canvas)
    font_ts = load_font(16)
    font_hdr = load_font(18)
    font_sm = load_font(14)

    for idx, fm in enumerate(keyframes[: COLS * ROWS]):
        if not os.path.exists(fm["path"]):
            continue
        im = Image.open(fm["path"]).convert("RGB")
        im.thumbnail((TW - 4, TH - 4))
        cx, cy = (idx % COLS) * TW, (idx // COLS) * TH
        canvas.paste(im, (cx + (TW - im.width) // 2, cy + (TH - im.height) // 2))
        t = fm["ts"]
        ts_str = f"{int(t // 60)}:{int(t % 60):02d}"
        draw.rectangle([cx + 4, cy + 4, cx + 62, cy + 28], fill=(0, 0, 0))
        draw.text((cx + 10, cy + 6), ts_str, fill=(255, 220, 0), font=font_ts)
        if fm.get("faces", 0) > 0:
            ftxt = f"{fm['faces']}F"
            draw.rectangle([cx + TW - 40, cy + 4, cx + TW - 4, cy + 28], fill=(4, 120, 87))
            draw.text((cx + TW - 34, cy + 6), ftxt, fill=(255, 255, 255), font=font_ts)

    # Bottom audio waveform & telemetry strip
    by0 = ROWS * TH
    draw.rectangle([0, by0, W, H], fill=(11, 17, 30))
    draw.line([0, by0, W, by0], fill=(51, 65, 85), width=2)

    dur_str = f"{int(dur_s // 60)}:{int(dur_s % 60):02d}"
    star_str = " ★GP" if gp_starred else ""
    hdr = f"#{n} ({dur_str}){star_str}  |  Liveliness {liveliness_score:.0f}/100 ({tier_en})  |  {', '.join(audio_tags)}"
    draw.text((12, by0 + 8), hdr[:95], fill=(248, 250, 252), font=font_hdr)

    # Draw 48 waveform bars on the lower half of the telemetry strip
    wx0, wx1 = 12, W - 12
    wy_base = H - 10
    max_bh = 30
    bw = max(4, (wx1 - wx0) // max(1, len(waveform_bars)) - 2)
    bar_color = (16, 185, 129) if liveliness_score >= 68 else ((245, 158, 11) if liveliness_score >= 44 else (100, 116, 139))
    for i, amp in enumerate(waveform_bars):
        x = wx0 + int(i * (wx1 - wx0) / max(1, len(waveform_bars)))
        bh = max(2, int(round(amp * max_bh)))
        draw.rectangle([x, wy_base - bh, x + bw, wy_base], fill=bar_color)

    out_path = os.path.join(OUT_DIR, f"v{n:03d}_strip.jpg")
    canvas.save(out_path, "JPEG", quality=84)
    return out_path


def analyze_single_video(
    item: dict[str, Any],
    note: dict[str, Any],
    sec_map: dict[str, tuple[str, str]],
    sec_list: list[tuple],
    *,
    video_dir: str = "videos",
    cookies: str | None = None,
    num_keyframes: int = 6,
    do_transcribe: bool = False,
) -> dict[str, Any]:
    """Run full multi-frame + audio analysis on one candidate video item."""
    n = int(item["n"])
    dur_hint = float(item.get("video_dur_s") or 0.0)
    gp_starred = bool(item.get("gp_starred"))
    gp_starred_by = list(item.get("gp_starred_by") or [])

    vid_path, fetch_status = fetch_video(item, video_dir=video_dir, cookies=cookies)
    if not vid_path:
        # Graceful fallback when video stream is unreachable: preserve metadata and flag status
        score = round(min(100.0, 25.0 + (20.0 if gp_starred else 0.0)), 1)
        t_he, t_en, basis = suggest_titles(
            item, note, {"motion_score": 0, "face_frames_pct": 0}, {"has_audio": False}, "", sec_map, sec_list
        )
        return {
            "n": n,
            "analyzed": False,
            "fetch_status": fetch_status,
            "duration_s": dur_hint,
            "gp_starred": gp_starred,
            "gp_starred_by": gp_starred_by,
            "liveliness_score": score,
            "liveliness_tier": "top" if gp_starred else "calm",
            "liveliness_label_en": "Starred (video not downloaded)" if gp_starred else "Thumbnail only",
            "liveliness_label_he": "מועדף בגוגל (טרם הורד)" if gp_starred else "תצוגה מוקדמת בלבד",
            "audio_tags": ["not downloaded"],
            "audio_tags_he": ["טרם נותח"],
            "suggested_title_he": t_he,
            "suggested_title_en": t_en,
            "title_basis": basis,
            "transcript": "",
            "strip_path": "",
            "best_frame_path": "",
        }

    visual = analyze_frames(vid_path, n, num_keyframes=num_keyframes, fallback_dur_s=dur_hint)
    audio = analyze_audio(vid_path, n)
    dur_s = visual["duration_s"] or dur_hint

    transcript, transcript_lang = ("", "")
    if do_transcribe and audio.get("wav_path"):
        transcript, transcript_lang = transcribe_audio(audio["wav_path"])

    score, tier, lbl_en, lbl_he = compute_liveliness(
        visual, audio, dur_s, gp_starred=gp_starred, gp_starred_by=gp_starred_by
    )
    t_he, t_en, basis = suggest_titles(item, note, visual, audio, transcript, sec_map, sec_list)
    strip_path = render_storyboard_strip(
        n,
        visual["keyframes"],
        audio["waveform_bars"],
        score,
        lbl_en,
        dur_s,
        audio["audio_tags"],
        gp_starred,
    )

    return {
        "n": n,
        "analyzed": True,
        "fetch_status": fetch_status,
        "video_path": vid_path,
        "duration_s": dur_s,
        "gp_starred": gp_starred,
        "gp_starred_by": gp_starred_by,
        "liveliness_score": score,
        "liveliness_tier": tier,
        "liveliness_label_en": lbl_en,
        "liveliness_label_he": lbl_he,
        "motion_score": visual["motion_score"],
        "scene_variety": visual["scene_variety"],
        "face_frames_pct": visual["face_frames_pct"],
        "max_faces": visual["max_faces"],
        "has_audio": audio["has_audio"],
        "audio_liveliness": audio["audio_liveliness"],
        "audio_rms_db": audio["audio_rms_db"],
        "audio_dynamic_db": audio["audio_dynamic_db"],
        "speech_ratio": audio["speech_ratio"],
        "excitement_peaks": audio["excitement_peaks"],
        "excitement_score": audio["excitement_score"],
        "music_score": audio["music_score"],
        "wind_noise_ratio": audio["wind_noise_ratio"],
        "audio_tags": audio["audio_tags"],
        "audio_tags_he": audio["audio_tags_he"],
        "waveform_bars": audio["waveform_bars"],
        "transcript": transcript,
        "transcript_lang": transcript_lang,
        "suggested_title_he": t_he,
        "suggested_title_en": t_en,
        "title_basis": basis,
        "strip_path": strip_path,
        "best_frame_path": visual["best_frame_path"],
        "keyframes": [
            {"idx": f["idx"], "ts": f["ts"], "path": f["path"], "faces": f["faces"]}
            for f in visual["keyframes"]
        ],
    }


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Multi-frame + audio analysis for candidate trip videos.")
    p.add_argument("--only", default="", help="Comma-separated video # numbers to analyze (e.g. 14,27,55)")
    p.add_argument("--min-dur", type=float, default=1.5, help="Skip tiny clips shorter than this in seconds (default: 1.5)")
    p.add_argument("--max-videos", type=int, default=0, help="Limit analysis to top N candidate videos (0 = all)")
    p.add_argument("--frames", type=int, default=6, help="Keyframes per video storyboard (default: 6)")
    p.add_argument("--video-dir", default="videos", help="Directory containing/caching local video files (default: videos)")
    p.add_argument("--cookies", default="", help="Optional Netscape cookies.txt for authenticated video downloads")
    p.add_argument("--transcribe", action="store_true", help="Run local Whisper ASR on extracted audio if installed")
    p.add_argument("--force", action="store_true", help="Re-analyze videos even if already present in video_report.json")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if not os.path.exists("items.json"):
        sys.exit("items.json not found — run fetch_album.py first from the album folder.")

    rows = json.load(open("items.json", encoding="utf-8"))
    notes: dict[int, dict[str, Any]] = {}
    for f in sorted(glob.glob("notes/part*.json")):
        for x in json.load(open(f, encoding="utf-8")):
            notes[int(x["n"])] = x
    if os.path.exists("plan.json"):
        plan_photos = {int(p["n"]): p for p in json.load(open("plan.json", encoding="utf-8")).get("photos", [])}
        for r in rows:
            pp = plan_photos.get(int(r["n"]))
            if pp and pp.get("sec"):
                r["sec"] = pp["sec"]

    sec_map, sec_list = _load_sections_map()
    os.makedirs(OUT_DIR, exist_ok=True)
    report_path = os.path.join(OUT_DIR, "video_report.json")
    existing: dict[int, dict[str, Any]] = {}
    if os.path.exists(report_path) and not args.force:
        try:
            prev = json.load(open(report_path, encoding="utf-8"))
            for v in prev.get("videos", []):
                if v.get("analyzed"):
                    existing[int(v["n"])] = v
        except Exception:
            pass

    only_set = {int(x.strip()) for x in args.only.split(",") if x.strip().isdigit()} if args.only else set()
    videos = [
        r for r in rows
        if (r.get("is_video") or float(r.get("video_dur_s") or 0) > 0)
        and (not only_set or int(r["n"]) in only_set)
        and (only_set or float(r.get("video_dur_s") or 0) == 0 or float(r.get("video_dur_s") or 0) >= args.min_dur)
    ]
    # Prioritize GP-starred videos first when --max-videos caps the batch
    videos.sort(key=lambda r: (not bool(r.get("gp_starred")), int(r["n"])))
    if args.max_videos and args.max_videos > 0:
        videos = videos[: args.max_videos]

    if not videos:
        print("No candidate videos found to analyze.")
        return

    cookies_path = os.path.abspath(args.cookies) if args.cookies else None
    results: dict[int, dict[str, Any]] = dict(existing)

    for idx, item in enumerate(videos, start=1):
        n = int(item["n"])
        if n in existing and not args.force:
            print(f"[{idx}/{len(videos)}] #{n}: cached (liveliness {existing[n]['liveliness_score']}/100)")
            continue
        res = analyze_single_video(
            item,
            notes.get(n, {}),
            sec_map,
            sec_list,
            video_dir=args.video_dir,
            cookies=cookies_path,
            num_keyframes=args.frames,
            do_transcribe=args.transcribe,
        )
        results[n] = res
        star_s = " ★" if res["gp_starred"] else ""
        print(
            f"[{idx}/{len(videos)}] #{n}{star_s} ({res['duration_s']:.1f}s, {res['fetch_status']}): "
            f"liveliness {res['liveliness_score']:.0f}/100 [{res['liveliness_tier']}] "
            f"tags={res['audio_tags']} -> title_he=\"{res['suggested_title_he']}\""
        )

    ranked = sorted(results.values(), key=lambda v: (-float(v.get("liveliness_score", 0)), int(v["n"])))
    for rank_i, v in enumerate(ranked, start=1):
        v["liveliness_rank"] = rank_i

    report = {
        "schema_version": 2,
        "total_videos": len(ranked),
        "analyzed_count": sum(1 for v in ranked if v.get("analyzed")),
        "top_picks": [v["n"] for v in ranked if v.get("liveliness_tier") == "top"],
        "videos": ranked,
    }
    json.dump(report, open(report_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    print(f"\nSaved {report_path} ({report['analyzed_count']}/{report['total_videos']} clips analyzed).")
    if ranked:
        print("Top liveliest clips:")
        for v in ranked[:10]:
            star = " ★" if v.get("gp_starred") else ""
            print(
                f"  #{v['n']:>3}{star} · {v['liveliness_score']:4.0f}/100 ({v['liveliness_tier']:6s}) · "
                f"{v['duration_s']:4.1f}s · {', '.join(v.get('audio_tags', []))} · "
                f"HE: \"{v.get('suggested_title_he', '')}\"  [strip: {v.get('strip_path', '')}]"
            )


if __name__ == "__main__":
    main()
