@echo off
echo Building Clavity Desktop App...
pyinstaller --noconfirm --onedir --windowed --name Clavity ^
  --icon "assets\Clavity-icon.ico" ^
  --paths "src" ^
  --exclude-module PySide6.QtNetwork ^
  --exclude-module PySide6.QtQml ^
  --exclude-module PySide6.QtQuick ^
  --exclude-module PySide6.QtOpenGL ^
  --exclude-module PySide6.QtPdf ^
  --add-binary "bin\ffmpeg.exe;bin" ^
  --add-data "assets\Clavity-icon.ico;." ^
  --add-data "assets\Clavity-icon.png;." ^
  "src\main.py"
echo Done! Output is in dist\Clavity\Clavity.exe
pause
