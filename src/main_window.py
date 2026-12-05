import json
import os
from dataclasses import asdict
from typing import Dict, List, Optional

import numpy as np
from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtGui import QKeySequence, QShortcut, QIcon
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QSlider, QComboBox, QCheckBox, QFileDialog, QMessageBox, QGroupBox,
    QGridLayout, QInputDialog, QFrame, QSplitter, QScrollBar
)

from audio_engine import (
    SAMPLE_RATE, Clip, Track, MasteringSettings, BUILTIN_PRESETS,
    load_audio_ffmpeg, detect_speech_segments, assemble_tracks_mix,
    apply_peak_limiter_numpy, process_with_ffmpeg, export_audio_file,
    is_settings_flat, make_clip, make_track
)
from paths import get_presets_dir, get_icon_path, get_shortcuts_path
from player import AudioPlayer
from waveform_widget import WaveformTimelineWidget, AUDIO_EXTS
from meter_widget import LevelMeterWidget
from shortcuts_dialog import DEFAULT_SHORTCUTS, ShortcutsDialog
from project_manager import (
    ProjectLauncherDialog, save_project_file, load_project_file
)


ICON_THEME_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #12101B;
    color: #EDE9FE;
    font-family: "Segoe UI", sans-serif;
    font-size: 12px;
}
QGroupBox {
    background-color: #171424;
    border: 1px solid #2A2440;
    border-radius: 6px;
    margin-top: 10px;
    padding: 10px 8px 8px 8px;
    font-weight: 600;
    color: #A59EC0;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 5px;
    color: #C4B5FD;
}
QPushButton {
    background-color: #211D33;
    border: 1px solid #322B4D;
    border-radius: 4px;
    padding: 6px 11px;
    color: #EDE9FE;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #2B2542;
    border-color: #4C3F78;
}
QPushButton:pressed {
    background-color: #191527;
}
QPushButton:checked {
    background-color: #4C1D95;
    border-color: #8B5CF6;
    color: #FFFFFF;
}
QPushButton#primaryBtn {
    background-color: #6D28D9;
    border-color: #8B5CF6;
    color: #FFFFFF;
    font-weight: 600;
}
QPushButton#primaryBtn:hover {
    background-color: #7C3AED;
}
QPushButton#exportBtn {
    background-color: #059669;
    border-color: #10B981;
    color: #FFFFFF;
    font-weight: 600;
}
QPushButton#exportBtn:hover {
    background-color: #10B981;
}
QComboBox {
    background-color: #1E1A2E;
    border: 1px solid #322B4D;
    border-radius: 4px;
    padding: 4px 8px;
    color: #EDE9FE;
}
QComboBox QAbstractItemView {
    background-color: #1B1729;
    border: 1px solid #322B4D;
    selection-background-color: #6D28D9;
}
QSlider::groove:horizontal {
    height: 4px;
    background: #2A2440;
    border-radius: 2px;
}
QSlider::handle:horizontal {
    background: #A78BFA;
    width: 12px;
    height: 12px;
    margin: -4px 0;
    border-radius: 6px;
}
QSlider::groove:vertical {
    width: 4px;
    background: #2A2440;
    border-radius: 2px;
}
QSlider::handle:vertical {
    background: #A78BFA;
    width: 14px;
    height: 10px;
    margin: 0 -5px;
    border-radius: 3px;
}
QScrollBar:horizontal {
    background: #110F1A;
    height: 12px;
    border: 1px solid #2A2440;
}
QScrollBar::handle:horizontal {
    background: #362E54;
    min-width: 28px;
    border-radius: 4px;
    margin: 1px;
}
QScrollBar::handle:horizontal:hover {
    background: #4C3F78;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}
QListWidget {
    background-color: #110F1A;
    border: 1px solid #2A2440;
    border-radius: 4px;
    padding: 4px;
}
QListWidget::item {
    padding: 8px;
    border-radius: 4px;
}
QListWidget::item:selected {
    background-color: #4C1D95;
    color: #FFFFFF;
}
QCheckBox {
    spacing: 6px;
}
QLabel#timeLabel {
    font-family: "Consolas", monospace;
    font-size: 13px;
    font-weight: 600;
    color: #F59E0B;
    background-color: #110F1A;
    border: 1px solid #2A2440;
    border-radius: 4px;
    padding: 4px 10px;
}
"""


class WorkerThread(QThread):
    done = Signal(object)
    error = Signal(str)

    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self.fn = fn
        self.args = args
        self.kwargs = kwargs

    def run(self):
        try:
            res = self.fn(*self.args, **self.kwargs)
            self.done.emit(res)
        except Exception as e:
            self.error.emit(str(e))


class ClavityMainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Clavity — Voiceover & Audio Studio")
        self.resize(1280, 820)
        self.setAcceptDrops(True)
        self.setStyleSheet(ICON_THEME_STYLESHEET)

        icon_path = get_icon_path()
        if icon_path:
            self.setWindowIcon(QIcon(icon_path))

        self._tracks: List[Track] = []
        self._active_track_id: Optional[str] = None
        self._selected_clip: Optional[Clip] = None
        self._selected_clip_track_id: Optional[str] = None

        self._mix_buffer = np.zeros(0, dtype=np.float32)
        self._undo_stack: List[dict] = []
        self._redo_stack: List[dict] = []

        self._project_path: str = ""
        self._project_name: str = "Quick Session"
        self._worker: Optional[WorkerThread] = None
        self._fx_worker: Optional[WorkerThread] = None
        self._syncing_scroll = False

        self._presets = dict(BUILTIN_PRESETS)
        self._load_user_presets()
        self._shortcut_map: Dict[str, str] = self._load_shortcuts()
        self._shortcuts: List[QShortcut] = []

        self._fx_timer = QTimer(self)
        self._fx_timer.setSingleShot(True)
        self._fx_timer.setInterval(250)
        self._fx_timer.timeout.connect(self._update_playback_buffer)

        self._autosave_timer = QTimer(self)
        self._autosave_timer.setInterval(15000)
        self._autosave_timer.timeout.connect(self._autosave)
        self._autosave_timer.start()

        self.player = AudioPlayer(SAMPLE_RATE)
        self.player.position_changed.connect(self._on_playhead_pos)
        self.player.level_changed.connect(self._on_levels)
        self.player.playback_finished.connect(self._on_playback_finished)

        self._build_ui()
        self._apply_shortcuts()
        self._apply_preset("Flat / Original (Default)")

    def show_project_launcher(self):
        dlg = ProjectLauncherDialog(self)
        dlg.setStyleSheet(ICON_THEME_STYLESHEET)
        if dlg.exec() and dlg.selected_project_path:
            self.open_project(dlg.selected_project_path)

    def _load_user_presets(self):
        pdir = get_presets_dir()
        for fn in os.listdir(pdir):
            if fn.endswith(".json"):
                try:
                    with open(os.path.join(pdir, fn), "r", encoding="utf-8") as f:
                        data = json.load(f)
                    name = fn[:-5]
                    valid = {k: v for k, v in data.items() if hasattr(MasteringSettings, k)}
                    self._presets[name] = MasteringSettings(**valid)
                except Exception:
                    pass

    def _load_shortcuts(self) -> Dict[str, str]:
        m = dict(DEFAULT_SHORTCUTS)
        path = get_shortcuts_path()
        if os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    m.update(json.load(f))
            except Exception:
                pass
        return m

    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        main_lay = QVBoxLayout(root)
        main_lay.setContentsMargins(10, 8, 10, 8)
        main_lay.setSpacing(8)

        # --- Top Toolbar ---
        top_bar = QHBoxLayout()
        top_bar.setSpacing(6)

        self.btn_projects = QPushButton("Projects")
        self.btn_projects.clicked.connect(self.show_project_launcher)

        self.btn_save_proj = QPushButton("Save")
        self.btn_save_proj.clicked.connect(self.save_project_manual)

        self.chk_autosave = QCheckBox("Auto-Save")
        self.chk_autosave.setChecked(True)
        self.chk_autosave.stateChanged.connect(self._on_autosave_toggled)

        self.btn_import = QPushButton("+ Add Track / Import")
        self.btn_import.setObjectName("primaryBtn")
        self.btn_import.clicked.connect(self.import_file_as_track)

        self.btn_undo = QPushButton("Undo")
        self.btn_undo.clicked.connect(self.undo)
        self.btn_redo = QPushButton("Redo")
        self.btn_redo.clicked.connect(self.redo)

        self.btn_play = QPushButton("Play / Pause")
        self.btn_play.clicked.connect(self.toggle_play)
        self.btn_stop = QPushButton("Stop")
        self.btn_stop.clicked.connect(self.stop_play)
        self.btn_play_clip = QPushButton("Play Clip")
        self.btn_play_clip.clicked.connect(self.play_selected_clip)

        self.btn_split = QPushButton("Split")
        self.btn_split.clicked.connect(self.split_at_playhead)
        self.btn_delete = QPushButton("Delete Clip")
        self.btn_delete.clicked.connect(lambda: self.delete_selected_clip(False))
        self.btn_ripple_del = QPushButton("Ripple Del")
        self.btn_ripple_del.clicked.connect(lambda: self.delete_selected_clip(True))

        self.btn_shortcuts = QPushButton("Shortcuts")
        self.btn_shortcuts.clicked.connect(self.open_shortcuts_dialog)

        self.btn_export = QPushButton("Export...")
        self.btn_export.setObjectName("exportBtn")
        self.btn_export.clicked.connect(self.export_file)

        for b in [
            self.btn_projects, self.btn_save_proj, self.chk_autosave, self.btn_import,
            self.btn_undo, self.btn_redo, self.btn_play, self.btn_stop,
            self.btn_play_clip, self.btn_split, self.btn_delete, self.btn_ripple_del,
            self.btn_shortcuts, self.btn_export,
        ]:
            b.setFocusPolicy(Qt.NoFocus)

        for w in [
            self.btn_projects, self.btn_save_proj, self.chk_autosave, self.btn_import, self._sep(),
            self.btn_undo, self.btn_redo, self._sep(),
            self.btn_play, self.btn_stop, self.btn_play_clip, self._sep(),
            self.btn_split, self.btn_delete, self.btn_ripple_del,
        ]:
            top_bar.addWidget(w)
        top_bar.addStretch()
        top_bar.addWidget(self.btn_shortcuts)
        top_bar.addWidget(self.btn_export)
        main_lay.addLayout(top_bar)

        # --- Timeline + Scrollbar + Meter ---
        tl_row = QHBoxLayout()
        tl_col = QVBoxLayout()
        tl_col.setSpacing(2)

        tl_tools = QHBoxLayout()
        self.lbl_project = QLabel("Project: Quick Session")
        self.lbl_project.setStyleSheet("color: #C4B5FD; font-weight: 600;")

        tl_tools.addWidget(self.lbl_project)
        tl_tools.addStretch()

        tl_tools.addWidget(QLabel("Playhead Speed:"))
        self.sl_scrub = QSlider(Qt.Horizontal)
        self.sl_scrub.setRange(10, 100)
        self.sl_scrub.setValue(45)
        self.sl_scrub.setFixedWidth(85)
        self.sl_scrub.valueChanged.connect(lambda v: self.timeline.set_scrub_speed(v / 100.0))
        tl_tools.addWidget(self.sl_scrub)

        btn_zout = QPushButton("Zoom -")
        btn_zin = QPushButton("Zoom +")
        btn_zfit = QPushButton("Fit")
        self.lbl_time = QLabel("00:00.00 / 00:00.00")
        self.lbl_time.setObjectName("timeLabel")

        self.timeline = WaveformTimelineWidget()
        self.hscroll = QScrollBar(Qt.Horizontal)
        self.hscroll.setRange(0, 0)
        self.hscroll.valueChanged.connect(self._on_scrollbar_moved)

        btn_zin.clicked.connect(lambda: self.timeline.zoom_in())
        btn_zout.clicked.connect(lambda: self.timeline.zoom_out())
        btn_zfit.clicked.connect(self.timeline.zoom_fit)

        self.timeline.playhead_moved.connect(self._on_user_scrub)
        self.timeline.track_selected.connect(self._on_track_selected)
        self.timeline.track_mute_toggled.connect(self._on_track_mute)
        self.timeline.track_solo_toggled.connect(self._on_track_solo)
        self.timeline.track_remove_requested.connect(self._on_track_remove)
        self.timeline.clip_selected.connect(self._on_clip_selected)
        self.timeline.clip_double_clicked.connect(self._on_clip_double_clicked)
        self.timeline.clip_trimmed.connect(self._on_clip_trimmed)
        self.timeline.split_requested.connect(self._split_at_time)
        self.timeline.delete_requested.connect(self._delete_clip_by_id)
        self.timeline.files_dropped.connect(self._on_files_dropped)
        self.timeline.view_changed.connect(self._sync_scrollbar)

        tl_tools.addWidget(btn_zout)
        tl_tools.addWidget(btn_zin)
        tl_tools.addWidget(btn_zfit)
        tl_tools.addWidget(self.lbl_time)

        tl_col.addLayout(tl_tools)
        tl_col.addWidget(self.timeline, 1)
        tl_col.addWidget(self.hscroll)

        self.meter = LevelMeterWidget()
        tl_row.addLayout(tl_col, 1)
        tl_row.addWidget(self.meter)
        main_lay.addLayout(tl_row, 1)

        # --- Bottom Studio Panels ---
        bottom_split = QSplitter(Qt.Horizontal)

        # LEFT PANEL: Auto-Edit, Peak Leveling & Cleanup
        left_box = QGroupBox("Track Cleanup, Silences & Peak Leveler")
        left_lay = QVBoxLayout(left_box)

        action_btns = QHBoxLayout()
        self.btn_auto_split = QPushButton("Auto-Split")
        self.btn_auto_split.setObjectName("primaryBtn")
        self.btn_auto_split.clicked.connect(self.auto_split_sentences)

        self.btn_rem_silence = QPushButton("Remove Silences")
        self.btn_rem_silence.clicked.connect(self.remove_silences)

        self.btn_close_gaps = QPushButton("Close Gaps")
        self.btn_close_gaps.clicked.connect(self.close_gaps)

        self.btn_level_peaks = QPushButton("Level Peaks (Tame Spikes)")
        self.btn_level_peaks.clicked.connect(self.level_active_track_peaks)

        action_btns.addWidget(self.btn_auto_split)
        action_btns.addWidget(self.btn_rem_silence)
        action_btns.addWidget(self.btn_close_gaps)
        action_btns.addWidget(self.btn_level_peaks)
        left_lay.addLayout(action_btns)

        grid_l = QGridLayout()
        self.sl_sil_thresh, self.lbl_sil_thresh = self._make_hslider(-55, -18, -34, " dB", trigger_fx=False)
        self.sl_min_sil, self.lbl_min_sil = self._make_hslider(10, 120, 28, "", scale=0.01, unit=" s", trigger_fx=False)
        self.sl_keep_gap, self.lbl_keep_gap = self._make_hslider(0, 50, 9, "", scale=0.01, unit=" s", trigger_fx=False)
        self.sl_ceil, self.lbl_ceil = self._make_hslider(-15, -1, -4, " dB", trigger_fx=True)
        self.sl_nr, self.lbl_nr = self._make_hslider(0, 40, 0, " dB", trigger_fx=True)

        self.chk_debreath = QCheckBox("De-Breath (Suppress Breaths)")
        self.chk_debreath.setChecked(False)
        self.chk_debreath.stateChanged.connect(self._on_fx_param_changed)
        self.sl_breath_thresh, self.lbl_breath_thresh = self._make_hslider(-45, -20, -33, " dB", trigger_fx=True)

        rows_l = [
            ("Silence Threshold:", self.sl_sil_thresh, self.lbl_sil_thresh),
            ("Min Silence Dur:", self.sl_min_sil, self.lbl_min_sil),
            ("Keep Gap Pause:", self.sl_keep_gap, self.lbl_keep_gap),
            ("Peak Ceiling:", self.sl_ceil, self.lbl_ceil),
            ("Noise Reduction:", self.sl_nr, self.lbl_nr),
        ]
        for r, (txt, sl, lbl) in enumerate(rows_l):
            grid_l.addWidget(QLabel(txt), r, 0)
            grid_l.addWidget(sl, r, 1)
            grid_l.addWidget(lbl, r, 2)
        grid_l.addWidget(self.chk_debreath, 5, 0)
        grid_l.addWidget(self.sl_breath_thresh, 5, 1)
        grid_l.addWidget(self.lbl_breath_thresh, 5, 2)
        left_lay.addLayout(grid_l)
        left_lay.addStretch()

        # RIGHT PANEL: 6-Band Equalizer & Dynamics
        right_box = QGroupBox("6-Band Equalizer, Gain & Dynamics (Starts Flat — You Control Everything)")
        right_lay = QVBoxLayout(right_box)

        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("Preset:"))
        self.cmb_preset = QComboBox()
        self.cmb_preset.addItems(list(self._presets.keys()))
        self.cmb_preset.currentTextChanged.connect(self._apply_preset)
        btn_save_preset = QPushButton("Save Preset")
        btn_save_preset.clicked.connect(self.save_preset)
        btn_reset_eq = QPushButton("Reset All Flat")
        btn_reset_eq.clicked.connect(self.reset_all_flat)

        preset_row.addWidget(self.cmb_preset, 1)
        preset_row.addWidget(btn_save_preset)
        preset_row.addWidget(btn_reset_eq)
        right_lay.addLayout(preset_row)

        eq_and_dyn = QHBoxLayout()
        eq_bands_layout = QHBoxLayout()
        self.eq_sliders = {}
        eq_specs = [
            ("sub_bass_db", "60 Hz\nSub", -12, 12, 0.0),
            ("bass_warmth_db", "110 Hz\nWarmth", -12, 12, 0.0),
            ("body_db", "220 Hz\nBody", -12, 12, 0.0),
            ("mud_cut_db", "450 Hz\nMud", -12, 12, 0.0),
            ("presence_db", "3.2 kHz\nClarity", -12, 12, 0.0),
            ("air_db", "8.5 kHz\nAir", -12, 12, 0.0),
        ]
        for key, title, lo, hi, default in eq_specs:
            col = QVBoxLayout()
            col.setAlignment(Qt.AlignHCenter)
            val_lbl = QLabel(f"{default:+.1f}")
            val_lbl.setAlignment(Qt.AlignCenter)
            val_lbl.setFixedWidth(44)
            sl = QSlider(Qt.Vertical)
            sl.setRange(int(lo * 10), int(hi * 10))
            sl.setValue(int(default * 10))
            sl.setMinimumHeight(110)
            sl.valueChanged.connect(
                lambda v, l=val_lbl: (l.setText(f"{v/10:+.1f}"), self._on_fx_param_changed())
            )
            title_lbl = QLabel(title)
            title_lbl.setAlignment(Qt.AlignCenter)
            title_lbl.setStyleSheet("color: #9D94B8; font-size: 10px;")
            col.addWidget(val_lbl)
            col.addWidget(sl, 1, Qt.AlignHCenter)
            col.addWidget(title_lbl)
            eq_bands_layout.addLayout(col)
            self.eq_sliders[key] = (sl, val_lbl)

        eq_and_dyn.addLayout(eq_bands_layout, 3)

        dyn_grid = QGridLayout()
        self.sl_gain, self.lbl_gain = self._make_hslider(-12, 18, 0, " dB", trigger_fx=True)
        self.sl_hp, self.lbl_hp = self._make_hslider(0, 150, 0, " Hz", trigger_fx=True)
        self.sl_deess, self.lbl_deess = self._make_hslider(0, 100, 0, "%", trigger_fx=True)
        self.sl_comp, self.lbl_comp = self._make_hslider(0, 100, 0, "%", trigger_fx=True)

        self.chk_limiter = QCheckBox("Limiter")
        self.chk_limiter.setChecked(False)
        self.chk_limiter.stateChanged.connect(self._on_fx_param_changed)

        self.chk_loudnorm = QCheckBox("Export LUFS:")
        self.chk_loudnorm.setChecked(False)
        self.chk_loudnorm.stateChanged.connect(self._on_fx_param_changed)
        self.sl_lufs, self.lbl_lufs = self._make_hslider(-20, -11, -14, " LUFS", trigger_fx=False)

        dyn_rows = [
            ("Output Gain:", self.sl_gain, self.lbl_gain),
            ("High-Pass:", self.sl_hp, self.lbl_hp),
            ("De-Esser:", self.sl_deess, self.lbl_deess),
            ("Compressor:", self.sl_comp, self.lbl_comp),
        ]
        for r, (txt, sl, lbl) in enumerate(dyn_rows):
            dyn_grid.addWidget(QLabel(txt), r, 0)
            dyn_grid.addWidget(sl, r, 1)
            dyn_grid.addWidget(lbl, r, 2)
        dyn_grid.addWidget(self.chk_limiter, 4, 0)
        dyn_grid.addWidget(self.chk_loudnorm, 5, 0)
        dyn_grid.addWidget(self.sl_lufs, 5, 1)
        dyn_grid.addWidget(self.lbl_lufs, 5, 2)
        eq_and_dyn.addLayout(dyn_grid, 2)

        right_lay.addLayout(eq_and_dyn)

        bottom_split.addWidget(left_box)
        bottom_split.addWidget(right_box)
        bottom_split.setSizes([500, 740])
        main_lay.addWidget(bottom_split)

        self.statusBar().showMessage("Ready — Drag & drop audio/video files, or click '+ Add Track / Import'.")

    def _sep(self) -> QFrame:
        f = QFrame()
        f.setFrameShape(QFrame.VLine)
        f.setStyleSheet("color: #2A2440;")
        return f

    def _make_hslider(
        self, lo: int, hi: int, val: int, suffix: str,
        scale: float = 1.0, unit: str = "", trigger_fx: bool = False
    ):
        sl = QSlider(Qt.Horizontal)
        sl.setRange(lo, hi)
        sl.setValue(val)
        disp = f"{val * scale:.2f}{unit}" if scale != 1.0 else f"{val}{suffix}"
        lbl = QLabel(disp)
        lbl.setFixedWidth(56)
        lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        def on_chg(v):
            lbl.setText(f"{v * scale:.2f}{unit}" if scale != 1.0 else f"{v}{suffix}")
            if trigger_fx:
                self._on_fx_param_changed()

        sl.valueChanged.connect(on_chg)
        return sl, lbl

    def _apply_shortcuts(self):
        for sc in self._shortcuts:
            sc.setParent(None)
            sc.deleteLater()
        self._shortcuts.clear()

        handlers = {
            "play_pause": self.toggle_play,
            "stop": self.stop_play,
            "split": self.split_at_playhead,
            "delete_clip": lambda: self.delete_selected_clip(False),
            "ripple_delete": lambda: self.delete_selected_clip(True),
            "auto_split": self.auto_split_sentences,
            "remove_silences": self.remove_silences,
            "close_gaps": self.close_gaps,
            "level_peaks": self.level_active_track_peaks,
            "add_track": self.import_file_as_track,
            "save_project": self.save_project_manual,
            "undo": self.undo,
            "redo": self.redo,
            "import_file": self.import_file_as_track,
            "export_file": self.export_file,
            "zoom_in": lambda: self.timeline.zoom_in(),
            "zoom_out": lambda: self.timeline.zoom_out(),
            "zoom_fit": self.timeline.zoom_fit,
        }
        for key, fn in handlers.items():
            seq = self._shortcut_map.get(key, "")
            if seq:
                sc = QShortcut(QKeySequence(seq), self)
                sc.setContext(Qt.ApplicationShortcut)
                sc.activated.connect(fn)
                self._shortcuts.append(sc)

    def open_shortcuts_dialog(self):
        dlg = ShortcutsDialog(self._shortcut_map, self)
        dlg.setStyleSheet(ICON_THEME_STYLESHEET)
        if dlg.exec():
            self._shortcut_map = dlg.get_shortcuts()
            with open(get_shortcuts_path(), "w", encoding="utf-8") as f:
                json.dump(self._shortcut_map, f, indent=2)
            self._apply_shortcuts()
            self.statusBar().showMessage("Keyboard shortcuts updated.")

    # --- Projects & Auto-Save ---
    def open_project(self, proj_file: str):
        self.player.stop()
        self.statusBar().showMessage("Loading project...")
        try:
            name, tracks, settings, playhead_s = load_project_file(proj_file)
        except Exception as e:
            QMessageBox.critical(self, "Open Project Error", str(e))
            return
        self._project_path = proj_file
        self._project_name = name
        self._tracks = tracks
        self._active_track_id = tracks[0].id if tracks else None
        self._apply_settings_to_ui(settings)
        self.timeline.set_tracks(self._tracks, self._active_track_id)
        self.timeline.set_playhead(playhead_s, follow=False)
        self.player.seek(playhead_s)
        self.timeline.zoom_fit()
        self.lbl_project.setText(f"Project: {name}")
        self._update_playback_buffer()
        self.statusBar().showMessage(f"Opened project '{name}' ({len(tracks)} tracks).")

    def save_project_manual(self):
        if not self._project_path:
            name, ok = QInputDialog.getText(self, "Save Project", "Project name:")
            if not ok or not name.strip():
                return
            from project_manager import create_project
            self._project_path = create_project(name.strip())
            self._project_name = name.strip()
            self.lbl_project.setText(f"Project: {self._project_name}")
        self._autosave()
        self.statusBar().showMessage(f"Saved project '{self._project_name}'.")

    def _on_autosave_toggled(self, state: int):
        if self.chk_autosave.isChecked():
            self._autosave_timer.start()
            self.statusBar().showMessage("Auto-Save enabled.")
        else:
            self._autosave_timer.stop()
            self.statusBar().showMessage("Auto-Save disabled.")

    def _autosave(self):
        if not self.chk_autosave.isChecked() or not self._tracks:
            return
        try:
            if not self._project_path:
                from project_manager import create_project
                self._project_path = create_project("AutoSave_Session")
                self._project_name = "AutoSave_Session"
                self.lbl_project.setText("Project: AutoSave_Session")
            save_project_file(
                self._project_path,
                self._project_name,
                self._tracks,
                self._current_settings(),
                self.player.position_s,
            )
            self.statusBar().showMessage(f"Auto-saved '{self._project_name}' -> {self._project_path}")
        except Exception:
            pass

    # --- Drag & Drop / Import Tracks ---
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if os.path.splitext(url.toLocalFile())[1].lower() in AUDIO_EXTS:
                    event.acceptProposedAction()
                    return

    def dropEvent(self, event):
        paths = [
            url.toLocalFile() for url in event.mimeData().urls()
            if os.path.splitext(url.toLocalFile())[1].lower() in AUDIO_EXTS
            and os.path.isfile(url.toLocalFile())
        ]
        if paths:
            self._on_files_dropped(paths)
            event.acceptProposedAction()

    def _on_files_dropped(self, paths: List[str]):
        for p in paths:
            self._load_file_as_track(p)

    def import_file_as_track(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Import Audio or Video Tracks", "",
            "Media Files (*.mp4 *.m4a *.mp3 *.wav *.aac *.flac *.ogg *.mkv *.mov);;All Files (*.*)"
        )
        for p in paths:
            self._load_file_as_track(p)

    def _load_file_as_track(self, path: str):
        self.statusBar().showMessage(f"Loading {os.path.basename(path)}...")
        self.btn_import.setEnabled(False)
        worker = WorkerThread(load_audio_ffmpeg, path, SAMPLE_RATE)
        worker.done.connect(lambda samples, p=path: self._on_track_loaded(p, samples))
        worker.error.connect(self._on_worker_error)
        self._worker = worker
        worker.start()

    def _on_track_loaded(self, path: str, samples: np.ndarray):
        self.btn_import.setEnabled(True)
        self._push_undo()
        name = os.path.splitext(os.path.basename(path))[0]
        tr = make_track(name, path, samples)
        self._tracks.append(tr)
        self._active_track_id = tr.id
        self.timeline.set_tracks(self._tracks, self._active_track_id)
        self.timeline.zoom_fit()
        self._update_playback_buffer()
        self._autosave()
        dur = len(samples) / SAMPLE_RATE
        self.statusBar().showMessage(f"Added track '{name}' ({dur:.1f}s).")

    def _on_worker_error(self, msg: str):
        self.btn_import.setEnabled(True)
        self.btn_export.setEnabled(True)
        QMessageBox.critical(self, "Clavity Error", msg)
        self.statusBar().showMessage("Error occurred.")

    # --- Track & Clip Actions ---
    def _active_track(self) -> Optional[Track]:
        if not self._tracks:
            return None
        tr = next((t for t in self._tracks if t.id == self._active_track_id), None)
        return tr or self._tracks[0]

    def _on_track_selected(self, track_id: str):
        self._active_track_id = track_id

    def _on_track_mute(self, track_id: str):
        tr = next((t for t in self._tracks if t.id == track_id), None)
        if tr:
            tr.muted = not tr.muted
            self.timeline.update()
            self._update_playback_buffer()

    def _on_track_solo(self, track_id: str):
        tr = next((t for t in self._tracks if t.id == track_id), None)
        if tr:
            tr.solo = not tr.solo
            self.timeline.update()
            self._update_playback_buffer()

    def _on_track_remove(self, track_id: str):
        idx = next((i for i, t in enumerate(self._tracks) if t.id == track_id), None)
        if idx is None:
            return
        self._push_undo()
        self._tracks.pop(idx)
        if self._active_track_id == track_id:
            self._active_track_id = self._tracks[0].id if self._tracks else None
        self.timeline.set_tracks(self._tracks, self._active_track_id)
        self._update_playback_buffer()
        self._autosave()

    def _on_clip_selected(self, track_id: str, clip: Optional[Clip]):
        self._selected_clip_track_id = track_id
        self._selected_clip = clip

    def _on_clip_trimmed(self, track_id: str, clip_id: str, new_s: float, new_e: float):
        self._update_playback_buffer()
        self._autosave()

    def _push_undo(self):
        snap = {
            "tracks": [
                (t.id, t.samples, [c.clone() for c in t.clips], t.name, t.source_path, t.volume_db, t.muted, t.solo)
                for t in self._tracks
            ]
        }
        self._undo_stack.append(snap)
        if len(self._undo_stack) > 30:
            self._undo_stack.pop(0)
        self._redo_stack.clear()

    def _restore_snap(self, snap: dict):
        restored = []
        for tid, samples, clips, name, src, vol, muted, solo in snap["tracks"]:
            tr = Track(id=tid, name=name, source_path=src, samples=samples, clips=clips, volume_db=vol, muted=muted, solo=solo)
            tr.rebuild_peaks()
            restored.append(tr)
        self._tracks = restored
        self._active_track_id = self._tracks[0].id if self._tracks else None
        self.timeline.set_tracks(self._tracks, self._active_track_id)
        self._update_playback_buffer()

    def undo(self):
        if not self._undo_stack:
            return
        cur = {
            "tracks": [
                (t.id, t.samples, [c.clone() for c in t.clips], t.name, t.source_path, t.volume_db, t.muted, t.solo)
                for t in self._tracks
            ]
        }
        self._redo_stack.append(cur)
        self._restore_snap(self._undo_stack.pop())

    def redo(self):
        if not self._redo_stack:
            return
        cur = {
            "tracks": [
                (t.id, t.samples, [c.clone() for c in t.clips], t.name, t.source_path, t.volume_db, t.muted, t.solo)
                for t in self._tracks
            ]
        }
        self._undo_stack.append(cur)
        self._restore_snap(self._redo_stack.pop())

    def auto_split_sentences(self):
        tr = self._active_track()
        if not tr or len(tr.samples) == 0:
            return
        self._push_undo()
        segs = detect_speech_segments(
            tr.samples, SAMPLE_RATE,
            threshold_db=float(self.sl_sil_thresh.value()),
            min_silence_s=self.sl_min_sil.value() * 0.01,
        )
        if not segs:
            self._undo_stack.pop()
            return
        tr.clips = [make_clip(s, e, s, f"S{i + 1}") for i, (s, e) in enumerate(segs)]
        self.timeline.set_tracks(self._tracks, tr.id)
        self._update_playback_buffer()
        self._autosave()
        self.statusBar().showMessage(f"Auto-split '{tr.name}' into {len(tr.clips)} clips.")

    def remove_silences(self):
        tr = self._active_track()
        if not tr or len(tr.samples) == 0:
            return
        self._push_undo()
        gap = self.sl_keep_gap.value() * 0.01
        segs = detect_speech_segments(
            tr.samples, SAMPLE_RATE,
            threshold_db=float(self.sl_sil_thresh.value()),
            min_silence_s=self.sl_min_sil.value() * 0.01,
        )
        if not segs:
            self._undo_stack.pop()
            return
        new_clips = []
        cursor = 0.0
        for i, (s, e) in enumerate(segs):
            c = make_clip(s, e, cursor, f"S{i + 1}")
            new_clips.append(c)
            cursor += c.duration + gap
        tr.clips = new_clips
        self.timeline.set_tracks(self._tracks, tr.id)
        self._update_playback_buffer()
        self._autosave()
        self.statusBar().showMessage(f"Removed silences on '{tr.name}' — {len(tr.clips)} clips.")

    def close_gaps(self):
        tr = self._active_track()
        if not tr or not tr.clips:
            return
        self._push_undo()
        gap = self.sl_keep_gap.value() * 0.01
        tr.clips.sort(key=lambda c: c.tl_start)
        cursor = 0.0
        for c in tr.clips:
            c.tl_start = cursor
            cursor += c.duration + gap
        self.timeline.set_tracks(self._tracks, tr.id)
        self._update_playback_buffer()
        self._autosave()
        self.statusBar().showMessage(f"Closed gaps on '{tr.name}' ({gap:.2f}s pause).")

    def level_active_track_peaks(self):
        """Tame loud spikes on the active track and update the visual waveform immediately."""
        tr = self._active_track()
        if not tr or len(tr.samples) == 0:
            return
        self._push_undo()
        ceil_db = float(self.sl_ceil.value())
        tr.samples = apply_peak_limiter_numpy(tr.samples, ceiling_db=ceil_db, gain_db=0.0)
        tr.rebuild_peaks()
        self.timeline.set_tracks(self._tracks, tr.id)
        self._update_playback_buffer()
        self.statusBar().showMessage(f"Leveled loud peaks on '{tr.name}' (ceiling {ceil_db:.0f} dB).")

    def split_at_playhead(self):
        self._split_at_time(self.player.position_s)

    def _split_at_time(self, t_tl: float):
        tr = self._active_track()
        if not tr:
            return
        target = next((c for c in tr.clips if c.tl_start + 0.05 < t_tl < c.tl_end - 0.05), None)
        if not target:
            return
        self._push_undo()
        offset = t_tl - target.tl_start
        split_src = target.src_start + offset
        right = make_clip(split_src, target.src_end, t_tl, target.label + "b")
        target.src_end = split_src
        idx = tr.clips.index(target)
        tr.clips.insert(idx + 1, right)
        self.timeline.set_tracks(self._tracks, tr.id)
        self._update_playback_buffer()
        self._autosave()

    def delete_selected_clip(self, ripple: bool = False):
        if self._selected_clip_track_id and self._selected_clip:
            self._delete_clip_by_id(self._selected_clip_track_id, self._selected_clip.id, ripple)

    def _delete_clip_by_id(self, track_id: str, clip_id: str, ripple: bool = False):
        tr = next((t for t in self._tracks if t.id == track_id), None)
        if not tr:
            return
        idx = next((i for i, c in enumerate(tr.clips) if c.id == clip_id), None)
        if idx is None:
            return
        self._push_undo()
        tr.clips.pop(idx)
        self._selected_clip = None
        if ripple and tr.clips:
            gap = self.sl_keep_gap.value() * 0.01
            tr.clips.sort(key=lambda c: c.tl_start)
            cursor = 0.0
            for c in tr.clips:
                c.tl_start = cursor
                cursor += c.duration + gap
        self.timeline.set_tracks(self._tracks, tr.id)
        self._update_playback_buffer()
        self._autosave()

    # --- Settings, EQ & Live Playback Mixing ---
    def _current_settings(self) -> MasteringSettings:
        return MasteringSettings(
            highpass_hz=float(self.sl_hp.value()),
            noise_reduction_db=float(self.sl_nr.value()),
            de_breath_enabled=self.chk_debreath.isChecked(),
            de_breath_thresh_db=float(self.sl_breath_thresh.value()),
            sub_bass_db=self.eq_sliders["sub_bass_db"][0].value() / 10.0,
            bass_warmth_db=self.eq_sliders["bass_warmth_db"][0].value() / 10.0,
            body_db=self.eq_sliders["body_db"][0].value() / 10.0,
            mud_cut_db=self.eq_sliders["mud_cut_db"][0].value() / 10.0,
            presence_db=self.eq_sliders["presence_db"][0].value() / 10.0,
            air_db=self.eq_sliders["air_db"][0].value() / 10.0,
            de_esser=self.sl_deess.value() / 100.0,
            compressor=self.sl_comp.value() / 100.0,
            limiter_enabled=self.chk_limiter.isChecked(),
            limiter_ceiling_db=float(self.sl_ceil.value()),
            output_gain_db=float(self.sl_gain.value()),
            loudnorm_enabled=self.chk_loudnorm.isChecked(),
            target_lufs=float(self.sl_lufs.value()),
        )

    def _apply_settings_to_ui(self, s: MasteringSettings):
        for w in [
            self.sl_hp, self.sl_nr, self.chk_debreath, self.sl_breath_thresh,
            self.sl_deess, self.sl_comp, self.chk_limiter, self.sl_ceil,
            self.sl_gain, self.chk_loudnorm, self.sl_lufs
        ]:
            w.blockSignals(True)
        self.sl_hp.setValue(int(s.highpass_hz))
        self.lbl_hp.setText(f"{int(s.highpass_hz)} Hz")
        self.sl_nr.setValue(int(s.noise_reduction_db))
        self.lbl_nr.setText(f"{int(s.noise_reduction_db)} dB")
        self.chk_debreath.setChecked(s.de_breath_enabled)
        self.sl_breath_thresh.setValue(int(s.de_breath_thresh_db))
        self.lbl_breath_thresh.setText(f"{int(s.de_breath_thresh_db)} dB")
        for k in self.eq_sliders:
            val = getattr(s, k)
            sl, lbl = self.eq_sliders[k]
            sl.blockSignals(True)
            sl.setValue(int(round(val * 10)))
            lbl.setText(f"{val:+.1f}")
            sl.blockSignals(False)
        self.sl_deess.setValue(int(round(s.de_esser * 100)))
        self.lbl_deess.setText(f"{int(round(s.de_esser * 100))}%")
        self.sl_comp.setValue(int(round(s.compressor * 100)))
        self.lbl_comp.setText(f"{int(round(s.compressor * 100))}%")
        self.chk_limiter.setChecked(s.limiter_enabled)
        self.sl_ceil.setValue(int(round(s.limiter_ceiling_db)))
        self.lbl_ceil.setText(f"{int(round(s.limiter_ceiling_db))} dB")
        self.sl_gain.setValue(int(round(s.output_gain_db)))
        self.lbl_gain.setText(f"{int(round(s.output_gain_db))} dB")
        self.chk_loudnorm.setChecked(s.loudnorm_enabled)
        self.sl_lufs.setValue(int(round(s.target_lufs)))
        self.lbl_lufs.setText(f"{int(round(s.target_lufs))} LUFS")
        for w in [
            self.sl_hp, self.sl_nr, self.chk_debreath, self.sl_breath_thresh,
            self.sl_deess, self.sl_comp, self.chk_limiter, self.sl_ceil,
            self.sl_gain, self.chk_loudnorm, self.sl_lufs
        ]:
            w.blockSignals(False)

    def _apply_preset(self, name: str):
        s = self._presets.get(name)
        if not s:
            return
        self._apply_settings_to_ui(s)
        self._on_fx_param_changed()

    def reset_all_flat(self):
        self.cmb_preset.setCurrentText("Flat / Original (Default)")
        self._apply_preset("Flat / Original (Default)")

    def save_preset(self):
        name, ok = QInputDialog.getText(self, "Save Preset", "Preset name:")
        if ok and name.strip():
            import re
            name = name.strip()
            safe = re.sub(r'[<>:"/\\|?*]+', "_", name).strip(".") or "Preset"
            s = self._current_settings()
            self._presets[name] = s
            path = os.path.join(get_presets_dir(), f"{safe}.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(asdict(s), f, indent=2)
            if self.cmb_preset.findText(name) == -1:
                self.cmb_preset.addItem(name)
            self.cmb_preset.setCurrentText(name)
            self.statusBar().showMessage(f"Saved preset '{name}'.")

    def _on_fx_param_changed(self):
        if self._tracks:
            self._fx_timer.start()

    def _update_playback_buffer(self):
        self._mix_buffer = assemble_tracks_mix(self._tracks, SAMPLE_RATE)
        self._update_time_label(self.player.position_s)
        if len(self._mix_buffer) == 0:
            self.player.set_buffer(self._mix_buffer, keep_pos=False)
            return
        settings = self._current_settings()
        if is_settings_flat(settings):
            self.player.set_buffer(self._mix_buffer, keep_pos=True)
            return

        if self._fx_worker is not None and self._fx_worker.isRunning():
            self._fx_timer.start()
            return
        self._fx_worker = WorkerThread(
            process_with_ffmpeg, self._mix_buffer, settings, SAMPLE_RATE, True
        )
        self._fx_worker.done.connect(lambda buf: self.player.set_buffer(buf, keep_pos=True))
        self._fx_worker.error.connect(self._on_worker_error)
        self._fx_worker.start()

    # --- Playback, Scrollbar & Export ---
    def toggle_play(self):
        if self.player.is_playing:
            self.player.pause()
        else:
            self.player.play()

    def stop_play(self):
        self.player.stop()
        self.timeline.set_playhead(0.0)
        self._update_time_label(0.0)

    def play_selected_clip(self):
        if self._selected_clip_track_id and self._selected_clip:
            self._on_clip_double_clicked(self._selected_clip_track_id, self._selected_clip)

    def _on_clip_double_clicked(self, track_id: str, clip: Clip):
        self.player.play(clip.tl_start, clip.tl_end)

    def _on_user_scrub(self, t: float):
        self.player.seek(t)
        self._update_time_label(t)

    def _on_playhead_pos(self, t: float):
        self.timeline.set_playhead(t, follow=self.player.is_playing)
        self._update_time_label(t)

    def _on_levels(self, peak_db: float, rms_db: float):
        self.meter.set_levels(peak_db, rms_db)

    def _on_playback_finished(self):
        self.meter.set_levels(-60.0, -60.0)

    def _update_time_label(self, t: float):
        tot = self.timeline.total_duration()
        self.lbl_time.setText(f"{self._fmt_time(t)} / {self._fmt_time(tot)}")

    def _fmt_time(self, s: float) -> str:
        m = int(s // 60)
        rem = s % 60
        return f"{m:02d}:{rem:05.2f}"

    def _sync_scrollbar(self):
        if self._syncing_scroll:
            return
        self._syncing_scroll = True
        tot = self.timeline.total_duration()
        vis = self.timeline.visible_duration()
        max_s = max(0.0, tot - vis * 0.2)
        self.hscroll.setRange(0, int(round(max_s * 100)))
        self.hscroll.setPageStep(max(10, int(round(vis * 100))))
        self.hscroll.setValue(int(round(self.timeline.scroll_s() * 100)))
        self._syncing_scroll = False

    def _on_scrollbar_moved(self, val: int):
        if self._syncing_scroll:
            return
        self._syncing_scroll = True
        self.timeline.set_scroll_s(val / 100.0)
        self._syncing_scroll = False

    def export_file(self):
        mix = assemble_tracks_mix(self._tracks, SAMPLE_RATE)
        if len(mix) == 0:
            QMessageBox.warning(self, "Export", "Nothing to export. Add a track first.")
            return
        tr0 = self._tracks[0] if self._tracks else None
        default_dir = os.path.dirname(tr0.source_path) if (tr0 and tr0.source_path) else ""
        base = self._project_name if self._project_path else (tr0.name if tr0 else "clavity_export")
        default_path = os.path.join(default_dir, f"{base}_clavity.mp4")

        out_path, _ = QFileDialog.getSaveFileName(
            self, "Export Audio Mix", default_path,
            "MP4 Audio (*.mp4);;M4A Audio (*.m4a);;MP3 320kbps (*.mp3);;WAV 24-bit (*.wav)"
        )
        if not out_path:
            return
        ext = os.path.splitext(out_path)[1].lstrip(".").lower() or "mp4"
        self.btn_export.setEnabled(False)
        self.statusBar().showMessage(f"Exporting {os.path.basename(out_path)}...")
        settings = self._current_settings()

        self._worker = WorkerThread(export_audio_file, mix, out_path, settings, ext, SAMPLE_RATE)
        self._worker.done.connect(lambda _: self._on_export_done(out_path))
        self._worker.error.connect(self._on_worker_error)
        self._worker.start()

    def _on_export_done(self, out_path: str):
        self.btn_export.setEnabled(True)
        self.statusBar().showMessage(f"Exported successfully: {out_path}")
        QMessageBox.information(self, "Export Complete", f"Saved audio to:\n{out_path}")

    def closeEvent(self, event):
        self._autosave()
        self.player.close()
        super().closeEvent(event)
