#!/bin/bash
# Helper script for applying keyd configs without running Flask as root.
# Install: sudo cp keyd-apply.sh /usr/local/bin/keyd-apply && sudo chmod +x /usr/local/bin/keyd-apply
# Sudoers: echo "coolhand ALL=(ALL) NOPASSWD: /usr/local/bin/keyd-apply" | sudo tee /etc/sudoers.d/keyd-apply
set -euo pipefail

CONF_SRC="${1:?Usage: keyd-apply <config-file>}"
CONF_DST="/etc/keyd/default.conf"

[[ -f "$CONF_SRC" ]] || { echo "File not found: $CONF_SRC" >&2; exit 1; }
[[ "$CONF_SRC" == *.conf ]] || { echo "Must be a .conf file" >&2; exit 1; }

cp "$CONF_SRC" "$CONF_DST"
keyd reload
echo "Applied $(basename "$CONF_SRC") and reloaded keyd"
