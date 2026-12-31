#!/usr/bin/env bash
# Build (and with --install, install) the edition of QDVC Meetings for this
# computer: the SwiftUI app on macOS (macos/), the GTK 4 app elsewhere
# (gnome/). Every option is passed on; see each edition's --help.
#
#   scripts/build-app.sh --install          # this platform's edition
#   scripts/build-app.sh --edition gnome …  # choose one explicitly (macos or gnome)
set -euo pipefail

cd "$(dirname "$0")/.."
edition=""
args=()
while [[ $# -gt 0 ]]; do
    case "$1" in
        --edition) edition="${2:-}"; shift 2 ;;
        --edition=*) edition="${1#*=}"; shift ;;
        -h|--help) sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) args+=("$1"); shift ;;
    esac
done
if [[ -z "$edition" ]]; then
    if [[ "$(uname -s)" == "Darwin" ]]; then edition=macos; else edition=gnome; fi
fi
case "$edition" in
    macos|gnome) ;;
    *) echo "Unknown edition: $edition (macos or gnome)" >&2; exit 2 ;;
esac
exec "$edition/scripts/build-app.sh" "${args[@]+"${args[@]}"}"
