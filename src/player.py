import threading
import numpy as np
import sounddevice as sd
from PySide6.QtCore import QObject, Signal, QTimer


class AudioPlayer(QObject):
    """Thread-safe low-latency NumPy audio player using main-thread QTimer UI polling."""
    position_changed = Signal(float)
    level_changed = Signal(float, float)  # peak_db, rms_db
    playback_finished = Signal()

    def __init__(self, sr: int = 48000):
        super().__init__()
        self.sr = sr
        self._buffer = np.zeros(0, dtype=np.float32)
        self._pos = 0
        self._stop_idx = None
        self._playing = False
        self._peak_db = -60.0
        self._rms_db = -60.0
        self._finished_flag = False
        self._lock = threading.Lock()
        self._stream = None

        # Poll playback state safely on the Qt main thread (never emit from C audio thread!)
        self._ui_timer = QTimer(self)
        self._ui_timer.setInterval(33)
        self._ui_timer.timeout.connect(self._poll_ui)

    def set_buffer(self, buf: np.ndarray, keep_pos: bool = True):
        with self._lock:
            self._buffer = buf.astype(np.float32, copy=False)
            if not keep_pos or self._pos >= len(self._buffer):
                self._pos = 0
            self._stop_idx = None

    @property
    def is_playing(self) -> bool:
        return self._playing

    @property
    def position_s(self) -> float:
        return self._pos / self.sr

    def seek(self, time_s: float):
        with self._lock:
            idx = int(round(max(0.0, time_s) * self.sr))
            self._pos = min(idx, max(0, len(self._buffer) - 1)) if len(self._buffer) > 0 else 0
            pos_s = self._pos / self.sr
        self.position_changed.emit(pos_s)

    def play(self, start_s: float = None, end_s: float = None):
        if len(self._buffer) == 0:
            return
        with self._lock:
            if start_s is not None:
                self._pos = max(0, min(int(round(start_s * self.sr)), len(self._buffer) - 1))
            elif self._pos >= len(self._buffer) - 1:
                self._pos = 0
            self._stop_idx = (
                min(int(round(end_s * self.sr)), len(self._buffer))
                if end_s is not None
                else None
            )
            self._finished_flag = False
            self._playing = True

        if self._stream is None:
            self._stream = sd.OutputStream(
                samplerate=self.sr,
                channels=1,
                dtype="float32",
                blocksize=1024,
                callback=self._audio_callback,
            )
            self._stream.start()

        if not self._ui_timer.isActive():
            self._ui_timer.start()

    def pause(self):
        with self._lock:
            self._playing = False
            self._peak_db = -60.0
            self._rms_db = -60.0
        self._ui_timer.stop()
        self.level_changed.emit(-60.0, -60.0)

    def stop(self):
        with self._lock:
            self._playing = False
            self._pos = 0
            self._stop_idx = None
            self._peak_db = -60.0
            self._rms_db = -60.0
            self._finished_flag = False
        self._ui_timer.stop()
        self.position_changed.emit(0.0)
        self.level_changed.emit(-60.0, -60.0)

    def close(self):
        self.stop()
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    def _poll_ui(self):
        with self._lock:
            pos_s = self._pos / self.sr
            pk = self._peak_db
            rms = self._rms_db
            fin = self._finished_flag
            if fin:
                self._finished_flag = False

        self.position_changed.emit(pos_s)
        self.level_changed.emit(pk, rms)
        if fin:
            self._ui_timer.stop()
            self.playback_finished.emit()

    def _audio_callback(self, outdata, frames, time_info, status):
        with self._lock:
            if not self._playing or len(self._buffer) == 0:
                outdata.fill(0)
                return

            limit = self._stop_idx if self._stop_idx is not None else len(self._buffer)
            avail = max(0, limit - self._pos)
            n = min(frames, avail)
            if n > 0:
                chunk = self._buffer[self._pos : self._pos + n]
                outdata[:n, 0] = chunk
                if n < frames:
                    outdata[n:, 0] = 0.0
                self._pos += n
                peak = float(np.max(np.abs(chunk)))
                rms = float(np.sqrt(np.mean(chunk * chunk) + 1e-12))
                self._peak_db = max(-60.0, 20.0 * np.log10(peak + 1e-9))
                self._rms_db = max(-60.0, 20.0 * np.log10(rms + 1e-9))
            else:
                outdata.fill(0)

            if self._pos >= limit:
                self._playing = False
                self._stop_idx = None
                self._peak_db = -60.0
                self._rms_db = -60.0
                self._finished_flag = True
