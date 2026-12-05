import os
import subprocess
import uuid
from dataclasses import dataclass, field
from typing import List, Tuple

import numpy as np

from paths import get_ffmpeg_path


SAMPLE_RATE = 48000


@dataclass
class Clip:
    id: str
    src_start: float   # seconds in track's source buffer
    src_end: float     # seconds in track's source buffer
    tl_start: float    # seconds on timeline
    label: str = ""

    @property
    def duration(self) -> float:
        return max(0.0, self.src_end - self.src_start)

    @property
    def tl_end(self) -> float:
        return self.tl_start + self.duration

    def clone(self) -> "Clip":
        return Clip(
            id=self.id,
            src_start=self.src_start,
            src_end=self.src_end,
            tl_start=self.tl_start,
            label=self.label,
        )


@dataclass
class Track:
    id: str
    name: str
    source_path: str = ""
    samples: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.float32))
    clips: List[Clip] = field(default_factory=list)
    volume_db: float = 0.0
    muted: bool = False
    solo: bool = False
    peaks_256: np.ndarray = field(default_factory=lambda: np.zeros((0, 2), dtype=np.float32))
    peaks_2048: np.ndarray = field(default_factory=lambda: np.zeros((0, 2), dtype=np.float32))

    def rebuild_peaks(self):
        def make_peaks(arr: np.ndarray, block: int) -> np.ndarray:
            n = len(arr) // block
            if n == 0:
                return np.zeros((0, 2), dtype=np.float32)
            reshaped = arr[: n * block].reshape(n, block)
            return np.stack([reshaped.min(axis=1), reshaped.max(axis=1)], axis=1)

        self.peaks_256 = make_peaks(self.samples, 256)
        self.peaks_2048 = make_peaks(self.samples, 2048)

    def clone_meta(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "source_path": self.source_path,
            "volume_db": self.volume_db,
            "muted": self.muted,
            "solo": self.solo,
            "clips": [
                {
                    "id": c.id,
                    "src_start": c.src_start,
                    "src_end": c.src_end,
                    "tl_start": c.tl_start,
                    "label": c.label,
                }
                for c in self.clips
            ],
        }


@dataclass
class MasteringSettings:
    highpass_hz: float = 0.0           # 0 = off
    noise_reduction_db: float = 0.0    # 0 = off
    de_breath_enabled: bool = False
    de_breath_thresh_db: float = -33.0
    sub_bass_db: float = 0.0           # 60 Hz
    bass_warmth_db: float = 0.0        # 110 Hz
    body_db: float = 0.0               # 220 Hz
    mud_cut_db: float = 0.0            # 450 Hz
    presence_db: float = 0.0           # 3200 Hz
    air_db: float = 0.0                # 8500 Hz
    de_esser: float = 0.0              # 0.0 - 1.0
    compressor: float = 0.0            # 0.0 - 1.0
    limiter_enabled: bool = False
    limiter_ceiling_db: float = -3.0   # Peak ceiling (-12 to -0.5 dB)
    output_gain_db: float = 0.0        # -12 to +18 dB
    loudnorm_enabled: bool = False
    target_lufs: float = -14.0


BUILTIN_PRESETS = {
    "Flat / Original (Default)": MasteringSettings(),
    "YouTube Recap (Warm & Crisp)": MasteringSettings(
        highpass_hz=60.0,
        noise_reduction_db=18.0,
        de_breath_enabled=True,
        de_breath_thresh_db=-34.0,
        sub_bass_db=1.5,
        bass_warmth_db=3.5,
        body_db=1.0,
        mud_cut_db=-1.5,
        presence_db=3.0,
        air_db=1.5,
        de_esser=0.30,
        compressor=0.50,
        limiter_enabled=True,
        limiter_ceiling_db=-2.0,
        output_gain_db=2.0,
        loudnorm_enabled=True,
        target_lufs=-14.0,
    ),
    "Deep Narrator (Heavy Bass)": MasteringSettings(
        highpass_hz=55.0,
        noise_reduction_db=20.0,
        de_breath_enabled=True,
        de_breath_thresh_db=-33.0,
        sub_bass_db=2.5,
        bass_warmth_db=5.5,
        body_db=2.0,
        mud_cut_db=-2.0,
        presence_db=2.5,
        air_db=1.0,
        de_esser=0.35,
        compressor=0.60,
        limiter_enabled=True,
        limiter_ceiling_db=-2.0,
        output_gain_db=2.0,
        loudnorm_enabled=True,
        target_lufs=-14.0,
    ),
    "Podcast Studio": MasteringSettings(
        highpass_hz=70.0,
        noise_reduction_db=18.0,
        de_breath_enabled=True,
        de_breath_thresh_db=-35.0,
        sub_bass_db=0.5,
        bass_warmth_db=2.5,
        body_db=1.0,
        mud_cut_db=-1.5,
        presence_db=2.0,
        air_db=1.5,
        de_esser=0.30,
        compressor=0.45,
        limiter_enabled=True,
        limiter_ceiling_db=-2.0,
        output_gain_db=1.5,
        loudnorm_enabled=True,
        target_lufs=-16.0,
    ),
}


def is_settings_flat(s: MasteringSettings) -> bool:
    return (
        s.highpass_hz <= 20.0
        and s.noise_reduction_db <= 0.5
        and not s.de_breath_enabled
        and abs(s.sub_bass_db) <= 0.05
        and abs(s.bass_warmth_db) <= 0.05
        and abs(s.body_db) <= 0.05
        and abs(s.mud_cut_db) <= 0.05
        and abs(s.presence_db) <= 0.05
        and abs(s.air_db) <= 0.05
        and s.de_esser <= 0.02
        and s.compressor <= 0.02
        and not s.limiter_enabled
        and abs(s.output_gain_db) <= 0.05
        and not s.loudnorm_enabled
    )


def load_audio_ffmpeg(filepath: str, sr: int = SAMPLE_RATE) -> np.ndarray:
    """Decode any audio/video file into mono float32 numpy array at 48kHz."""
    ffmpeg = get_ffmpeg_path()
    cmd = [
        ffmpeg, "-y", "-i", filepath,
        "-vn", "-ac", "1", "-ar", str(sr),
        "-f", "f32le", "-acodec", "pcm_f32le",
        "pipe:1",
    ]
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.run(cmd, capture_output=True, creationflags=creationflags)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="ignore")
        raise RuntimeError(f"FFmpeg decode failed:\n{err[-600:]}")
    return np.frombuffer(proc.stdout, dtype=np.float32).copy()


def detect_speech_segments(
    samples: np.ndarray,
    sr: int = SAMPLE_RATE,
    threshold_db: float = -34.0,
    min_silence_s: float = 0.25,
    min_speech_s: float = 0.18,
    pad_pre_s: float = 0.025,
    pad_post_s: float = 0.035,
) -> List[Tuple[float, float]]:
    if len(samples) == 0:
        return []

    win_len = max(1, int(0.015 * sr))
    hop = win_len
    n_frames = len(samples) // hop
    if n_frames == 0:
        return [(0.0, len(samples) / sr)]

    trimmed = samples[: n_frames * hop].reshape(n_frames, hop)
    rms = np.sqrt(np.mean(trimmed * trimmed, axis=1) + 1e-12)
    db = 20.0 * np.log10(rms)

    is_speech = db >= threshold_db
    frame_dt = hop / sr
    min_sil_frames = max(1, int(round(min_silence_s / frame_dt)))

    bridged = is_speech.copy()
    i = 0
    while i < n_frames:
        if not bridged[i]:
            j = i
            while j < n_frames and not bridged[j]:
                j += 1
            if i > 0 and j < n_frames and (j - i) < min_sil_frames:
                bridged[i:j] = True
            i = j
        else:
            i += 1

    total_dur = len(samples) / sr
    segments: List[Tuple[float, float]] = []
    i = 0
    while i < n_frames:
        if bridged[i]:
            j = i
            while j < n_frames and bridged[j]:
                j += 1
            s = max(0.0, i * frame_dt - pad_pre_s)
            e = min(total_dur, j * frame_dt + pad_post_s)
            if (e - s) >= min_speech_s:
                if segments and s <= segments[-1][1]:
                    segments[-1] = (segments[-1][0], max(segments[-1][1], e))
                else:
                    segments.append((s, e))
            i = j
        else:
            i += 1

    return segments


def apply_peak_limiter_numpy(
    samples: np.ndarray,
    ceiling_db: float = -3.0,
    gain_db: float = 0.0,
    sr: int = SAMPLE_RATE,
) -> np.ndarray:
    """Smooth lookahead FFmpeg peak limiter (zero hard clipping / zero crispiness)."""
    if len(samples) == 0:
        return samples
    ceil_lin = max(0.0625, min(0.99, float(10.0 ** (ceiling_db / 20.0))))
    filters = []
    if abs(gain_db) > 0.05:
        filters.append(f"volume={gain_db:.2f}dB")
    # Smooth lookahead limiter: 5ms attack, 80ms release, level=disabled preserves quiet parts
    filters.append(f"alimiter=limit={ceil_lin:.4f}:attack=5:release=80:level=disabled")
    af = ",".join(filters)
    ffmpeg = get_ffmpeg_path()
    cmd = [
        ffmpeg, "-y",
        "-f", "f32le", "-ar", str(sr), "-ac", "1", "-i", "pipe:0",
        "-af", af,
        "-f", "f32le", "-ar", str(sr), "-ac", "1", "pipe:1",
    ]
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.run(
        cmd,
        input=samples.astype(np.float32).tobytes(),
        capture_output=True,
        creationflags=creationflags,
    )
    if proc.returncode != 0:
        return samples
    return np.frombuffer(proc.stdout, dtype=np.float32).copy()


def assemble_tracks_mix(
    tracks: List[Track],
    sr: int = SAMPLE_RATE,
    fade_ms: float = 12.0,
) -> np.ndarray:
    """Mix all unmuted (or soloed) tracks and their clips into a single float32 buffer."""
    any_solo = any(t.solo for t in tracks)
    active_tracks = [
        t for t in tracks
        if len(t.samples) > 0 and t.clips and (t.solo if any_solo else not t.muted)
    ]
    if not active_tracks:
        return np.zeros(0, dtype=np.float32)

    total_dur = max(c.tl_end for t in active_tracks for c in t.clips)
    out = np.zeros(int(np.ceil(total_dur * sr)) + 1, dtype=np.float32)
    fade_samples = int((fade_ms / 1000.0) * sr)

    for t in active_tracks:
        gain = float(10.0 ** (t.volume_db / 20.0))
        for c in t.clips:
            s_idx = max(0, int(round(c.src_start * sr)))
            e_idx = min(len(t.samples), int(round(c.src_end * sr)))
            if e_idx <= s_idx:
                continue
            seg = t.samples[s_idx:e_idx].copy()
            if gain != 1.0:
                seg *= gain
            n = len(seg)
            f = min(fade_samples, n // 3)
            if f > 1:
                ramp = np.linspace(0.0, 1.0, f, dtype=np.float32)
                seg[:f] *= ramp
                seg[-f:] *= ramp[::-1]
            tl_idx = max(0, int(round(c.tl_start * sr)))
            end_tl = min(len(out), tl_idx + n)
            out[tl_idx:end_tl] += seg[: end_tl - tl_idx]

    return np.clip(out, -1.0, 1.0)


def build_master_filter_chain(settings: MasteringSettings, fast_preview: bool = False) -> str:
    filters = []
    if settings.highpass_hz > 20:
        filters.append(f"highpass=f={settings.highpass_hz:.1f}")
    if settings.noise_reduction_db > 0.5:
        nf = -max(10.0, min(50.0, 48.0 - settings.noise_reduction_db))
        filters.append(f"afftdn=nf={nf:.1f}")
    if settings.de_breath_enabled:
        filters.append(
            f"agate=threshold={settings.de_breath_thresh_db:.1f}dB:ratio=3:attack=5:release=120:range=-22dB:knee=6"
        )
    if abs(settings.sub_bass_db) > 0.05:
        filters.append(f"equalizer=f=60:t=q:w=0.9:g={settings.sub_bass_db:.2f}")
    if abs(settings.bass_warmth_db) > 0.05:
        filters.append(f"equalizer=f=110:t=q:w=0.85:g={settings.bass_warmth_db:.2f}")
    if abs(settings.body_db) > 0.05:
        filters.append(f"equalizer=f=220:t=q:w=1.1:g={settings.body_db:.2f}")
    if abs(settings.mud_cut_db) > 0.05:
        filters.append(f"equalizer=f=450:t=q:w=1.2:g={settings.mud_cut_db:.2f}")
    if abs(settings.presence_db) > 0.05:
        filters.append(f"equalizer=f=3200:t=q:w=1.4:g={settings.presence_db:.2f}")
    if abs(settings.air_db) > 0.05:
        filters.append(f"treble=g={settings.air_db:.2f}:f=8500")
    if settings.de_esser > 0.02:
        filters.append(f"deesser=i={min(1.0, settings.de_esser):.2f}:m=0.5:f=0.5:s=o")
    if settings.compressor > 0.02:
        ratio = 1.5 + settings.compressor * 3.5
        makeup = 1.0 + settings.compressor * 2.5
        filters.append(
            f"acompressor=threshold=-18dB:ratio={ratio:.2f}:attack=8:release=120:makeup={makeup:.2f}"
        )
    if abs(settings.output_gain_db) > 0.05:
        filters.append(f"volume={settings.output_gain_db:.2f}dB")
    if settings.limiter_enabled:
        ceil_lin = max(0.0625, min(0.99, 10.0 ** (settings.limiter_ceiling_db / 20.0)))
        filters.append(f"alimiter=limit={ceil_lin:.4f}:attack=3:release=50")
    if settings.loudnorm_enabled and not fast_preview:
        filters.append(f"loudnorm=I={settings.target_lufs:.1f}:TP=-1.0:LRA=8")
    return ",".join(filters)


def process_with_ffmpeg(
    samples: np.ndarray,
    settings: MasteringSettings,
    sr: int = SAMPLE_RATE,
    fast_preview: bool = True,
) -> np.ndarray:
    if len(samples) == 0 or is_settings_flat(settings):
        return samples
    af = build_master_filter_chain(settings, fast_preview=fast_preview)
    if not af:
        return samples
    ffmpeg = get_ffmpeg_path()
    cmd = [
        ffmpeg, "-y",
        "-f", "f32le", "-ar", str(sr), "-ac", "1", "-i", "pipe:0",
        "-af", af,
        "-f", "f32le", "-ar", str(sr), "-ac", "1", "pipe:1",
    ]
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.run(
        cmd,
        input=samples.astype(np.float32).tobytes(),
        capture_output=True,
        creationflags=creationflags,
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="ignore")
        raise RuntimeError(f"FFmpeg processing failed:\n{err[-600:]}")
    return np.frombuffer(proc.stdout, dtype=np.float32).copy()


def export_audio_file(
    samples: np.ndarray,
    out_path: str,
    settings: MasteringSettings,
    fmt: str = "mp4",
    sr: int = SAMPLE_RATE,
) -> None:
    ffmpeg = get_ffmpeg_path()
    af = build_master_filter_chain(settings, fast_preview=False)
    codec_args = {
        "mp4": ["-c:a", "aac", "-b:a", "192k"],
        "m4a": ["-c:a", "aac", "-b:a", "192k"],
        "mp3": ["-c:a", "libmp3lame", "-b:a", "320k"],
        "wav": ["-c:a", "pcm_s24le"],
    }.get(fmt.lower(), ["-c:a", "aac", "-b:a", "192k"])

    cmd = [
        ffmpeg, "-y",
        "-f", "f32le", "-ar", str(sr), "-ac", "1", "-i", "pipe:0",
    ]
    if af:
        cmd += ["-af", af]
    cmd += [*codec_args, "-ar", str(sr), out_path]

    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.run(
        cmd,
        input=samples.astype(np.float32).tobytes(),
        capture_output=True,
        creationflags=creationflags,
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="ignore")
        raise RuntimeError(f"Export failed:\n{err[-600:]}")


def make_clip(src_start: float, src_end: float, tl_start: float, label: str = "") -> Clip:
    return Clip(
        id=uuid.uuid4().hex[:8],
        src_start=src_start,
        src_end=src_end,
        tl_start=tl_start,
        label=label,
    )


def make_track(name: str, source_path: str = "", samples: np.ndarray = None) -> Track:
    t = Track(
        id=uuid.uuid4().hex[:8],
        name=name,
        source_path=source_path,
        samples=samples if samples is not None else np.zeros(0, dtype=np.float32),
    )
    if len(t.samples) > 0:
        t.rebuild_peaks()
        dur = len(t.samples) / SAMPLE_RATE
        t.clips = [make_clip(0.0, dur, 0.0, name)]
    return t
