#!/usr/bin/env bash
# Platform Builder installer for Linux. Installs Python 3 (>=3.10) and Node.js/npm if missing,
# copies the app to ~/.local/share/PlatformBuilder, creates a venv and a menu entry.
set -euo pipefail

SRC_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_DIR="${PB_INSTALL_DIR:-$HOME/.local/share/PlatformBuilder}"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="$HOME/.local/share/applications"

SUDO=""; [ "$(id -u)" -ne 0 ] && SUDO="sudo"

py_ok() { command -v python3 >/dev/null && python3 -c 'import sys,venv; sys.exit(sys.version_info < (3,10))' 2>/dev/null; }

install_pkgs() { # $1 = what is missing (python|node)
  if   command -v apt-get >/dev/null; then
    $SUDO apt-get update
    [ "$1" = python ] && $SUDO apt-get install -y python3 python3-venv python3-pip libegl1 libxkbcommon-x11-0 libxcb-cursor0
    [ "$1" = node ]   && $SUDO apt-get install -y nodejs npm
  elif command -v dnf >/dev/null; then
    [ "$1" = python ] && $SUDO dnf install -y python3 python3-pip mesa-libEGL libxkbcommon-x11
    [ "$1" = node ]   && $SUDO dnf install -y nodejs npm
  elif command -v pacman >/dev/null; then
    [ "$1" = python ] && $SUDO pacman -S --needed --noconfirm python python-pip
    [ "$1" = node ]   && $SUDO pacman -S --needed --noconfirm nodejs npm
  elif command -v zypper >/dev/null; then
    [ "$1" = python ] && $SUDO zypper install -y python3 python3-pip
    [ "$1" = node ]   && $SUDO zypper install -y nodejs npm
  else
    echo "Unsupported distribution: please install $1 manually and re-run." >&2; exit 1
  fi
}

echo "==> Checking Python"
py_ok || { echo "Python >= 3.10 not found, installing..."; install_pkgs python; }
py_ok || { echo "Python >= 3.10 is still unavailable." >&2; exit 1; }

echo "==> Checking Node.js"
command -v npm >/dev/null || { echo "npm not found, installing..."; install_pkgs node; }

echo "==> Copying application to $APP_DIR"
mkdir -p "$APP_DIR"
if command -v rsync >/dev/null; then
  rsync -a --delete --exclude 'venv' --exclude '.venv' --exclude '.git' --exclude '.idea' \
        --exclude '__pycache__' --exclude 'node_modules' --exclude 'Installer' --exclude 'dist' \
        --exclude 'src/generated' --exclude 'tmp' \
        --filter 'P .venv' --filter 'P src/generated' --filter 'P src/settings/session.json' \
        "$SRC_DIR/.." "$APP_DIR/"
else
  tar -C "$SRC_DIR/.." --exclude=venv --exclude=.venv --exclude=.git --exclude=.idea --exclude=__pycache__ \
      --exclude=node_modules --exclude=Installer --exclude=dist --exclude=src/generated --exclude=tmp -cf - . | tar -C "$APP_DIR" -xf -
fi

echo "==> Creating virtual environment and installing requirements"
python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/python" -m pip install --upgrade pip
"$APP_DIR/.venv/bin/python" -m pip install -r "$APP_DIR/requirements.txt"

echo "==> Installing launcher"
mkdir -p "$BIN_DIR" "$APPS_DIR"
cat > "$BIN_DIR/platformbuilder" <<LAUNCH
#!/usr/bin/env bash
cd "$APP_DIR/src"
exec "$APP_DIR/.venv/bin/python" "$APP_DIR/src/main.py" "\$@"
LAUNCH
chmod +x "$BIN_DIR/platformbuilder"
cat > "$APPS_DIR/platformbuilder.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Platform Builder
Comment=Build web platforms from ontology-described Python code
Exec=$BIN_DIR/platformbuilder
Path=$APP_DIR/src
Icon=$APP_DIR/src/assets/icon.png
Terminal=false
Categories=Development;
DESK

echo "Done. Run 'platformbuilder' (make sure $BIN_DIR is in your PATH) or use the application menu."
