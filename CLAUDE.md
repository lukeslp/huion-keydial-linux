# CLAUDE.md

## What This Is

I configure the Huion Keydial Mini (K20) on Linux via a keyd web GUI. I click buttons on a visual layout to assign keys, combos, macros, or typed text, and switch between profiles (Claude Code, Krita, General) in one click. I open Claude Code in the cheat sheet by default.

## Stack

- **Backend:** Flask (Python 3.11+)
- **Frontend:** Vanilla JS + CSS, no build tools; Plus Jakarta Sans served from `static/fonts/`
- **Remapper:** keyd v2.6 (system daemon, evdev-level, works on Wayland); `setup.sh` builds the v2.6.0 tag if keyd is missing
- **Device:** Huion Keydial Mini `256c:8251` via Bluetooth (libwacom lists `256c:0069` for USB; not handled)

## Quick Start

```bash
./setup.sh                           # keyd, venv, sudo helper, systemd user service
# or, after setup:
source venv/bin/activate
python3 app.py --port 8484
# Open http://localhost:8484
```

General profile on GNOME needs workspace shortcuts for its Super+1/2/3 row:

```bash
gsettings set org.gnome.desktop.wm.keybindings switch-to-workspace-1 "['<Super>1']"
gsettings set org.gnome.desktop.wm.keybindings switch-to-workspace-2 "['<Super>2']"
gsettings set org.gnome.desktop.wm.keybindings switch-to-workspace-3 "['<Super>3']"
```

## Security model (keep it intact)

- `app.py` binds loopback only (`--host` must be loopback), answers only loopback `Host` names, and refuses cross-origin or non-JSON POSTs.
- `keyd_apply.py` is the root helper, installed as `/usr/local/bin/keyd-apply` with
  `USER ALL=(root) NOPASSWD: /usr/local/bin/keyd-apply ""` (no arguments). It reads the config on stdin,
  validates it as root (only `[ids]` = the Keydial, `[main]`, Keydial buttons, keys/macros/`timeout()`/modifier
  `layer()`), writes `/etc/keyd/keydial.conf` atomically and runs `keyd reload`.
- Never allow keyd's `command()` (runs as root), `include`, extra sections, or other device ids.
- Validation is allowlist-only: key and macro tokens must be keyd key names (`KEY_NAMES`), modifier combos of them, `NNNms` delays or one printable character; no parentheses inside tokens; typed text is sent as `{"id": "text"}` and turned into key presses on the server (`text_to_macro`).
- The helper must stay standard-library only and must not import from the repo when run as root.
- `app.py` imports the same validator, so UI and helper agree. Add a test in `tests/` for any new action type.

## Physical Button Map

Discovered via `sudo keyd monitor` — these are the raw keycodes the device sends:

```
Row 1: k            g         l          delete
Row 2: i            d         b          e
Row 3: s            z         c          v
Row 4: leftcontrol  leftalt   leftshift
Row 5: space        n
Standalone: enter (lower-right)
Dial push: playpause
Dial scroll: native page up/down (mouse device, no remap needed)
```

## Architecture

```
app.py               Flask app — parse/generate keyd .conf, request guards, apply via sudo helper
keyd_apply.py        Root helper + shared validator (DEVICE_ID, ALLOWED_KEYS live here)
templates/index.html Single-page UI with visual keydial layout
templates/layout.html Read-only cheat sheet
profiles/*.conf      Pre-built keyd configs (claude-code, general, krita)
tests/               pytest suite (python -m pytest; KEYD_CHECK=/path/to/keyd adds `keyd check`)
active.conf          Current working config (gitignored)
```

## Key Decisions

- **keyd over xdotool/xremap:** Works at evdev level, Wayland-compatible, device-specific configs
- **No dial remap:** Dial scroll works natively via the mouse HID interface. Dial push (playpause) IS remappable.
- **sudo via helper script:** Flask never runs as root. Single-purpose NOPASSWD helper that validates its input.
- **Own config file:** `/etc/keyd/keydial.conf`, not `default.conf`, so a user's keyboard config is untouched.
- **No build tools:** Edit HTML/JS/CSS directly.

## Commands

```bash
python3 app.py --port 8484          # Dev server (loopback only)
python -m pytest                     # Tests
sudo keyd monitor                    # Debug raw keycodes
sudo keyd check /etc/keyd/keydial.conf
sudo keyd reload                     # Manual reload
```
