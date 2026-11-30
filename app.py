"""Keydial Config — Web GUI for Huion Keydial Mini (K20) key remapping via keyd."""

import ipaddress
import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, jsonify, render_template, request

from keyd_apply import ALLOWED_KEYS, DEVICE_ID, ConfigError, validate_action, validate_config

app = Flask(__name__)

PROFILES_DIR = Path(__file__).parent / "profiles"
ACTIVE_CONF = Path(__file__).parent / "active.conf"
SYSTEM_CONF = Path("/etc/keyd/keydial.conf")
HELPER = "/usr/local/bin/keyd-apply"
PROFILE_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")

# Physical layout: row definitions mapping position → raw keycode
# Derived from evtest/keyd monitor capture of the actual device
LAYOUT = {
    "rows": [
        {"keys": ["k", "g", "l", "delete"]},
        {"keys": ["i", "d", "b", "e"]},
        {"keys": ["s", "z", "c", "v"]},
        {"keys": ["leftcontrol", "leftalt", "leftshift"]},
        {"keys": ["space", "n"]},
    ],
    "standalone": ["enter"],
    "dial_push": "playpause",
    "dial_scroll": "native (page up/down)",
    "device_id": DEVICE_ID,
}

_LAYOUT_KEYS = {k for row in LAYOUT["rows"] for k in row["keys"]}
_LAYOUT_KEYS |= set(LAYOUT["standalone"]) | {LAYOUT["dial_push"]}
# keyd_apply.ALLOWED_KEYS is what the root helper accepts; keep them in step.
if _LAYOUT_KEYS != ALLOWED_KEYS:
    raise RuntimeError("LAYOUT and keyd_apply.ALLOWED_KEYS disagree")

# Actions available in the UI
ACTIONS = {
    "keys": [
        {"id": "escape", "label": "Escape", "keyd": "escape"},
        {"id": "enter", "label": "Enter", "keyd": "enter"},
        {"id": "tab", "label": "Tab", "keyd": "tab"},
        {"id": "shift-tab", "label": "Shift+Tab", "keyd": "S-tab"},
        {"id": "up", "label": "Up Arrow", "keyd": "up"},
        {"id": "down", "label": "Down Arrow", "keyd": "down"},
        {"id": "left", "label": "Left Arrow", "keyd": "left"},
        {"id": "right", "label": "Right Arrow", "keyd": "right"},
        {"id": "backspace", "label": "Backspace", "keyd": "backspace"},
        {"id": "delete-key", "label": "Delete", "keyd": "delete"},
        {"id": "space-key", "label": "Space", "keyd": "space"},
        {"id": "home", "label": "Home", "keyd": "home"},
        {"id": "end", "label": "End", "keyd": "end"},
        {"id": "pageup", "label": "Page Up", "keyd": "pageup"},
        {"id": "pagedown", "label": "Page Down", "keyd": "pagedown"},
    ],
    "combos": [
        {"id": "ctrl-c", "label": "Ctrl+C", "keyd": "C-c"},
        {"id": "ctrl-z", "label": "Ctrl+Z", "keyd": "C-z"},
        {"id": "ctrl-a", "label": "Ctrl+A", "keyd": "C-a"},
        {"id": "ctrl-l", "label": "Ctrl+L (clear)", "keyd": "C-l"},
        {"id": "ctrl-d", "label": "Ctrl+D", "keyd": "C-d"},
        {"id": "ctrl-s", "label": "Ctrl+S (save)", "keyd": "C-s"},
        {"id": "ctrl-x", "label": "Ctrl+X (cut)", "keyd": "C-x"},
        {"id": "ctrl-v", "label": "Ctrl+V (paste)", "keyd": "C-v"},
        {"id": "ctrl-b", "label": "Ctrl+B (tmux)", "keyd": "C-b"},
        {"id": "ctrl-e", "label": "Ctrl+E", "keyd": "C-e"},
    ],
    "macros": [
        {"id": "yes-enter", "label": "y + Enter", "keyd": "macro(y enter)"},
        {"id": "no-enter", "label": "n + Enter", "keyd": "macro(n enter)"},
        {"id": "double-ctrl-c", "label": "Ctrl+C x2", "keyd": "macro(C-c 50ms C-c)"},
        {"id": "slash-commit", "label": "/commit", "keyd": "macro(/ c o m m i t)"},
        {"id": "slash-review", "label": "/review", "keyd": "macro(/ r e v i e w)"},
        {"id": "slash-clear", "label": "/clear", "keyd": "macro(/ c l e a r)"},
        {"id": "slash-compact", "label": "/compact", "keyd": "macro(/ c o m p a c t)"},
        {"id": "slash-help", "label": "/help", "keyd": "macro(/ h e l p)"},
        {"id": "slash-begin", "label": "/begin", "keyd": "macro(/ b e g i n)"},
        {"id": "slash-elegance", "label": "/elegance", "keyd": "macro(/ e l e g a n c e)"},
        {"id": "slash-hitit", "label": "/hitit", "keyd": "macro(/ h i t i t)"},
        {"id": "slash-quicksave", "label": "/quicksave", "keyd": "macro(/ q u i c k s a v e)"},
        {"id": "slash-pushit", "label": "/pushit", "keyd": "macro(/ p u s h i t)"},
        {"id": "slash-wrap", "label": "/wrap", "keyd": "macro(/ w r a p)"},
        {"id": "slash-doublecheck", "label": "/doublecheck", "keyd": "macro(/ d o u b l e c h e c k)"},
        {"id": "slash-doubt", "label": "/doubt", "keyd": "macro(/ d o u b t)"},
        {"id": "slash-consensus", "label": "/consensus", "keyd": "macro(/ c o n s e n s u s)"},
        {"id": "slash-thinkagain", "label": "/thinkagain", "keyd": "macro(/ t h i n k a g a i n)"},
        {"id": "slash-ultraplan", "label": "/ultraplan", "keyd": "macro(/ u l t r a p l a n)"},
        {"id": "slash-enhance", "label": "/enhance", "keyd": "macro(/ e n h a n c e)"},
        {"id": "slash-harvest", "label": "/harvest", "keyd": "macro(/ h a r v e s t)"},
        {"id": "slash-janitor", "label": "/janitor", "keyd": "macro(/ j a n i t o r)"},
        {"id": "slash-shipit", "label": "/shipit", "keyd": "macro(/ s h i p i t)"},
        {"id": "slash-plan", "label": "/plan", "keyd": "macro(/ p l a n)"},
    ],
}


def parse_keyd_conf(text: str) -> dict:
    """Parse the [main] section of a keyd .conf file into {raw_key: keyd_action}."""
    mappings = {}
    section = None
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            continue
        if section != "main":
            continue
        m = re.match(r"^(\S+)\s*=\s*(.+)$", line)
        if m:
            mappings[m.group(1)] = m.group(2).strip()
    return mappings


def generate_keyd_conf(mappings: dict, profile_name: str = "custom") -> str:
    """Generate a keyd .conf file from a {raw_key: keyd_action} dict."""
    lines = [
        f"# Keydial Mini config — profile: {profile_name}",
        "# Generated by keydial-config",
        "",
        "[ids]",
        DEVICE_ID,
        "",
        "[main]",
        "",
    ]
    for raw_key, action in mappings.items():
        lines.append(f"{raw_key} = {action}")
    lines.append("")
    return "\n".join(lines)


def action_keyd_to_id(keyd_str: str) -> dict:
    """Convert a keyd action string to a UI-friendly {id, type} dict."""
    # Handle timeout(tap_action, ms, hold_action) dual-action
    tm = re.match(r"^timeout\((.+),\s*(\d+),\s*(.+)\)$", keyd_str)
    if tm:
        tap = action_keyd_to_id(tm.group(1).strip())
        hold = action_keyd_to_id(tm.group(3).strip())
        return {
            "id": "timeout",
            "type": "timeout",
            "tap": tap,
            "hold": hold,
            "ms": int(tm.group(2)),
            "raw": keyd_str,
        }
    for category in ("keys", "combos", "macros"):
        for action in ACTIONS[category]:
            if action["keyd"] == keyd_str:
                return {"id": action["id"], "type": category.rstrip("s")}
    # Custom macro or unknown — return as custom
    return {"id": "custom", "type": "custom", "raw": keyd_str}


def action_id_to_keyd(action_id: str, custom_raw: str = "") -> str:
    """Convert a UI action ID back to keyd syntax."""
    if action_id == "custom":
        return custom_raw
    if action_id == "passthrough":
        return ""
    for category in ("keys", "combos", "macros"):
        for action in ACTIONS[category]:
            if action["id"] == action_id:
                return action["keyd"]
    return custom_raw or ""


# Characters that keyd would read as syntax are typed by key name instead.
TEXT_KEYS = {" ": "space", "\\": "backslash", "(": "S-9", ")": "S-0"}
MAX_TEXT_CHARS = 200


def text_to_macro(text: str, enter: bool = False) -> str:
    """Turn typed text into a keyd macro of one key press per character."""
    if not isinstance(text, str) or not 0 < len(text) <= MAX_TEXT_CHARS:
        raise ConfigError(f"typed text must be 1-{MAX_TEXT_CHARS} characters")
    tokens = [TEXT_KEYS.get(ch, ch) for ch in text]
    if enter:
        tokens.append("enter")
    return f"macro({' '.join(tokens)})"


def resolve_action(action_data) -> str:
    """Turn one posted mapping value into a keyd action string.

    The editor posts typed text as {"id": "text", "text": ..., "enter": bool},
    which the server turns into key presses, and everything else as keyd
    strings ("C-c", "macro(/ w r a p)"). Catalog IDs ("ctrl-c") and
    {"id": ..., "raw": ...} objects are accepted too. The result is always
    checked with validate_action() by the caller.
    """
    if isinstance(action_data, str):
        if action_data.strip() in ("", "passthrough"):
            return ""
        return action_id_to_keyd(action_data) or action_data.strip()
    if isinstance(action_data, dict):
        action_id = action_data.get("id", "")
        if action_id == "text":
            return text_to_macro(action_data.get("text"), action_data.get("enter") is True)
        raw = action_data.get("raw", "")
        if isinstance(action_id, str) and isinstance(raw, str):
            return action_id_to_keyd(action_id, raw).strip()
    raise ConfigError("mapping must be a string or an {id, raw} object")


def is_loopback_host(host: str) -> bool:
    """True for localhost, 127.0.0.0/8 and ::1, with or without a port."""
    try:
        return ipaddress.ip_address(host).is_loopback   # bare address, e.g. "::1"
    except ValueError:
        pass
    try:
        hostname = urlsplit("//" + host).hostname
    except ValueError:
        return False
    if not hostname:
        return False
    if hostname == "localhost":
        return True
    try:
        return ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        return False


def run_helper(conf_text: str):
    """Pipe a validated config to the root helper. Returns (applied, message)."""
    if not Path(HELPER).exists():
        return False, f"{HELPER} is not installed. Run ./setup.sh."
    try:
        proc = subprocess.run(
            ["sudo", "-n", HELPER],
            input=conf_text,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except FileNotFoundError:
        return False, "sudo is not available"
    except subprocess.TimeoutExpired:
        return False, "keyd-apply timed out"
    if proc.returncode != 0:
        message = (proc.stderr or proc.stdout).strip() or f"keyd-apply exited with {proc.returncode}"
        if "config-file" in message:
            message += " (the installed helper is out of date; re-run ./setup.sh)"
        return False, message
    return True, proc.stdout.strip()


@app.before_request
def only_local_same_origin():
    """Block DNS rebinding and cross-site requests.

    The server only answers to loopback Host names, and state-changing
    requests must be same-origin JSON (a cross-site page cannot send
    application/json without a CORS preflight, which this app never grants).
    """
    if not is_loopback_host(request.host):
        return jsonify({"error": "Host not allowed"}), 403
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return None
    origin = request.headers.get("Origin")
    if origin is not None and origin != f"{request.scheme}://{request.host}":
        return jsonify({"error": "Cross-origin request refused"}), 403
    if request.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
        return jsonify({"error": "Cross-site request refused"}), 403
    if not request.is_json:
        return jsonify({"error": "Send JSON (Content-Type: application/json)"}), 415
    return None


# --- Routes ---


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/layout")
def layout_view():
    return render_template("layout.html")


@app.route("/api/layout")
def get_layout():
    """Return the physical key layout and available actions."""
    return jsonify({"layout": LAYOUT, "actions": ACTIONS})


@app.route("/api/config")
def get_config():
    """Return the current active config as structured data."""
    if ACTIVE_CONF.exists():
        text = ACTIVE_CONF.read_text()
    elif SYSTEM_CONF.exists():
        text = SYSTEM_CONF.read_text()
    else:
        return jsonify({"mappings": {}, "profile": "none"})

    raw_mappings = parse_keyd_conf(text)
    mappings = {}
    for raw_key, keyd_action in raw_mappings.items():
        mappings[raw_key] = action_keyd_to_id(keyd_action)
    return jsonify({"mappings": mappings, "raw": raw_mappings})


@app.route("/api/config", methods=["POST"])
def save_config():
    """Validate and save a new config, and optionally apply it."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("mappings", {}), dict):
        return jsonify({"saved": False, "error": "Expected {\"mappings\": {...}}"}), 400

    mappings = {}
    errors = []
    for raw_key, action_data in data.get("mappings", {}).items():
        if raw_key not in ALLOWED_KEYS:
            errors.append(f"{raw_key[:20]!r} is not a Keydial button")
            continue
        try:
            keyd_str = resolve_action(action_data)
            if keyd_str:
                validate_action(keyd_str)
                mappings[raw_key] = keyd_str
        except ConfigError as e:
            errors.append(f"{raw_key}: {e}")
    if errors:
        return jsonify({"saved": False, "error": "; ".join(errors)}), 400

    profile = data.get("profile", "custom")
    if not isinstance(profile, str) or not PROFILE_NAME.fullmatch(profile):
        profile = "custom"
    conf_text = generate_keyd_conf(mappings, profile)
    try:
        validate_config(conf_text)
    except ConfigError as e:
        return jsonify({"saved": False, "error": str(e)}), 400
    ACTIVE_CONF.write_text(conf_text)

    result = {"saved": True, "file": str(ACTIVE_CONF)}
    if data.get("apply", False):
        result["applied"], message = run_helper(conf_text)
        if not result["applied"]:
            result["error"] = message
    return jsonify(result)


@app.route("/api/apply", methods=["POST"])
def apply_config():
    """Apply the current active.conf to keyd."""
    if not ACTIVE_CONF.exists():
        return jsonify({"error": "No active config. Save first."}), 400
    conf_text = ACTIVE_CONF.read_text()
    try:
        validate_config(conf_text)
    except ConfigError as e:
        return jsonify({"applied": False, "error": f"active.conf refused: {e}"}), 400
    applied, message = run_helper(conf_text)
    if not applied:
        return jsonify({"applied": False, "error": message}), 500
    return jsonify({"applied": True})


@app.route("/api/profiles")
def list_profiles():
    """List available profiles."""
    profiles = []
    for f in sorted(PROFILES_DIR.glob("*.conf")):
        profiles.append({"name": f.stem, "file": f.name})
    return jsonify({"profiles": profiles})


@app.route("/api/profiles/<name>")
def get_profile(name):
    """Load a specific profile."""
    if not PROFILE_NAME.fullmatch(name):
        return jsonify({"error": "Profile not found"}), 404
    conf_file = PROFILES_DIR / f"{name}.conf"
    if not conf_file.is_file():
        return jsonify({"error": "Profile not found"}), 404
    text = conf_file.read_text()
    raw_mappings = parse_keyd_conf(text)
    mappings = {}
    for raw_key, keyd_action in raw_mappings.items():
        mappings[raw_key] = action_keyd_to_id(keyd_action)
    return jsonify({"mappings": mappings, "raw": raw_mappings, "profile": name})


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Keydial Config GUI")
    parser.add_argument("--port", type=int, default=8484)
    parser.add_argument("--host", default="127.0.0.1",
                        help="loopback address to bind (default 127.0.0.1)")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    if not is_loopback_host(args.host):
        parser.error("--host must be a loopback address (127.0.0.1, ::1 or localhost); "
                     "this server can change keyd's config and has no login")
    app.run(host=args.host, port=args.port, debug=args.debug)


if __name__ == "__main__":
    main()
