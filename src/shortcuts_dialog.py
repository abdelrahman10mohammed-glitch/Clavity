from typing import Dict
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QKeySequenceEdit,
    QPushButton, QGridLayout, QDialogButtonBox
)
from PySide6.QtGui import QKeySequence


DEFAULT_SHORTCUTS: Dict[str, str] = {
    "play_pause": "Space",
    "stop": "Escape",
    "split": "S",
    "delete_clip": "Delete",
    "ripple_delete": "Shift+Delete",
    "auto_split": "Ctrl+Shift+S",
    "remove_silences": "Ctrl+R",
    "close_gaps": "Ctrl+G",
    "level_peaks": "Ctrl+L",
    "add_track": "Ctrl+T",
    "save_project": "Ctrl+S",
    "undo": "Ctrl+Z",
    "redo": "Ctrl+Y",
    "import_file": "Ctrl+O",
    "export_file": "Ctrl+E",
    "zoom_in": "Ctrl+=",
    "zoom_out": "Ctrl+-",
    "zoom_fit": "F",
}

ACTION_LABELS: Dict[str, str] = {
    "play_pause": "Play / Pause",
    "stop": "Stop Playback",
    "split": "Split Clip at Playhead",
    "delete_clip": "Delete Selected Clip",
    "ripple_delete": "Ripple Delete Clip",
    "auto_split": "Auto-Split Sentences",
    "remove_silences": "Remove Silences",
    "close_gaps": "Close Gaps (Ripple)",
    "level_peaks": "Level Peaks (Tame Loud Spikes)",
    "add_track": "Add New Track",
    "save_project": "Save Project",
    "undo": "Undo",
    "redo": "Redo",
    "import_file": "Import Audio/Video",
    "export_file": "Export Mastered Audio",
    "zoom_in": "Zoom In",
    "zoom_out": "Zoom Out",
    "zoom_fit": "Zoom Fit",
}


class ShortcutsDialog(QDialog):
    def __init__(self, current_map: Dict[str, str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Keyboard Shortcuts — Clavity")
        self.resize(440, 560)
        self._edits: Dict[str, QKeySequenceEdit] = {}

        lay = QVBoxLayout(self)
        grid = QGridLayout()
        for row, (key, label) in enumerate(ACTION_LABELS.items()):
            grid.addWidget(QLabel(label), row, 0)
            edit = QKeySequenceEdit(QKeySequence(current_map.get(key, DEFAULT_SHORTCUTS[key])))
            grid.addWidget(edit, row, 1)
            self._edits[key] = edit
        lay.addLayout(grid)

        btn_row = QHBoxLayout()
        btn_reset = QPushButton("Reset Defaults")
        btn_reset.clicked.connect(self._reset_defaults)
        btn_row.addWidget(btn_reset)
        btn_row.addStretch()

        boxes = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        boxes.accepted.connect(self.accept)
        boxes.rejected.connect(self.reject)
        btn_row.addWidget(boxes)
        lay.addLayout(btn_row)

    def _reset_defaults(self):
        for k, edit in self._edits.items():
            edit.setKeySequence(QKeySequence(DEFAULT_SHORTCUTS[k]))

    def get_shortcuts(self) -> Dict[str, str]:
        return {
            k: edit.keySequence().toString(QKeySequence.PortableText)
            for k, edit in self._edits.items()
        }
