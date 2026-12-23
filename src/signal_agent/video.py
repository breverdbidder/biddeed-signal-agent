"""Assemble card PNGs + narration WAV into the final narrated MP4.

Each card becomes a segment whose duration equals its narration turn
(measured from the generated WAV via speech-to-text timings when available,
otherwise estimated at ~13 chars/sec). Property aerials get a slow
Ken Burns push-in (the 'bird's-eye dive' from logan-view, done in ffmpeg);
text cards use a slow-motion stretch. Audio = narration over the original
music bed at low volume, loudnorm -16 LUFS (repo standard).
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

FPS = 24
W, H = 720, 1280


def _run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def probe_duration(path: str | Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)], check=True, capture_output=True, text=True)
    return float(out.stdout.strip())


def segment_durations(narration_wav: str | Path, n_segments: int,
                      transcript_json: str | Path | None = None) -> list[float]:
    """Per-segment durations anchored to narration turn cues in ASR timings.

    Turn starts are found by cue phrases ("Card two is case ...", "The
    closing card says", ...). Anchoring to cues keeps each card on screen
    for exactly its spoken turn; an even split drifts badly when turns
    differ in length (verified live: ~10s drift on Prototype 001 aerial).
    Falls back to the equal-proportion split when cues are not found.
    """
    total = probe_duration(narration_wav)
    if transcript_json and Path(transcript_json).exists():
        data = json.loads(Path(transcript_json).read_text())
        segs = data.get("segments") or []
        if segs:
            cues = _cue_boundaries(segs, n_segments)
            if cues is not None and len(cues) == n_segments - 1:
                bounds = [0.0] + cues + [total]
                durations = [max(1.0, bounds[i + 1] - bounds[i])
                             for i in range(n_segments)]
                scale = total / sum(durations)
                return [d * scale for d in durations]
            # Fallback: equal-proportion split across ASR segments.
            bounds = [0.0]
            per = len(segs) / n_segments
            for i in range(1, n_segments):
                idx = min(len(segs) - 1, int(round(i * per)))
                bounds.append(float(segs[idx].get("start", 0.0)))
            bounds.append(total)
            durations = [max(1.0, bounds[i + 1] - bounds[i]) for i in range(n_segments)]
            scale = total / sum(durations)
            return [d * scale for d in durations]
    return [total / n_segments] * n_segments


def _cue_boundaries(segs: list[dict], n_segments: int) -> list[float] | None:
    """Start times of narration turns 1..n-1 (property cards + closing)."""
    import re

    card_starts = [
        float(s["start"]) for s in segs
        if re.match(r"\s*Card\s+(two|three|four|five|six|seven|eight|nine|ten)\b",
                    s.get("text", ""), re.IGNORECASE)
    ]
    closing = [
        float(s["start"]) for s in segs
        if "closing card" in s.get("text", "").lower()
    ]
    starts = card_starts + closing
    if len(starts) == n_segments - 1:
        return starts
    return None


def make_segment(card_png: str | Path, duration: float, out_path: str | Path,
                 ken_burns: bool = False) -> Path:
    """One card -> one segment MP4 at 24fps, 720x1280."""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    if ken_burns:
        # Gentle push-in 1.0 -> 1.06: motion without cropping card headers.
        frames = max(2, int(duration * FPS))
        vf = (f"scale=1440:2560,zoompan=z='1+0.06*on/{frames}':"
              f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=720x1280:fps={FPS}")
    else:
        vf = f"scale=720:1280,fps={FPS}"
    _run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(card_png),
          "-vf", vf, "-t", f"{duration:.3f}", "-c:v", "libx264",
          "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", str(out)])
    return out


def assemble(card_pngs: list[str | Path], durations: list[float],
             narration_wav: str | Path, music_wav: str | Path | None,
             out_path: str | Path, work_dir: str | Path,
             ken_burns_flags: list[bool] | None = None) -> Path:
    """Build segments, concat, and mux narration (+ music bed) underneath."""
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    ken_burns_flags = ken_burns_flags or [False] * len(card_pngs)
    segs: list[Path] = []
    for i, (png, dur) in enumerate(zip(card_pngs, durations)):
        seg = make_segment(png, dur, work / f"seg{i:02d}.mp4",
                           ken_burns=ken_burns_flags[i])
        segs.append(seg)
    list_file = work / "concat.txt"
    list_file.write_text("".join(f"file '{s.resolve()}'\n" for s in segs))
    retimed = work / "video_retimed.mp4"
    _run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
          "-i", str(list_file), "-c:v", "libx264", "-preset", "medium",
          "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS), str(retimed)])

    total = probe_duration(narration_wav)
    inputs = ["-i", str(retimed), "-i", str(narration_wav)]
    if music_wav:
        bed = work / "music_bed.wav"
        _run(["ffmpeg", "-y", "-v", "error", "-stream_loop", "20", "-i", str(music_wav),
              "-t", f"{total:.3f}", "-af", "volume=0.12", str(bed)])
        inputs += ["-i", str(bed)]
        fc = ("[1:a]volume=1.0[voice];[2:a]volume=1.0[mus];"
              "[voice][mus]amix=inputs=2:duration=first:normalize=0,"
              "loudnorm=I=-16:TP=-1.5:LRA=11[a]")
    else:
        fc = "[1:a]loudnorm=I=-16:TP=-1.5:LRA=11[a]"
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    _run(["ffmpeg", "-y", "-v", "error", *inputs,
          "-filter_complex", fc, "-map", "0:v", "-map", "[a]",
          "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
          "-movflags", "+faststart", str(out)])
    return out
