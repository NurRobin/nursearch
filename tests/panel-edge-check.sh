#!/bin/bash
# Checks that nothing but the rounded panel and a soft shadow is visible: a
# shadow cut off at the window edge, or a blur region larger than the panel,
# shows up as a box behind the rounded corners.
#
#   tests/panel-edge-check.sh [path/to/nursearch] [output-dir]
#
# Runs every case in its own invisible KWin session with its own D-Bus and
# config, so the desktop is not touched. Uses the KWin effects configured in
# ~/.config/kwinrc. Needs kwin, spectacle, kscreen, python-gobject,
# python-pillow and python-numpy. Not part of CI, which has no KWin.
set -u
here=$(cd "$(dirname "$0")" && pwd)
bin=$(realpath "${1:-$here/../target/release/nursearch}")
out=$(realpath -m "${2:-$(mktemp -d /tmp/nursearch-edge.XXXXXX)}")
mkdir -p "$out"

# name | background | scale | query | config (ok, broken, top)
cases=(
  "white|#ffffff|1|fire|ok"
  "dark|#303848|1|fire|ok"
  "stripes|stripes|1|fire|ok"
  "scale15|#ffffff|1.5|fire|ok"
  "scale2|#ffffff|2|fire|ok"
  "many|#ffffff|1|e|ok"
  "none|#ffffff|1|zzqqxx|ok"
  "error-row|#ffffff|1||broken"
  "top|#ffffff|1|fire|top"
)

run_case() {
  IFS='|' read -r name background scale query config <<<"$1"
  local dir="$out/$name"
  mkdir -p "$dir"/{config/nursearch,data,cache,state,run}
  chmod 700 "$dir/run"
  cp ~/.config/kwinrc "$dir/config/" 2>/dev/null
  case $config in
    broken) echo 'nonsense =' >"$dir/config/nursearch/config.toml" ;;
    top) printf '[window]\nposition = "top"\n' >"$dir/config/nursearch/config.toml" ;;
  esac
  env -u WAYLAND_DISPLAY -u DISPLAY \
    XDG_CONFIG_HOME="$dir/config" XDG_DATA_HOME="$dir/data" \
    XDG_CACHE_HOME="$dir/cache" XDG_STATE_HOME="$dir/state" \
    XDG_RUNTIME_DIR="$dir/run" XDG_CURRENT_DESKTOP=KDE \
    KWIN_SCREENSHOT_NO_PERMISSION_CHECKS=1 GTK_A11Y=none GDK_DEBUG=no-portals \
    timeout -k 3 50 dbus-run-session -- \
    python3 "$here/panel-edge-check.py" "$bin" "$dir" "$background" "$scale" "$query" \
    >"$dir/result.txt" 2>"$dir/stderr.txt" </dev/null
  local rc=$?
  printf '%-10s %s\n' "$name" "$(tail -n 1 "$dir/result.txt" | grep . || echo "FAIL no result (exit $rc), see $dir")"
  return $rc
}

failed=0
pids=()
for case in "${cases[@]}"; do
  # Three sessions at a time keep the machine responsive.
  while (($(jobs -rp | wc -l) >= 3)); do sleep 0.1; done
  run_case "$case" &
  pids+=($!)
done
for pid in "${pids[@]}"; do wait "$pid" || failed=1; done
echo "screenshots: $out"
exit $failed
