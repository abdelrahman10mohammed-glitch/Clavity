import os
from typing import List, Optional, Tuple
import numpy as np

from PySide6.QtCore import Qt, Signal, QRectF, QPointF
from PySide6.QtGui import QPainter, QColor, QPen, QBrush, QFont, QAction
from PySide6.QtWidgets import QWidget, QMenu

from audio_engine import Clip, Track, SAMPLE_RATE


AUDIO_EXTS = {".mp4", ".m4a", ".mp3", ".wav", ".aac", ".flac", ".ogg", ".mkv", ".mov", ".webm"}


class WaveformTimelineWidget(QWidget):
    """Multi-track high-performance waveform timeline with precision playhead & drag-drop."""

    playhead_moved = Signal(float)
    track_selected = Signal(str)               # track_id
    track_mute_toggled = Signal(str)           # track_id
    track_solo_toggled = Signal(str)           # track_id
    track_remove_requested = Signal(str)       # track_id
    clip_selected = Signal(str, object)        # track_id, Clip or None
    clip_double_clicked = Signal(str, object)  # track_id, Clip
    clip_trimmed = Signal(str, str, float, float)  # track_id, clip_id, src_start, src_end
    split_requested = Signal(float)            # timeline_s
    delete_requested = Signal(str, str, bool)  # track_id, clip_id, ripple
    files_dropped = Signal(list)               # list of file paths
    view_changed = Signal()

    HEADER_W = 152
    RULER_H = 28
    TRACK_H = 128
    HANDLE_W = 7
    PLAYHEAD_GRAB_PX = 9

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(240)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.StrongFocus)

        self._tracks: List[Track] = []
        self._active_track_id: Optional[str] = None
        self._selected_clip_id: Optional[str] = None
        self._playhead_s: float = 0.0
        self._scrub_speed: float = 0.45  # Precision damping when dragging playhead

        self._px_per_sec: float = 40.0
        self._scroll_s: float = 0.0
        self._v_scroll_px: int = 0

        self._drag_mode: Optional[str] = None  # "playhead", "ruler", "trim_left", "trim_right", "pan"
        self._drag_track_id: Optional[str] = None
        self._drag_clip_id: Optional[str] = None
        self._drag_start_x: float = 0.0
        self._drag_orig_scroll: float = 0.0
        self._drag_orig_playhead: float = 0.0

    def set_tracks(self, tracks: List[Track], active_track_id: Optional[str] = None):
        self._tracks = tracks
        if active_track_id:
            self._active_track_id = active_track_id
        elif tracks and not any(t.id == self._active_track_id for t in tracks):
            self._active_track_id = tracks[0].id
        self.view_changed.emit()
        self.update()

    def set_scrub_speed(self, speed: float):
        self._scrub_speed = max(0.1, min(1.0, speed))

    def set_playhead(self, time_s: float, follow: bool = True):
        self._playhead_s = max(0.0, time_s)
        if follow:
            vis_dur = self.visible_duration()
            if self._playhead_s > self._scroll_s + vis_dur * 0.92:
                self.set_scroll_s(self._playhead_s - vis_dur * 0.15)
                return
            elif self._playhead_s < self._scroll_s:
                self.set_scroll_s(self._playhead_s - vis_dur * 0.15)
                return
        self.update()

    def total_duration(self) -> float:
        max_end = 0.0
        for t in self._tracks:
            for c in t.clips:
                if c.tl_end > max_end:
                    max_end = c.tl_end
        return max_end

    def visible_duration(self) -> float:
        lane_w = max(1, self.width() - self.HEADER_W)
        return lane_w / max(1.0, self._px_per_sec)

    def scroll_s(self) -> float:
        return self._scroll_s

    def set_scroll_s(self, s: float):
        max_scroll = max(0.0, self.total_duration() - self.visible_duration() * 0.2)
        new_s = max(0.0, min(max_scroll, s))
        if abs(new_s - self._scroll_s) > 1e-4:
            self._scroll_s = new_s
            self.view_changed.emit()
            self.update()

    def zoom_in(self, anchor_x: Optional[float] = None):
        self._set_zoom(self._px_per_sec * 1.35, anchor_x)

    def zoom_out(self, anchor_x: Optional[float] = None):
        self._set_zoom(self._px_per_sec / 1.35, anchor_x)

    def zoom_fit(self):
        dur = self.total_duration()
        lane_w = self.width() - self.HEADER_W
        if dur > 0.1 and lane_w > 40:
            self._px_per_sec = max(4.0, min(600.0, (lane_w - 24) / dur))
            self._scroll_s = 0.0
            self.view_changed.emit()
            self.update()

    def _set_zoom(self, new_pps: float, anchor_x: Optional[float] = None):
        old_pps = self._px_per_sec
        self._px_per_sec = max(4.0, min(800.0, new_pps))
        if anchor_x is None or anchor_x < self.HEADER_W:
            anchor_t = self._playhead_s
            rel_x = (anchor_t - self._scroll_s) * old_pps
        else:
            anchor_t = self._x_to_time(anchor_x)
            rel_x = anchor_x - self.HEADER_W
        self._scroll_s = max(0.0, anchor_t - rel_x / self._px_per_sec)
        self.view_changed.emit()
        self.update()

    def _time_to_x(self, t: float) -> float:
        return self.HEADER_W + (t - self._scroll_s) * self._px_per_sec

    def _x_to_time(self, x: float) -> float:
        return max(0.0, self._scroll_s + (x - self.HEADER_W) / max(1.0, self._px_per_sec))

    def _track_y(self, idx: int) -> float:
        return self.RULER_H + idx * self.TRACK_H - self._v_scroll_px

    def _clip_rect(self, track_idx: int, c: Clip) -> QRectF:
        x1 = self._time_to_x(c.tl_start)
        x2 = self._time_to_x(c.tl_end)
        y = self._track_y(track_idx) + 4
        return QRectF(x1, y, max(2.0, x2 - x1), self.TRACK_H - 8)

    def _header_buttons(self, track_idx: int) -> Tuple[QRectF, QRectF, QRectF]:
        y = self._track_y(track_idx)
        r_m = QRectF(10, y + 40, 28, 22)
        r_s = QRectF(42, y + 40, 28, 22)
        r_x = QRectF(self.HEADER_W - 28, y + 8, 20, 20)
        return r_m, r_s, r_x

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, False)
        w, h = self.width(), self.height()

        # Midnight Indigo studio background (inspired by Clavity icon)
        p.fillRect(0, 0, w, h, QColor("#110F1A"))
        p.fillRect(0, 0, w, self.RULER_H, QColor("#171424"))
        p.fillRect(0, 0, self.HEADER_W, h, QColor("#161322"))
        p.setPen(QPen(QColor("#2A2440"), 1))
        p.drawLine(0, self.RULER_H, w, self.RULER_H)
        p.drawLine(self.HEADER_W, 0, self.HEADER_W, h)

        # Ruler label
        p.setPen(QColor("#A78BFA"))
        p.setFont(QFont("Segoe UI", 8, QFont.Bold))
        p.drawText(QRectF(8, 0, self.HEADER_W - 12, self.RULER_H), Qt.AlignVCenter, "TRACKS")

        # Time Ruler ticks
        vis_start = self._scroll_s
        vis_end = self._x_to_time(w)
        step = self._choose_tick_step()
        first_tick = np.floor(vis_start / step) * step
        p.setFont(QFont("Segoe UI", 8))
        t = first_tick
        while t <= vis_end + step:
            x = int(self._time_to_x(t))
            if self.HEADER_W <= x <= w:
                p.setPen(QPen(QColor("#3A3256"), 1))
                p.drawLine(x, self.RULER_H - 8, x, self.RULER_H)
                p.setPen(QColor("#9D94B8"))
                mins = int(t // 60)
                secs = t % 60
                lbl = f"{mins:02d}:{secs:04.1f}" if step < 1.0 else f"{mins:02d}:{int(secs):02d}"
                p.drawText(x + 3, self.RULER_H - 10, lbl)
            t += step

        if not self._tracks:
            p.setPen(QColor("#7E7499"))
            p.setFont(QFont("Segoe UI", 11))
            p.drawText(
                QRectF(self.HEADER_W, self.RULER_H, w - self.HEADER_W, h - self.RULER_H),
                Qt.AlignCenter,
                "Drag & drop an audio/video file here, or click '+ Add Track' / 'Import'"
            )
            return

        samples_per_px = SAMPLE_RATE / max(1.0, self._px_per_sec)

        for t_idx, tr in enumerate(self._tracks):
            ty = self._track_y(t_idx)
            if ty + self.TRACK_H < self.RULER_H or ty > h:
                continue

            is_active_tr = (tr.id == self._active_track_id)

            # Lane separator
            p.setPen(QPen(QColor("#231E35"), 1))
            p.drawLine(0, int(ty + self.TRACK_H), w, int(ty + self.TRACK_H))

            # Track Header
            hdr_rect = QRectF(0, ty, self.HEADER_W, self.TRACK_H)
            p.fillRect(hdr_rect, QColor("#1E1930") if is_active_tr else QColor("#161322"))
            if is_active_tr:
                p.fillRect(QRectF(0, ty, 3, self.TRACK_H), QColor("#8B5CF6"))

            p.setPen(QColor("#EDE9FE") if is_active_tr else QColor("#B4ACC9"))
            p.setFont(QFont("Segoe UI", 9, QFont.Bold if is_active_tr else QFont.Normal))
            p.drawText(QRectF(10, ty + 8, self.HEADER_W - 40, 22), Qt.AlignVCenter | Qt.AlignLeft, tr.name)

            # M / S / X buttons
            r_m, r_s, r_x = self._header_buttons(t_idx)
            p.fillRect(r_m, QColor("#DC2626") if tr.muted else QColor("#26213A"))
            p.setPen(QColor("#FFFFFF") if tr.muted else QColor("#A59EC0"))
            p.setFont(QFont("Segoe UI", 8, QFont.Bold))
            p.drawText(r_m, Qt.AlignCenter, "M")

            p.fillRect(r_s, QColor("#D97706") if tr.solo else QColor("#26213A"))
            p.setPen(QColor("#FFFFFF") if tr.solo else QColor("#A59EC0"))
            p.drawText(r_s, Qt.AlignCenter, "S")

            p.fillRect(r_x, QColor("#26213A"))
            p.setPen(QColor("#9CA3AF"))
            p.drawText(r_x, Qt.AlignCenter, "×")

            # Track info
            dur_tr = len(tr.samples) / SAMPLE_RATE if len(tr.samples) > 0 else 0.0
            p.setPen(QColor("#7E7499"))
            p.setFont(QFont("Segoe UI", 8))
            p.drawText(QRectF(10, ty + 72, self.HEADER_W - 16, 20), Qt.AlignVCenter, f"{len(tr.clips)} clips  •  {dur_tr:.1f}s")

            # Choose mipmap
            if samples_per_px >= 2048 and len(tr.peaks_2048) > 0:
                peaks, block = tr.peaks_2048, 2048
            elif samples_per_px >= 256 and len(tr.peaks_256) > 0:
                peaks, block = tr.peaks_256, 256
            else:
                peaks, block = None, 1

            # Draw clips for this track
            p.save()
            p.setClipRect(QRectF(self.HEADER_W, max(float(self.RULER_H), ty), w - self.HEADER_W, self.TRACK_H))
            for c_idx, c in enumerate(tr.clips):
                r = self._clip_rect(t_idx, c)
                if r.right() < self.HEADER_W or r.left() > w:
                    continue

                is_sel = (c.id == self._selected_clip_id)
                bg = QColor("#261F3D") if is_sel else QColor("#1A1629")
                border = QColor("#A78BFA") if is_sel else QColor("#2F294A")
                p.fillRect(r, bg)

                hdr = QRectF(r.left(), r.top(), r.width(), 18)
                p.fillRect(hdr, QColor("#352B56") if is_sel else QColor("#221D35"))
                if r.width() > 26:
                    p.setPen(QColor("#F3E8FF") if is_sel else QColor("#9D94B8"))
                    p.setFont(QFont("Segoe UI", 8))
                    title = c.label or f"Clip {c_idx + 1}"
                    p.drawText(hdr.adjusted(5, 0, -4, 0), Qt.AlignVCenter | Qt.AlignLeft, title)

                wave_top = r.top() + 20
                wave_h = max(10.0, r.height() - 22)
                mid_y = wave_top + wave_h / 2.0
                p.setPen(QPen(QColor("#2A2342"), 1))
                p.drawLine(int(max(float(self.HEADER_W), r.left())), int(mid_y), int(r.right()), int(mid_y))

                if len(tr.samples) > 0 and c.duration > 0:
                    x_start = max(self.HEADER_W, int(r.left()))
                    x_end = min(w, int(r.right()))
                    wave_col = QColor("#C084FC") if is_sel else QColor("#8B5CF6")
                    if tr.muted:
                        wave_col = QColor("#4B4463")
                    p.setPen(QPen(wave_col, 1))
                    half_h = wave_h * 0.46
                    for px in range(x_start, x_end):
                        t_tl = self._x_to_time(px)
                        t_src = c.src_start + (t_tl - c.tl_start)
                        t_src_next = c.src_start + (self._x_to_time(px + 1) - c.tl_start)
                        if peaks is not None:
                            b0 = max(0, int((t_src * SAMPLE_RATE) // block))
                            b1 = min(len(peaks), max(b0 + 1, int((t_src_next * SAMPLE_RATE) // block)))
                            if b0 < len(peaks):
                                sl = peaks[b0:b1]
                                lo = float(sl[:, 0].min())
                                hi = float(sl[:, 1].max())
                                y_top = mid_y - hi * half_h
                                y_bot = mid_y - lo * half_h
                                p.drawLine(px, int(y_top), px, int(max(y_top + 1, y_bot)))
                        else:
                            i0 = max(0, int(t_src * SAMPLE_RATE))
                            i1 = min(len(tr.samples), max(i0 + 1, int(t_src_next * SAMPLE_RATE)))
                            if i0 < len(tr.samples):
                                seg = tr.samples[i0:i1]
                                hi = float(seg.max())
                                lo = float(seg.min())
                                y_top = mid_y - hi * half_h
                                y_bot = mid_y - lo * half_h
                                p.drawLine(px, int(y_top), px, int(max(y_top + 1, y_bot)))

                if is_sel:
                    p.fillRect(QRectF(r.left(), r.top(), 4, r.height()), QColor("#A78BFA"))
                    p.fillRect(QRectF(r.right() - 4, r.top(), 4, r.height()), QColor("#A78BFA"))

                p.setPen(QPen(border, 1.5 if is_sel else 1.0))
                p.drawRect(r)
            p.restore()

        # Playhead (Amber Gold so it contrasts clearly against violet waveforms)
        px_play = int(self._time_to_x(self._playhead_s))
        if self.HEADER_W <= px_play <= w:
            p.setPen(QPen(QColor("#F59E0B"), 1.8))
            p.drawLine(px_play, 0, px_play, h)
            p.setBrush(QBrush(QColor("#F59E0B")))
            p.setPen(Qt.NoPen)
            p.drawPolygon([
                QPointF(px_play - 6, 0),
                QPointF(px_play + 6, 0),
                QPointF(px_play, 10),
            ])

    def _choose_tick_step(self) -> float:
        target_px = 75.0
        sec = target_px / max(1.0, self._px_per_sec)
        for s in [0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60]:
            if sec <= s:
                return float(s)
        return 60.0

    def _hit_test(self, pos: QPointF):
        # 1. Check track headers first
        if pos.x() <= self.HEADER_W and pos.y() > self.RULER_H:
            for t_idx, tr in enumerate(self._tracks):
                ty = self._track_y(t_idx)
                if ty <= pos.y() <= ty + self.TRACK_H:
                    r_m, r_s, r_x = self._header_buttons(t_idx)
                    if r_m.contains(pos):
                        return ("mute", tr, None)
                    if r_s.contains(pos):
                        return ("solo", tr, None)
                    if r_x.contains(pos):
                        return ("remove_track", tr, None)
                    return ("track_header", tr, None)
            return (None, None, None)

        # 2. Check playhead grab handle anywhere on timeline
        px_play = self._time_to_x(self._playhead_s)
        if pos.x() >= self.HEADER_W and abs(pos.x() - px_play) <= self.PLAYHEAD_GRAB_PX:
            return ("playhead", None, None)

        # 3. Check top time ruler
        if pos.y() <= self.RULER_H and pos.x() >= self.HEADER_W:
            return ("ruler", None, None)

        # 4. Check clips (clicking a clip ONLY selects it; does NOT move playhead!)
        for t_idx, tr in enumerate(self._tracks):
            for c in tr.clips:
                r = self._clip_rect(t_idx, c)
                if r.contains(pos):
                    if abs(pos.x() - r.left()) <= self.HANDLE_W:
                        return ("trim_left", tr, c)
                    if abs(pos.x() - r.right()) <= self.HANDLE_W:
                        return ("trim_right", tr, c)
                    return ("clip", tr, c)

        # Empty lane area
        for t_idx, tr in enumerate(self._tracks):
            ty = self._track_y(t_idx)
            if ty <= pos.y() <= ty + self.TRACK_H:
                return ("empty_lane", tr, None)
        return (None, None, None)

    def mousePressEvent(self, event):
        pos = event.position()
        if event.button() == Qt.MiddleButton or (
            event.button() == Qt.LeftButton and (event.modifiers() & Qt.AltModifier)
        ):
            self._drag_mode = "pan"
            self._drag_start_x = pos.x()
            self._drag_orig_scroll = self._scroll_s
            self.setCursor(Qt.ClosedHandCursor)
            return

        if event.button() == Qt.LeftButton:
            hit, tr, clip = self._hit_test(pos)
            if hit == "mute" and tr:
                self.track_mute_toggled.emit(tr.id)
            elif hit == "solo" and tr:
                self.track_solo_toggled.emit(tr.id)
            elif hit == "remove_track" and tr:
                self.track_remove_requested.emit(tr.id)
            elif hit == "track_header" and tr:
                self._active_track_id = tr.id
                self.track_selected.emit(tr.id)
                self.update()
            elif hit == "playhead":
                self._drag_mode = "playhead"
                self._drag_start_x = pos.x()
                self._drag_orig_playhead = self._playhead_s
                self.setCursor(Qt.SplitHCursor)
            elif hit == "ruler":
                self._drag_mode = "ruler"
                t = self._x_to_time(pos.x())
                self._playhead_s = t
                self.playhead_moved.emit(t)
                self.update()
            elif hit in ("trim_left", "trim_right") and tr and clip:
                self._active_track_id = tr.id
                self._selected_clip_id = clip.id
                self._drag_mode = hit
                self._drag_track_id = tr.id
                self._drag_clip_id = clip.id
                self.track_selected.emit(tr.id)
                self.clip_selected.emit(tr.id, clip)
                self.update()
            elif hit == "clip" and tr and clip:
                # Select clip ONLY — DO NOT move playhead!
                self._active_track_id = tr.id
                self._selected_clip_id = clip.id
                self.track_selected.emit(tr.id)
                self.clip_selected.emit(tr.id, clip)
                self.update()
            elif hit == "empty_lane" and tr:
                self._active_track_id = tr.id
                self._selected_clip_id = None
                self.track_selected.emit(tr.id)
                self.clip_selected.emit(tr.id, None)
                self.update()

    def mouseMoveEvent(self, event):
        pos = event.position()
        if self._drag_mode == "pan":
            dx = pos.x() - self._drag_start_x
            self.set_scroll_s(self._drag_orig_scroll - dx / max(1.0, self._px_per_sec))
            return

        if self._drag_mode == "playhead":
            dx = pos.x() - self._drag_start_x
            factor = 0.12 if (event.modifiers() & Qt.ShiftModifier) else self._scrub_speed
            dt = (dx * factor) / max(1.0, self._px_per_sec)
            t = max(0.0, self._drag_orig_playhead + dt)
            self._playhead_s = t
            self.playhead_moved.emit(t)
            self.update()
            return

        if self._drag_mode == "ruler":
            t = self._x_to_time(pos.x())
            self._playhead_s = t
            self.playhead_moved.emit(t)
            self.update()
            return

        if self._drag_mode in ("trim_left", "trim_right") and self._drag_track_id and self._drag_clip_id:
            tr = next((t for t in self._tracks if t.id == self._drag_track_id), None)
            clip = next((c for c in tr.clips if c.id == self._drag_clip_id), None) if tr else None
            if tr and clip:
                t_tl = self._x_to_time(pos.x())
                max_src = len(tr.samples) / SAMPLE_RATE if len(tr.samples) > 0 else clip.src_end
                if self._drag_mode == "trim_left":
                    delta = t_tl - clip.tl_start
                    new_src_start = max(0.0, min(clip.src_end - 0.08, clip.src_start + delta))
                    actual_delta = new_src_start - clip.src_start
                    clip.src_start = new_src_start
                    clip.tl_start += actual_delta
                else:
                    new_dur = max(0.08, t_tl - clip.tl_start)
                    new_src_end = min(max_src, clip.src_start + new_dur)
                    clip.src_end = new_src_end
                self.update()
            return

        hit, _, _ = self._hit_test(pos)
        if hit in ("trim_left", "trim_right"):
            self.setCursor(Qt.SizeHorCursor)
        elif hit == "playhead":
            self.setCursor(Qt.SplitHCursor)
        else:
            self.setCursor(Qt.ArrowCursor)

    def mouseReleaseEvent(self, event):
        if self._drag_mode in ("pan", "playhead"):
            self.setCursor(Qt.ArrowCursor)
        elif self._drag_mode in ("trim_left", "trim_right") and self._drag_track_id and self._drag_clip_id:
            tr = next((t for t in self._tracks if t.id == self._drag_track_id), None)
            clip = next((c for c in tr.clips if c.id == self._drag_clip_id), None) if tr else None
            if tr and clip:
                self.clip_trimmed.emit(tr.id, clip.id, clip.src_start, clip.src_end)
        self._drag_mode = None
        self._drag_track_id = None
        self._drag_clip_id = None

    def mouseDoubleClickEvent(self, event):
        hit, tr, clip = self._hit_test(event.position())
        if tr and clip:
            self._selected_clip_id = clip.id
            self.clip_selected.emit(tr.id, clip)
            self.clip_double_clicked.emit(tr.id, clip)

    def wheelEvent(self, event):
        dx = event.angleDelta().x()
        dy = event.angleDelta().y()
        if event.modifiers() & Qt.ControlModifier:
            delta = dy if dy != 0 else dx
            if delta > 0:
                self.zoom_in(event.position().x())
            elif delta < 0:
                self.zoom_out(event.position().x())
            event.accept()
            return

        delta = dx if abs(dx) > abs(dy) else dy
        if delta != 0:
            step_s = (90.0 / max(1.0, self._px_per_sec)) * (-delta / 120.0)
            self.set_scroll_s(self._scroll_s + step_s)
        event.accept()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.view_changed.emit()

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                ext = os.path.splitext(url.toLocalFile())[1].lower()
                if ext in AUDIO_EXTS:
                    event.acceptProposedAction()
                    return

    def dropEvent(self, event):
        paths = []
        for url in event.mimeData().urls():
            p = url.toLocalFile()
            if os.path.splitext(p)[1].lower() in AUDIO_EXTS and os.path.isfile(p):
                paths.append(p)
        if paths:
            self.files_dropped.emit(paths)
            event.acceptProposedAction()

    def contextMenuEvent(self, event):
        hit, tr, clip = self._hit_test(event.pos())
        if not tr or not clip:
            return
        self._active_track_id = tr.id
        self._selected_clip_id = clip.id
        self.clip_selected.emit(tr.id, clip)
        self.update()

        menu = QMenu(self)
        act_play = QAction("Play This Clip", self)
        act_play.triggered.connect(lambda: self.clip_double_clicked.emit(tr.id, clip))
        act_split = QAction("Split Clip at Playhead", self)
        act_split.triggered.connect(lambda: self.split_requested.emit(self._playhead_s))
        act_del = QAction("Delete Clip", self)
        act_del.triggered.connect(lambda: self.delete_requested.emit(tr.id, clip.id, False))
        act_rip = QAction("Ripple Delete (Delete & Close Gap)", self)
        act_rip.triggered.connect(lambda: self.delete_requested.emit(tr.id, clip.id, True))

        menu.addAction(act_play)
        menu.addAction(act_split)
        menu.addSeparator()
        menu.addAction(act_del)
        menu.addAction(act_rip)
        menu.exec(event.globalPos())
