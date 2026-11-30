# keydial-config

Web GUI for remapping the Huion Keydial Mini (K20) on Linux. Click buttons on a visual layout to assign actions — keys, combos, macros, or typed text. Swap between profiles in one click.

Built on [keyd](https://github.com/rvaiya/keyd), so it works at the evdev level and supports Wayland natively.

## Why

The Keydial Mini ships with Windows-only configuration software. On Linux, keyd can remap it — but editing `.conf` files by hand means memorizing which physical button sends which keycode. This shows you the device layout and lets you assign actions by clicking.

## How it works

```
Browser UI  →  Flask API (127.0.0.1)  →  validated .conf  →  sudo keyd-apply (stdin)  →  /etc/keyd/keydial.conf + keyd reload
```

- Flask reads and writes keyd `.conf` files and never runs as root
- The server only listens on loopback, ignores requests whose `Host` is not a loopback name (DNS rebinding), and refuses cross-site or non-JSON writes
- The sudo helper (`keyd_apply.py`, installed as `/usr/local/bin/keyd-apply`) takes no arguments, reads the config on stdin and checks it again as root: one `[ids]` entry for the Keydial, a `[main]` section, and bindings for the Keydial's own buttons to keys, combos, macros, tap/hold `timeout()` pairs or modifier layers. every key and macro token must be a keyd key name, a delay or a single character, so typed text reaches keyd only as key presses. keyd's `command()` (which runs shell commands as root), `include`, other sections and other devices are refused
- The config is written to its own file, `/etc/keyd/keydial.conf`, so an existing `/etc/keyd/default.conf` for your keyboard is left alone

## Install

Requires Python 3.11+, systemd, `/usr/bin/python3` (the helper runs on the system Python) and a Huion Keydial Mini paired over Bluetooth. The installer handles the rest — keyd, venv, sudo helper, systemd user service, desktop shortcut. It installs packages with apt, so it runs as-is on Debian, Ubuntu and their derivatives; elsewhere, install keyd and Python's venv module from your package manager first and the installer skips those steps.

```bash
git clone https://github.com/lukeslp/huion-keydial-linux.git
cd huion-keydial-linux
./setup.sh
```

That's it. The GUI starts automatically and survives reboots. Search "Keydial" in your app launcher to open it.

- **Cheat sheet**: http://localhost:8484/layout
- **Editor**: http://localhost:8484

If keyd is missing, the installer builds keyd v2.6.0 from source.

### Updating

Pull and run `./setup.sh` again. It replaces the sudo helper and the sudoers rule. If you installed before November 30, 2026, do this now: the earlier helper and its sudoers rule let any program running as you install a keyd config that keyd would act on as root. Earlier versions wrote the Keydial config to `/etc/keyd/default.conf`; the first apply with the new helper renames that file to `default.conf.keydial-old` if it was written by this tool, and refuses to apply (with a message naming the file) if some other config also lists the Keydial.

### Manual setup

If you'd rather not run the installer:

```bash
python3 -m venv venv && source venv/bin/activate
pip install flask

# Sudo helper (lets Flask apply configs without running as root)
sudo install -o root -g root -m 0755 keyd_apply.py /usr/local/bin/keyd-apply
# NOPASSWD for the helper only, with no arguments allowed ("")
echo "$USER ALL=(root) NOPASSWD: /usr/local/bin/keyd-apply \"\"" > /tmp/keyd-apply.sudoers
sudo visudo -cf /tmp/keyd-apply.sudoers && \
  sudo install -o root -g root -m 0440 /tmp/keyd-apply.sudoers /etc/sudoers.d/keyd-apply

# Run manually
python3 app.py --port 8484
```

The server only binds to loopback addresses; `--host 0.0.0.0` is refused, because anyone who can reach it can change your keyd config.

### Profiles

Ships with three profiles:

- **claude-code** — Arrow diamond on the physical cluster, tap/hold dual-action for quality gates, slash commands across the device
- **general** — Desktop navigation, clipboard shortcuts, workspace switching
- **krita** — Brush tools, layer management, view controls

Pick one from the dropdown, customize it, Save & Apply.

The general profile's top row sends Super+1/2/3. GNOME does not bind those to workspaces by default:

```bash
gsettings set org.gnome.desktop.wm.keybindings switch-to-workspace-1 "['<Super>1']"
gsettings set org.gnome.desktop.wm.keybindings switch-to-workspace-2 "['<Super>2']"
gsettings set org.gnome.desktop.wm.keybindings switch-to-workspace-3 "['<Super>3']"
```

### Custom macros

Type any text in the custom macro field and the device plays it back keystroke-by-keystroke. Check "+Enter" to append a return. Good for slash commands or anything you type often. keyd types characters using US-layout key positions; non-ASCII characters need keyd's Unicode setup (see `man keyd`).

## Device ids

keyd identifies the Keydial Mini as `256c:8251` when it is paired over Bluetooth (`256c` is Huion's vendor id). That is the id this tool writes. [libwacom](https://github.com/linuxwacom/libwacom/blob/master/data/huion-keydial-k20.tablet) lists the same device as `256c:0069` over USB; wired mode is not configured here and is untested. keyd 2.5 and later print a third part after the product id (`256c:8251:xxxxxxxx`); the two-part id still matches.

## Physical button map

The Keydial Mini sends these raw keycodes (discovered via `sudo keyd monitor`):

```
Row 1:  k             g         l          delete
Row 2:  i             d         b          e
Row 3:  s             z         c          v
Row 4:  leftcontrol   leftalt   leftshift
Row 5:  space         n
Standalone: enter
Dial push: playpause
Dial scroll: page up / page down (native, no remap needed)
```

## Project structure

```
setup.sh              Installer — keyd, venv, sudo helper, systemd service, desktop shortcut
app.py                Flask app — parse/generate keyd .conf, apply via sudo helper
keyd_apply.py         Sudo helper — validates the config on stdin, writes /etc/keyd/keydial.conf, reloads keyd
templates/index.html  Editor UI with visual keydial layout
templates/layout.html Read-only quick reference view
static/fonts/         Plus Jakarta Sans, served locally (SIL OFL 1.1, see NOTICE)
profiles/*.conf       Pre-built keyd configs
tests/                pytest suite: request guards, config validation, helper behavior
```

## Tests

```bash
pip install flask pytest
python -m pytest
```

Set `KEYD_CHECK=/path/to/keyd` to also run keyd's own parser (`keyd check`) over the shipped profiles and generated configs.

## Adapting to other devices

The device id and the set of buttons are defined in two places: `DEVICE_ID` and `ALLOWED_KEYS` at the top of `keyd_apply.py` (what the root helper accepts) and the `LAYOUT` dict in `app.py` (what the UI draws). To support a different keyd-compatible device:

1. Run `sudo keyd monitor`, press every button, and record the keycodes
2. Update `DEVICE_ID` and `ALLOWED_KEYS` in `keyd_apply.py` and `LAYOUT` in `app.py` (the app refuses to start if the two key sets differ)
3. Add or modify profiles in `profiles/`
4. Re-run `./setup.sh` so the installed helper matches

## License

MIT. Plus Jakarta Sans is licensed under the SIL Open Font License 1.1; see `NOTICE`.
