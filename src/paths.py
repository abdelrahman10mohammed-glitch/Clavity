import os
import sys


def get_app_dir() -> str:
    """Return the root application directory (works both in dev and PyInstaller)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def get_user_data_dir() -> str:
    """Centralized per-user data directory so all updates share the same projects & settings."""
    local_app = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    d = os.path.join(local_app, "Clavity")
    os.makedirs(d, exist_ok=True)
    return d


def _resolve_resource(rel_path: str) -> str:
    app_dir = get_app_dir()
    p = os.path.join(app_dir, rel_path)
    if os.path.isfile(p):
        return p
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        mp = os.path.join(sys._MEIPASS, rel_path)
        if os.path.isfile(mp):
            return mp
    return ""


def get_ffmpeg_path() -> str:
    return _resolve_resource(os.path.join("bin", "ffmpeg.exe")) or "ffmpeg"


def get_ffprobe_path() -> str:
    return _resolve_resource(os.path.join("bin", "ffprobe.exe")) or "ffprobe"


def get_icon_path() -> str:
    return (
        _resolve_resource("Clavity-icon.ico")
        or _resolve_resource("Clavity-icon.png")
        or _resolve_resource(os.path.join("assets", "Clavity-icon.ico"))
        or _resolve_resource(os.path.join("assets", "Clavity-icon.png"))
    )


def get_presets_dir() -> str:
    d = os.path.join(get_user_data_dir(), "presets")
    os.makedirs(d, exist_ok=True)
    return d


def get_projects_dir() -> str:
    d = os.path.join(get_user_data_dir(), "projects")
    os.makedirs(d, exist_ok=True)
    return d


def get_shortcuts_path() -> str:
    return os.path.join(get_user_data_dir(), "shortcuts.json")
