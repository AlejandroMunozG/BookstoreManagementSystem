#!/bin/bash
# Builds Bookstore.app for macOS. Run from Terminal:  bash build_mac.sh
# Build on a Mac for Mac users; Windows users run build_windows.bat on Windows.
#
# Needs Python from python.org. Apple's built-in python3 (Xcode Command Line
# Tools) uses an old Tk that draws blank windows on current macOS, so this
# script never uses it.
set -e
cd "$(dirname "$0")"

# Prefer well-established versions first: brand-new Python releases can be
# ahead of PyInstaller support.
PY=""
for v in 3.13 3.12 3.14 3.11 3.10 3.15; do
  candidate="/Library/Frameworks/Python.framework/Versions/$v/bin/python3"
  if [ -x "$candidate" ]; then PY="$candidate"; break; fi
done

if [ -z "$PY" ]; then
  echo "Python from python.org was not found."
  echo "Install the macOS installer for Python 3.13 from https://www.python.org/downloads/ and run this again."
  exit 1
fi

TK=$("$PY" -c "import tkinter; print(tkinter.TkVersion)" 2>/dev/null || echo 0)
if ! "$PY" -c "import sys; sys.exit(0 if float('$TK') >= 8.6 else 1)"; then
  echo "$PY has Tk $TK; Tk 8.6 or newer is required. Reinstall Python from python.org."
  exit 1
fi
echo "Using $("$PY" --version) with Tk $TK"

# Start clean: an old build environment may point at a different Python.
rm -rf .build-venv build dist
"$PY" -m venv .build-venv
.build-venv/bin/python -m pip install --quiet --upgrade pip pyinstaller
.build-venv/bin/python -m PyInstaller --noconfirm --clean --windowed \
  --name "Bookstore" --add-data "schema.sql:." main.py

echo ""
echo "Done: dist/Bookstore.app (built with $("$PY" --version), Tk $TK)"
echo "Data is stored in: ~/BookstoreManagementSystem/bookstore.db"
