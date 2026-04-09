"""Keydial Config — Web GUI for Huion Keydial Mini (K20) key remapping via keyd."""

import json
import os
import re
import subprocess
from pathlib import Path

from flask import Flask, jsonify, render_template, request

app = Flask(__name__)

PROFILES_DIR = Path(__file__).parent / "profiles"
ACTIVE_CONF = Path(__file__).parent / "active.conf"
DEVICE_ID = "256c:8251"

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
    """Parse a keyd .conf file into a {raw_key: keyd_action} dict."""
    mappings = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("["):
            continue
        m = re.match(r"^(\S+)\s*=\s*(.+)$", line)
        if m:
            mappings[m.group(1)] = m.group(2).strip()
    return mappings


def generate_keyd_conf(mappings: dict, profile_name: str = "custom") -> str:
    """Generate a keyd .conf file from a {raw_key: keyd_action} dict."""
    lines = [
        f"# Keydial Mini config — profile: {profile_name}",
        f"# Generated by keydial-config",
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


# --- Routes ---


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/layout")
def get_layout():
    """Return the physical key layout and available actions."""
    return jsonify({"layout": LAYOUT, "actions": ACTIONS})


@app.route("/api/config")
def get_config():
    """Return the current active config as structured data."""
    if ACTIVE_CONF.exists():
        text = ACTIVE_CONF.read_text()
    else:
        # Try to read from keyd directly
        system_conf = Path("/etc/keyd/default.conf")
        if system_conf.exists():
            text = system_conf.read_text()
        else:
            return jsonify({"mappings": {}, "profile": "none"})

    raw_mappings = parse_keyd_conf(text)
    mappings = {}
    for raw_key, keyd_action in raw_mappings.items():
        mappings[raw_key] = action_keyd_to_id(keyd_action)
    return jsonify({"mappings": mappings, "raw": raw_mappings})


@app.route("/api/config", methods=["POST"])
def save_config():
    """Save a new config and optionally apply it."""
    data = request.json
    mappings = {}
    for raw_key, action_data in data.get("mappings", {}).items():
        if isinstance(action_data, str):
            keyd_str = action_id_to_keyd(action_data)
        elif isinstance(action_data, dict):
            keyd_str = action_id_to_keyd(
                action_data.get("id", ""), action_data.get("raw", "")
            )
        else:
            continue
        if keyd_str:
            mappings[raw_key] = keyd_str

    profile = data.get("profile", "custom")
    conf_text = generate_keyd_conf(mappings, profile)
    ACTIVE_CONF.write_text(conf_text)

    result = {"saved": True, "file": str(ACTIVE_CONF)}

    if data.get("apply", False):
        try:
            subprocess.run(
                ["sudo", "/usr/local/bin/keyd-apply", str(ACTIVE_CONF)],
                check=True,
                capture_output=True,
                text=True,
            )
            result["applied"] = True
        except subprocess.CalledProcessError as e:
            result["applied"] = False
            result["error"] = e.stderr
        except FileNotFoundError:
            result["applied"] = False
            result["error"] = "keyd-apply not installed. Run: sudo cp keyd-apply.sh /usr/local/bin/keyd-apply"

    return jsonify(result)


@app.route("/api/apply", methods=["POST"])
def apply_config():
    """Apply the current active.conf to keyd."""
    if not ACTIVE_CONF.exists():
        return jsonify({"error": "No active config. Save first."}), 400
    try:
        subprocess.run(
            ["sudo", "/usr/local/bin/keyd-apply", str(ACTIVE_CONF)],
            check=True,
            capture_output=True,
            text=True,
        )
        return jsonify({"applied": True})
    except subprocess.CalledProcessError as e:
        return jsonify({"applied": False, "error": e.stderr}), 500
    except FileNotFoundError:
        return jsonify({"applied": False, "error": "keyd-apply not installed"}), 500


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
    conf_file = PROFILES_DIR / f"{name}.conf"
    if not conf_file.exists():
        return jsonify({"error": f"Profile '{name}' not found"}), 404
    text = conf_file.read_text()
    raw_mappings = parse_keyd_conf(text)
    mappings = {}
    for raw_key, keyd_action in raw_mappings.items():
        mappings[raw_key] = action_keyd_to_id(keyd_action)
    return jsonify({"mappings": mappings, "raw": raw_mappings, "profile": name})


@app.route("/api/custom-macro", methods=["POST"])
def build_custom_macro():
    """Convert a text string to keyd macro syntax."""
    data = request.json
    text = data.get("text", "")
    press_enter = data.get("enter", False)
    if not text:
        return jsonify({"error": "No text provided"}), 400
    chars = " ".join(c if c != " " else "space" for c in text)
    macro = f"macro({chars}{' enter' if press_enter else ''})"
    return jsonify({"macro": macro})


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Keydial Config GUI")
    parser.add_argument("--port", type=int, default=8484)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    app.run(host=args.host, port=args.port, debug=True)
