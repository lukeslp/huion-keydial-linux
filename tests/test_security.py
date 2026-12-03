"""Tests for the web API guards, config validation and the root helper.

Run with:  python -m pytest tests
Set KEYD_CHECK=/path/to/keyd to also run keyd's own parser (`keyd check`)
over the shipped profiles and generated configs.
"""

import io
import json
import os
import subprocess
from pathlib import Path

import pytest

import app as appmod
import keyd_apply
from keyd_apply import ConfigError, validate_action, validate_config

REPO = Path(__file__).resolve().parent.parent
PROFILES = sorted((REPO / "profiles").glob("*.conf"))
ORIGIN = "http://127.0.0.1:8484"


def type_text(text, enter=False):
    """The server's typed-text conversion (the editor's textToMacro() uses the same table)."""
    return appmod.text_to_macro(text, enter)


@pytest.fixture
def client(tmp_path, monkeypatch):
    calls = []

    def fake_run(cmd, **kw):
        calls.append((cmd, kw))
        return subprocess.CompletedProcess(cmd, 0, stdout="Applied (test)\n", stderr="")

    helper = tmp_path / "keyd-apply"
    helper.write_text("#!/bin/sh\n")
    monkeypatch.setattr(appmod, "ACTIVE_CONF", tmp_path / "active.conf")
    monkeypatch.setattr(appmod, "SYSTEM_CONF", tmp_path / "missing.conf")
    monkeypatch.setattr(appmod, "HELPER", str(helper))
    monkeypatch.setattr(appmod.subprocess, "run", fake_run)
    c = appmod.app.test_client()
    c.calls = calls
    c.active = tmp_path / "active.conf"
    return c


def post(c, url, payload, **headers):
    headers.setdefault("Host", "127.0.0.1:8484")
    headers.setdefault("Origin", ORIGIN)
    return c.post(url, json=payload, headers=headers)


# --- The editor's save path ---------------------------------------------------

@pytest.mark.parametrize("profile", [p.stem for p in PROFILES])
def test_save_keeps_every_binding_of_each_profile(client, profile):
    """Loading a profile and pressing Save & Apply must not drop bindings."""
    loaded = client.get(f"/api/profiles/{profile}", headers={"Host": "127.0.0.1:8484"}).get_json()
    r = post(client, "/api/config", {"mappings": loaded["raw"], "apply": True, "profile": profile})
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["applied"] is True
    written = appmod.parse_keyd_conf(client.active.read_text())
    assert written == loaded["raw"]
    validate_config(client.active.read_text())
    (cmd, kw), = client.calls
    assert cmd == ["sudo", "-n", appmod.HELPER]          # no path argument
    assert kw["input"] == client.active.read_text()       # config goes over stdin


def test_catalog_ids_and_objects_still_accepted(client):
    r = post(client, "/api/config", {"mappings": {
        "k": "ctrl-c", "g": {"id": "slash-wrap"}, "l": {"id": "custom", "raw": type_text("hi")},
        "delete": "passthrough"}})
    assert r.status_code == 200, r.get_json()
    assert appmod.parse_keyd_conf(client.active.read_text()) == {
        "k": "C-c", "g": "macro(/ w r a p)", "l": "macro(h i)"}


def test_claude_code_profile_navigation(client):
    response = client.get("/api/profiles/claude-code", headers={"Host": "127.0.0.1:8484"})
    assert response.status_code == 200
    assert response.get_json()["raw"] == {
        "k": "escape", "g": "C-c", "d": "up", "s": "left", "c": "right", "v": "tab",
        "leftcontrol": "C-b", "leftalt": "down", "space": "A-grave",
        "playpause": "macro(C-c 50ms C-c)",
    }


def test_typed_text_with_every_printable_ascii_character_is_valid():
    text = "".join(chr(c) for c in range(0x20, 0x7f))
    macro = type_text(text, enter=True)
    validate_action(macro)
    assert "S-9" in macro and "S-0" in macro and "backslash" in macro
    validate_action(type_text("héllo wörld — ¿qué?"))


def test_editor_text_table_matches_server():
    html = (REPO / "templates" / "index.html").read_text()
    assert "const TEXT_KEYS = {' ': 'space', '\\\\': 'backslash', '(': 'S-9', ')': 'S-0'};" in html
    assert appmod.TEXT_KEYS == {" ": "space", "\\": "backslash", "(": "S-9", ")": "S-0"}


def test_typed_text_object_is_turned_into_key_presses(client):
    r = post(client, "/api/config", {"mappings": {
        "k": {"id": "text", "text": "command(id)", "enter": True}}})
    assert r.status_code == 200, r.get_json()
    line = appmod.parse_keyd_conf(client.active.read_text())["k"]
    assert line == "macro(c o m m a n d S-9 i d S-0 enter)"
    assert "command(" not in client.active.read_text()


@pytest.mark.parametrize("value", [
    {"id": "text", "text": ""},
    {"id": "text", "text": None},
    {"id": "text", "text": "x" * 201},
    {"id": "text", "text": "a\nb"},
    {"id": "text", "text": "（"},
])
def test_bad_typed_text_refused(client, value):
    r = post(client, "/api/config", {"mappings": {"k": value}})
    assert r.status_code == 400
    assert not client.active.exists()


# --- Hostile requests -----------------------------------------------------------

HOSTILE_ACTIONS = [
    "command(touch /tmp/pwned)",
    "command(id)",
    "Command(id)",
    "cOmMaNd(id)",
    "COMMAND(id)",
    "macro(command(id))",
    "macro(a command(id))",
    "macro(a Command(id))",
    "macro(c o m m a n d ( i d ))",       # parens must be typed as S-9 / S-0
    "macro(a ( b)",
    "macro(a ) b)",
    "command\uff08id\uff09",              # fullwidth parentheses
    "macro(a \uff08 b)",
    "\uff43\uff4f\uff4d\uff4d\uff41\uff4e\uff44(id)",   # fullwidth letters
    "macro(macro(a))",
    "macro(layer(meta))",
    "macro(timeout(a, 1, b))",
    "macro(noop)",
    "macro(Hello)",                       # multi-character text is not a key name
    "macro(" + "x" * 40 + ")",            # overlong token
    "C-commandx",
    "escape = command(id)",
    "macro(a) = command(id)",
    "macro(a = command(id))",
    "include common",
    "[ids]",
    "timeout(command(id), 200, a)",
    "timeout(a, 200, command(id))",
    "macro2(10, 10, command(id))",
    "overload(meta, command(id))",
    "layer(nav)",
    "setlayout(main)",
    "escape\n[ids]\n*\n[main]\na = command(id)",
    "escape\r\ninclude common",
    "macro(a\\nb)",
    "macro(a \\)",
    "macro()",
    "macro(a  b)",
    "timeout(macro(a,b), 200, c)",
    "timeout(macro(a), 0, c)",
    "timeout(a, 200)",
    "esc\x00",
    "a\tb",
    "macro(" + "a " * 300 + "a)",
]


@pytest.mark.parametrize("action", HOSTILE_ACTIONS)
def test_hostile_actions_refused(client, action):
    for value in (action, {"id": "custom", "raw": action}):
        r = post(client, "/api/config", {"mappings": {"k": value}, "apply": True})
        assert r.status_code == 400, (action, r.get_json())
    assert not client.active.exists()
    assert client.calls == []


@pytest.mark.parametrize("key", [
    "a", "capslock", "k\n[ids]\n*\n[main]\na", "include common", "[global]", "k ", "",
    "k = command(id) #", "=", "k=", "[main]", "k\r", "ｋ",
])
def test_unknown_or_injected_keys_refused(client, key):
    r = post(client, "/api/config", {"mappings": {key: "escape"}, "apply": True})
    assert r.status_code == 400
    assert not client.active.exists()
    assert client.calls == []


def test_profile_name_cannot_inject_lines(client):
    r = post(client, "/api/config", {"mappings": {"k": "escape"},
                                     "profile": "x\n[ids]\n*\n[main]\na = command(id)"})
    assert r.status_code == 200
    text = client.active.read_text()
    assert "command" not in text and "*" not in text
    assert "profile: custom" in text


@pytest.mark.parametrize("payload", [None, [], {"mappings": []}, {"mappings": "k=esc"}])
def test_malformed_body_refused(client, payload):
    r = client.post("/api/config", data=json.dumps(payload),
                    content_type="application/json",
                    headers={"Host": "127.0.0.1:8484", "Origin": ORIGIN})
    assert r.status_code == 400


@pytest.mark.parametrize("host", ["evil.example:8484", "evil.example", "localhost.evil.example",
                                  "127.0.0.1.nip.io:8484", "192.168.1.5:8484", "0.0.0.0:8484",
                                  "localhost:8484@evil.example"])
def test_foreign_host_refused(client, host):
    """DNS rebinding: a page on evil.example resolving to 127.0.0.1 sends its own Host."""
    assert client.get("/api/config", headers={"Host": host}).status_code == 403
    r = post(client, "/api/config", {"mappings": {"k": "escape"}, "apply": True},
             Host=host, Origin=f"http://{host}")
    assert r.status_code == 403
    assert client.calls == [] and not client.active.exists()


@pytest.mark.parametrize("host", ["127.0.0.1:8484", "localhost:8484", "[::1]:8484", "127.0.0.2:9000"])
def test_loopback_hosts_allowed(client, host):
    assert client.get("/api/layout", headers={"Host": host}).status_code == 200


@pytest.mark.parametrize("headers", [
    {"Origin": "https://evil.example"},
    {"Origin": "null"},
    {"Origin": "http://localhost:8484"},          # different origin than the Host
    {"Origin": ORIGIN, "Sec-Fetch-Site": "cross-site"},
    {"Origin": ORIGIN, "Sec-Fetch-Site": "same-site"},
])
def test_cross_origin_posts_refused(client, headers):
    r = post(client, "/api/config", {"mappings": {"k": "escape"}, "apply": True}, **headers)
    assert r.status_code == 403
    r = post(client, "/api/apply", {}, **headers)
    assert r.status_code == 403
    assert client.calls == []


def test_simple_form_posts_refused(client):
    """A cross-site <form> or no-cors fetch can only send simple content types."""
    for ctype in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data"):
        for url in ("/api/config", "/api/apply"):
            r = client.post(url, data='{"mappings": {}, "apply": true}', content_type=ctype,
                            headers={"Host": "127.0.0.1:8484"})
            assert r.status_code == 415, (url, ctype)
    assert client.calls == []


def test_apply_refuses_tampered_active_conf(client):
    client.active.write_text("[ids]\n*\n\n[main]\na = command(id)\n")
    r = post(client, "/api/apply", {})
    assert r.status_code == 400
    assert client.calls == []


def test_apply_pipes_valid_active_conf(client):
    post(client, "/api/config", {"mappings": {"k": "escape"}})
    r = post(client, "/api/apply", {})
    assert r.status_code == 200 and r.get_json()["applied"] is True
    (cmd, kw), = client.calls
    assert cmd == ["sudo", "-n", appmod.HELPER] and kw["input"] == client.active.read_text()


@pytest.mark.parametrize("name", ["..", "...", "a.b", "general.conf", "x y", "%2e%2e"])
def test_profile_route_rejects_odd_names(client, name):
    r = client.get(f"/api/profiles/{name}", headers={"Host": "127.0.0.1:8484"})
    assert r.status_code == 404


def test_system_conf_reads_main_section_only(client, tmp_path, monkeypatch):
    conf = tmp_path / "keydial.conf"
    conf.write_text("[ids]\n256c:8251\n\n[main]\nk = escape\n\n[nav]\ng = left\n")
    monkeypatch.setattr(appmod, "SYSTEM_CONF", conf)
    raw = client.get("/api/config", headers={"Host": "127.0.0.1:8484"}).get_json()["raw"]
    assert raw == {"k": "escape"}


@pytest.mark.parametrize("host,ok", [
    ("127.0.0.1", True), ("::1", True), ("localhost", True), ("127.1.2.3", True),
    ("0.0.0.0", False), ("::", False), ("192.168.1.10", False), ("example.com", False), ("", False),
])
def test_is_loopback_host(host, ok):
    assert appmod.is_loopback_host(host) is ok


def test_server_refuses_non_loopback_bind(monkeypatch):
    monkeypatch.setattr("sys.argv", ["app.py", "--host", "0.0.0.0"])
    monkeypatch.setattr(appmod.app, "run", lambda **kw: pytest.fail("server started"))
    with pytest.raises(SystemExit):
        appmod.main()


# --- Whole-config validation (shared by app and helper) -----------------------

GOOD = "# Generated by keydial-config\n\n[ids]\n256c:8251\n\n[main]\n\nk = escape\n"


@pytest.mark.parametrize("path", PROFILES, ids=lambda p: p.name)
def test_shipped_profiles_validate(path):
    validate_config(path.read_text())


@pytest.mark.parametrize("text", [
    "",
    "[main]\nk = escape\n",
    "[ids]\n*\n\n[main]\nk = escape\n",
    "[ids]\n256c:8251\n*\n\n[main]\nk = escape\n",
    "[ids]\nk:256c:8251\n\n[main]\nk = escape\n",
    "[ids]\n256c:8251\n0001:0001\n\n[main]\nk = escape\n",
    "[ids]\n256c:8251\n",
    GOOD + "[ids]\n*\n",
    GOOD + "[main]\ng = up\n",
    GOOD + "[global]\nmacro_timeout = 1\n",
    GOOD + "[aliases]\nk = esc\n",
    GOOD + "[nav]\nh = left\n",
    GOOD + "include common\n",
    GOOD + "k = up\n",
    GOOD + "a = command(id)\n",
    GOOD + "g = command(id)\n",
    GOOD + "g=up\n",
    GOOD + "g = up\r\n",
    GOOD + "g = up\tdown\n",
    GOOD + "\x00",
    GOOD + "# " + "x" * (70 * 1024) + "\n",
    GOOD + "# command(id) in a comment\n",
    GOOD + "# Command(id)\n",
    GOOD + "g = macro(command(id))\n",
    GOOD + "g = macro(a ( b)\n",
    GOOD + "g = Hello\n",
    GOOD + "g = macro(\uff08)\n",
    "# \uff43\uff4f\uff4d\uff4d\uff41\uff4e\uff44\uff08\n" + GOOD,
])
def test_bad_configs_refused(text):
    with pytest.raises(ConfigError):
        validate_config(text)


def test_good_config_and_comments_accepted():
    validate_config("  # leading comment ┌──┐\n" + GOOD + "# trailing\ng = macro(C-c 50ms C-c)\n")


# --- Root helper ------------------------------------------------------------------

def run_helper(tmp_path, text, args=(), reload_calls=None):
    keyd_dir = tmp_path / "etc-keyd"
    data = text.encode("utf-8") if isinstance(text, str) else text
    calls = reload_calls if reload_calls is not None else []
    rc = keyd_apply.main(list(args), io.BytesIO(data), keyd_dir=str(keyd_dir),
                         require_root=False, reload=lambda: calls.append(1))
    return rc, keyd_dir, calls


def test_helper_installs_valid_config(tmp_path):
    rc, keyd_dir, calls = run_helper(tmp_path, GOOD)
    target = keyd_dir / "keydial.conf"
    assert rc == 0 and calls == [1]
    assert target.read_text() == GOOD
    assert (target.stat().st_mode & 0o777) == 0o644
    assert [p.name for p in keyd_dir.iterdir()] == ["keydial.conf"]   # no temp files left


def test_helper_refuses_arguments(tmp_path, capsys):
    """The old helper took a path, which let a symlink copy e.g. /etc/shadow into /etc/keyd."""
    rc, keyd_dir, calls = run_helper(tmp_path, GOOD, args=["/etc/shadow"])
    assert rc == 2 and calls == [] and not keyd_dir.exists()


def test_helper_requires_root():
    if os.geteuid() == 0:
        pytest.skip("running as root")
    assert keyd_apply.main([], io.BytesIO(GOOD.encode())) == 2


@pytest.mark.parametrize("data", [
    b"\xff\xfe" + GOOD.encode(),
    ("[ids]\n*\n\n[main]\na = command(id)\n").encode(),
    (GOOD + "g = command(curl x | sh)\n").encode(),
    (GOOD + "g = macro(command(id))\n").encode(),
    (GOOD + "g = macro(a cOmMaNd(id))\n").encode(),
    (GOOD + "# command(id)\n").encode(),
    (GOOD + "g = macro(\uff08)\n").encode(),
    (GOOD + "g\n[ids]\n*\n[main]\na = up\n").encode(),
    b"x" * (keyd_apply.MAX_CONFIG_BYTES + 1),
])
def test_helper_refuses_hostile_input(tmp_path, data):
    rc, keyd_dir, calls = run_helper(tmp_path, data)
    assert rc == 1 and calls == []
    assert not (keyd_dir / "keydial.conf").exists()


def test_helper_replaces_symlinked_target_without_following_it(tmp_path):
    keyd_dir = tmp_path / "etc-keyd"
    keyd_dir.mkdir()
    victim = tmp_path / "victim"
    victim.write_text("do not touch\n")
    (keyd_dir / "keydial.conf").symlink_to(victim)
    rc, _, _ = run_helper(tmp_path, GOOD)
    assert rc == 0
    assert victim.read_text() == "do not touch\n"
    assert not (keyd_dir / "keydial.conf").is_symlink()


def test_helper_moves_its_own_legacy_default_conf(tmp_path):
    keyd_dir = tmp_path / "etc-keyd"
    keyd_dir.mkdir()
    legacy = "# Keydial Mini config — profile: custom\n" + GOOD
    (keyd_dir / "default.conf").write_text(legacy)
    rc, _, _ = run_helper(tmp_path, GOOD)
    assert rc == 0
    assert not (keyd_dir / "default.conf").exists()
    assert (keyd_dir / "default.conf.keydial-old").read_text() == legacy


@pytest.mark.parametrize("other", [
    "[ids]\n256c:8251\n\n[main]\nk = esc\n",                 # hand-written, not ours
    "[ids]\n*\n256c:8251\n\n[main]\ncapslock = esc\n",
    "[ids]\nk:256c:8251:1a2b3c4d\n\n[main]\nk = esc\n",
    "[ids]\n256c\n\n[main]\nk = esc\n",                      # keyd matches id prefixes
])
def test_helper_refuses_when_another_config_claims_the_device(tmp_path, other):
    keyd_dir = tmp_path / "etc-keyd"
    keyd_dir.mkdir()
    (keyd_dir / "laptop.conf").write_text(other)
    rc, _, calls = run_helper(tmp_path, GOOD)
    assert rc == 1 and calls == []
    assert not (keyd_dir / "keydial.conf").exists()
    assert (keyd_dir / "laptop.conf").read_text() == other


def test_helper_leaves_unrelated_configs_alone(tmp_path):
    keyd_dir = tmp_path / "etc-keyd"
    keyd_dir.mkdir()
    default = "[ids]\n*\n-256c:8251\n\n[main]\ncapslock = overload(control, esc)\n"
    (keyd_dir / "default.conf").write_text(default)
    rc, _, _ = run_helper(tmp_path, GOOD)
    assert rc == 0
    assert (keyd_dir / "default.conf").read_text() == default


# --- Optional: keyd's own parser ----------------------------------------------

KEYD = os.environ.get("KEYD_CHECK")


@pytest.mark.skipif(not KEYD, reason="set KEYD_CHECK to a keyd binary to run `keyd check`")
def test_keyd_check_accepts_profiles_and_generated_configs(tmp_path):
    every = {}
    keys = sorted(keyd_apply.ALLOWED_KEYS)
    catalog = [a["keyd"] for cat in appmod.ACTIONS.values() for a in cat]
    typed = type_text("".join(chr(c) for c in range(0x21, 0x7f)) + " x", enter=True)
    for i, action in enumerate(catalog + [typed, "layer(meta)",
                                          "timeout(macro(/ a), 200, C-c)"]):
        every.setdefault(i // len(keys), {})[keys[i % len(keys)]] = action
    files = list(PROFILES)
    for n, mapping in every.items():
        text = appmod.generate_keyd_conf(mapping, f"t{n}")
        validate_config(text)
        f = tmp_path / f"gen{n}.conf"
        f.write_text(text)
        files.append(f)
    for f in files:
        proc = subprocess.run([KEYD, "check", str(f)], capture_output=True, text=True)
        assert proc.returncode == 0, (f.name, proc.stdout, proc.stderr)
