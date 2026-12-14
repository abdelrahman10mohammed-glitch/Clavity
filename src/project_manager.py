import json
import os
import re
from dataclasses import asdict
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QPushButton, QInputDialog, QMessageBox
)

from audio_engine import Clip, Track, MasteringSettings, load_audio_ffmpeg, SAMPLE_RATE
from paths import get_projects_dir


def _safe_name(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*]+', "_", name.strip())
    return cleaned or "Untitled_Project"


def list_projects() -> List[Dict]:
    pdir = get_projects_dir()
    items = []
    for entry in os.listdir(pdir):
        proj_file = os.path.join(pdir, entry, "project.clavity.json")
        if os.path.isfile(proj_file):
            try:
                with open(proj_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                mtime = os.path.getmtime(proj_file)
                items.append({
                    "name": data.get("name", entry),
                    "path": proj_file,
                    "updated_at": data.get("updated_at", ""),
                    "mtime": mtime,
                    "track_count": len(data.get("tracks", [])),
                })
            except Exception:
                pass
    items.sort(key=lambda x: (x["updated_at"], x["mtime"]), reverse=True)
    return items


def create_project(name: str) -> str:
    safe = _safe_name(name)
    folder = os.path.join(get_projects_dir(), safe)
    os.makedirs(folder, exist_ok=True)
    proj_file = os.path.join(folder, "project.clavity.json")
    data = {
        "name": name.strip() or safe,
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "playhead_s": 0.0,
        "settings": asdict(MasteringSettings()),
        "tracks": [],
    }
    with open(proj_file, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    return proj_file


def save_project_file(
    proj_file: str,
    name: str,
    tracks: List[Track],
    settings: MasteringSettings,
    playhead_s: float,
) -> None:
    if not proj_file:
        return
    os.makedirs(os.path.dirname(proj_file), exist_ok=True)
    data = {
        "name": name,
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "playhead_s": playhead_s,
        "settings": asdict(settings),
        "tracks": [t.clone_meta() for t in tracks],
    }
    tmp_path = proj_file + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, proj_file)


def load_project_file(proj_file: str) -> Tuple[str, List[Track], MasteringSettings, float]:
    with open(proj_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    name = data.get("name", os.path.basename(os.path.dirname(proj_file)))
    playhead_s = float(data.get("playhead_s", 0.0))

    raw_s = data.get("settings", {})
    valid_fields = {k: v for k, v in raw_s.items() if hasattr(MasteringSettings, k)}
    settings = MasteringSettings(**valid_fields)

    tracks: List[Track] = []
    for td in data.get("tracks", []):
        src = td.get("source_path", "")
        samples = load_audio_ffmpeg(src, SAMPLE_RATE) if (src and os.path.isfile(src)) else None
        tr = Track(
            id=td["id"],
            name=td.get("name", "Track"),
            source_path=src,
            volume_db=float(td.get("volume_db", 0.0)),
            muted=bool(td.get("muted", False)),
            solo=bool(td.get("solo", False)),
            clips=[
                Clip(
                    id=cd["id"],
                    src_start=float(cd["src_start"]),
                    src_end=float(cd["src_end"]),
                    tl_start=float(cd["tl_start"]),
                    label=cd.get("label", ""),
                    source_track_id=cd.get("source_track_id", ""),
                )
                for cd in td.get("clips", [])
            ],
        )
        if samples is not None:
            tr.samples = samples
            tr.rebuild_peaks()
        tracks.append(tr)

    return name, tracks, settings, playhead_s


class ProjectLauncherDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Clavity — Projects")
        self.resize(500, 380)
        self.selected_project_path: Optional[str] = None

        lay = QVBoxLayout(self)
        hdr = QLabel("Open an existing project (auto-saved) or create a new one:")
        hdr.setStyleSheet("font-size: 13px; font-weight: 600; color: #EDE9FE;")
        lay.addWidget(hdr)

        self.list_widget = QListWidget()
        self.list_widget.itemDoubleClicked.connect(self._open_selected)
        lay.addWidget(self.list_widget, 1)

        self._refresh_list()

        btns = QHBoxLayout()
        btn_new = QPushButton("+ New Project")
        btn_new.setObjectName("primaryBtn")
        btn_new.clicked.connect(self._new_project)

        btn_open = QPushButton("Open Selected")
        btn_open.clicked.connect(self._open_selected)

        btn_quick = QPushButton("Quick Session (No Save)")
        btn_quick.clicked.connect(self.reject)

        btns.addWidget(btn_new)
        btns.addWidget(btn_open)
        btns.addStretch()
        btns.addWidget(btn_quick)
        lay.addLayout(btns)

    def _refresh_list(self):
        self.list_widget.clear()
        for p in list_projects():
            txt = f"{p['name']}   —   {p['track_count']} track(s)   •   Last saved: {p['updated_at']}"
            item = QListWidgetItem(txt)
            item.setData(Qt.UserRole, p["path"])
            self.list_widget.addItem(item)
        if self.list_widget.count() > 0:
            self.list_widget.setCurrentRow(0)

    def _new_project(self):
        name, ok = QInputDialog.getText(self, "New Project", "Project name:")
        if ok and name.strip():
            self.selected_project_path = create_project(name.strip())
            self.accept()

    def _open_selected(self):
        item = self.list_widget.currentItem()
        if not item:
            QMessageBox.information(self, "Projects", "Select a project or click '+ New Project'.")
            return
        self.selected_project_path = item.data(Qt.UserRole)
        self.accept()
