import ctypes
import os
import sys
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication
from main_window import ClavityMainWindow
from paths import get_icon_path


def main():
    if os.name == "nt":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Clavity.AudioStudio.App")
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setApplicationName("Clavity")
    app.setOrganizationName("Clavity Audio")
    icon_path = get_icon_path()
    if icon_path:
        app.setWindowIcon(QIcon(icon_path))
    win = ClavityMainWindow()
    win.show()
    win.show_project_launcher()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
