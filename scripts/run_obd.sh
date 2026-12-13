#!/usr/bin/env bash
# Start the OBD GUI in the nix shell. Extra args are passed through, e.g. --demo
set -euo pipefail

cd "$(dirname "$0")/.."

if [[ " $* " != *" --demo "* ]] && ! ls /dev/ttyUSB* >/dev/null 2>&1; then
  echo "warning: no /dev/ttyUSB* found; is the OBDLink EX plugged in?" >&2
fi

exec nix-shell --run "python obd_gui.py $*"
