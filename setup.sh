#!/bin/bash
# Installer for keydial-config — Huion Keydial Mini (K20) on Linux
# Installs keyd, Python venv, sudo helper, systemd service, desktop shortcut
# Package installs use apt (Debian, Ubuntu and derivatives). On other
# distributions, install python3-venv equivalents and keyd first.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PORT=8484
SERVICE_NAME="keydial-config"
KEYD_TAG="v2.6.0"
HELPER=/usr/local/bin/keyd-apply

GREEN='\033[0;32m'
RED='\033[0;31m'
DIM='\033[0;90m'
BOLD='\033[1m'
RESET='\033[0m'

step()  { echo -e "\n${GREEN}${BOLD}>>>${RESET} $1"; }
detail() { echo -e "    ${DIM}$1${RESET}"; }
fail()  { echo -e "${RED}${BOLD}>>> $1${RESET}" >&2; exit 1; }
apt_install() {
    command -v apt-get &>/dev/null || fail "Please install: $* (this installer only knows apt)"
    sudo apt-get install -y "$@"
}

# ── Python ──────────────────────────────────────────────────────────

step "Checking Python"
command -v python3 &>/dev/null || fail "Python 3 not found. Install it: sudo apt install python3 python3-venv"

PY_VER=$(python3 -c "import sys; v=sys.version_info; print(f'{v.major}.{v.minor}')")
PY_MINOR=$(python3 -c "import sys; print(sys.version_info.minor)")
[ "$PY_MINOR" -ge 11 ] || fail "Python 3.11+ required (found $PY_VER)"
detail "Python $PY_VER"

# Make sure python3-venv is available
if ! python3 -m venv --help &>/dev/null; then
    step "Installing python3-venv"
    apt_install python3-venv
fi

# ── keyd ────────────────────────────────────────────────────────────

step "Checking keyd"
if command -v keyd &>/dev/null; then
    detail "keyd already installed"
else
    step "Installing keyd $KEYD_TAG from source"
    apt_install build-essential git

    KEYD_TMP=$(mktemp -d)
    trap "rm -rf '$KEYD_TMP'" EXIT

    git clone --depth 1 --branch "$KEYD_TAG" https://github.com/rvaiya/keyd "$KEYD_TMP/keyd"
    make -C "$KEYD_TMP/keyd"
    sudo make -C "$KEYD_TMP/keyd" install
    sudo systemctl enable keyd
    sudo systemctl start keyd
    detail "keyd installed and running"

    trap - EXIT
    rm -rf "$KEYD_TMP"
fi

# ── Python venv + Flask ─────────────────────────────────────────────

step "Setting up Python environment"
if [ ! -d "$SCRIPT_DIR/venv" ]; then
    python3 -m venv "$SCRIPT_DIR/venv"
fi
"$SCRIPT_DIR/venv/bin/pip" install -q flask
detail "Flask installed in venv"

# ── Sudo helper ─────────────────────────────────────────────────────

step "Installing sudo helper"
# The helper runs as root, so it must use the system interpreter, never a
# python3 found on the user's PATH (pyenv, venv, ~/.local).
[ -x /usr/bin/python3 ] || fail "/usr/bin/python3 not found (the sudo helper needs the system Python)"
[ "$(stat -c %u /usr/bin/python3)" = "0" ] || fail "/usr/bin/python3 is not owned by root"
sudo install -o root -g root -m 0755 "$SCRIPT_DIR/keyd_apply.py" "$HELPER"

# NOPASSWD for this one helper only, and only with no arguments ("").
# The helper reads the config on stdin and refuses anything but Keydial bindings.
[[ "$USER" =~ ^[a-z_][a-z0-9_-]*$ ]] || fail "Unusual user name '$USER'; add the sudoers rule by hand"
SUDOERS_FILE="/etc/sudoers.d/keyd-apply"
SUDOERS_TMP=$(mktemp)
echo "$USER ALL=(root) NOPASSWD: $HELPER \"\"" > "$SUDOERS_TMP"
if ! sudo cmp -s "$SUDOERS_TMP" "$SUDOERS_FILE" 2>/dev/null; then
    sudo visudo -cf "$SUDOERS_TMP" >/dev/null || { rm -f "$SUDOERS_TMP"; fail "sudoers rule failed visudo check"; }
    sudo install -o root -g root -m 0440 "$SUDOERS_TMP" "$SUDOERS_FILE"
fi
rm -f "$SUDOERS_TMP"
detail "keyd-apply with NOPASSWD for $USER (no arguments)"
detail "Configs go to /etc/keyd/keydial.conf; an old /etc/keyd/default.conf written by"
detail "earlier versions is renamed to default.conf.keydial-old on the first apply"

# ── Systemd user service ────────────────────────────────────────────

step "Creating systemd service"
mkdir -p ~/.config/systemd/user

cat > ~/.config/systemd/user/${SERVICE_NAME}.service <<UNIT
[Unit]
Description=Keydial Config — Huion Keydial Mini GUI
After=network.target

[Service]
Type=simple
WorkingDirectory=$SCRIPT_DIR
ExecStart="$SCRIPT_DIR/venv/bin/python3" "$SCRIPT_DIR/app.py" --port $PORT
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
UNIT

systemctl --user daemon-reload
systemctl --user enable "$SERVICE_NAME"
systemctl --user restart "$SERVICE_NAME"
detail "Service running on port $PORT"

# ── Desktop shortcut ────────────────────────────────────────────────

step "Adding to app launcher"
DESKTOP_DIR="$HOME/.local/share/applications"
mkdir -p "$DESKTOP_DIR"

cat > "$DESKTOP_DIR/${SERVICE_NAME}.desktop" <<DESKTOP
[Desktop Entry]
Name=Keydial Config
Comment=Configure Huion Keydial Mini on Linux
Exec=xdg-open http://localhost:$PORT/layout
Icon=preferences-desktop-keyboard
Terminal=false
Type=Application
Categories=Settings;HardwareSettings;
Keywords=keydial;huion;keyboard;remap;keyd;
DESKTOP

update-desktop-database "$DESKTOP_DIR" 2>/dev/null || true
detail "Search 'Keydial' in your app launcher"

# ── Done ────────────────────────────────────────────────────────────

echo ""
echo -e "${GREEN}${BOLD}Done!${RESET}"
echo ""
echo "  Cheat sheet:  http://localhost:$PORT/layout"
echo "  Editor:       http://localhost:$PORT"
echo "  Service:      systemctl --user status $SERVICE_NAME"
echo "  Logs:         journalctl --user -u $SERVICE_NAME -f"
echo ""
