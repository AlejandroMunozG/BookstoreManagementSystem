@echo off
REM Builds Bookstore.exe for Windows. Double-click this file or run it in Command Prompt.
cd /d "%~dp0"

py -3 -c "import tkinter" 2>nul || (
  echo Python with Tkinter is required. Install Python 3.12 from https://www.python.org/downloads/
  pause
  exit /b 1
)

py -3 -m venv .build-venv
.build-venv\Scripts\python -m pip install --quiet --upgrade pip pyinstaller
.build-venv\Scripts\python -m PyInstaller --noconfirm --clean --windowed --name "Bookstore" --add-data "schema.sql;." main.py

echo.
echo Done: dist\Bookstore\Bookstore.exe
echo Data is stored in: %USERPROFILE%\BookstoreManagementSystem\bookstore.db
pause
