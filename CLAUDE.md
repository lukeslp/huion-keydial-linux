# CLAUDE.md

## What This Is

Web GUI for configuring the Huion Keydial Mini (K20) on Linux via keyd. Click buttons on a visual layout to assign actions — keys, combos, macros, or typed text. Swap between profiles (Claude Code, Krita, General) in one click.

## Stack

- **Backend:** Flask (Python 3.12)
- **Frontend:** Vanilla JS + CSS, no build tools
- **Remapper:** keyd v2.6+ (system daemon, evdev-level, works on Wayland)
- **Device:** Huion Keydial Mini `256c:8251` via Bluetooth

## Quick Start

```bash
cd ~/workspace/keydial-config
source venv/bin/activate
python3 app.py --port 8484
# Open http://localhost:8484
```

## Setup (one-time)

```bash
# 1. Install the sudo helper
sudo cp keyd-apply.sh /usr/local/bin/keyd-apply
sudo chmod +x /usr/local/bin/keyd-apply
echo "coolhand ALL=(ALL) NOPASSWD: /usr/local/bin/keyd-apply" | sudo tee /etc/sudoers.d/keyd-apply

# 2. Enable workspace shortcuts (for top-row desktop switching)
gsettings set org.gnome.desktop.wm.keybindings switch-to-workspace-1 "['<Super>1']"
gsettings set org.gnome.desktop.wm.keybindings switch-to-workspace-2 "['<Super>2']"
gsettings set org.gnome.desktop.wm.keybindings switch-to-workspace-3 "['<Super>3']"

# 3. Venv
python3 -m venv venv && source venv/bin/activate && pip install flask
```

## Physical Button Map

Discovered via `sudo keyd monitor` — these are the raw keycodes the device sends:

```
Row 1: k       g       l       delete
Row 2: i       d       b       e
Row 3: s       z       c       v
Row 4: lctrl   lalt    lshift
Row 5: space   n
Standalone: enter (lower-right)
Dial push: playpause
Dial scroll: native page up/down (mouse device, no remap needed)
```

## Architecture

```
app.py              Flask app — parse/generate keyd .conf, apply via sudo helper
keyd-apply.sh       Copies .conf to /etc/keyd/ and runs keyd reload (sudo)
templates/index.html Single-page UI with visual keydial layout
profiles/*.conf     Pre-built keyd configs (claude-code, general, krita)
active.conf         Current working config (gitignored)
```

## Key Decisions

- **keyd over xdotool/xremap:** Works at evdev level, Wayland-compatible, device-specific configs
- **No dial remap:** Dial scroll works natively via the mouse HID interface. Dial push (playpause) IS remappable.
- **sudo via helper script:** Flask never runs as root. Single-purpose NOPASSWD script.
- **No build tools:** Matches project conventions. Edit HTML/JS/CSS directly.

## Commands

```bash
python3 app.py --port 8484          # Dev server
python3 app.py --host 0.0.0.0      # LAN-accessible
sudo keyd monitor                    # Debug raw keycodes
sudo keyd reload                     # Manual reload after editing /etc/keyd/default.conf
```
