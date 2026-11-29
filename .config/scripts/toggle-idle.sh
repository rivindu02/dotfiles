#!/bin/bash
# ~/.config/scripts/toggle-idle.sh
# stay-awake-guard.sh runs inside the inhibitor and ends it when the battery
# discharges below 30 %.
PIDFILE="${XDG_RUNTIME_DIR:-/tmp}/stay-awake.pid"
if [ -f "$PIDFILE" ]; then
    pid="$(cat "$PIDFILE")"
    pkill -P "$pid" 2>/dev/null   # the guard, so it does not outlive the inhibitor
    kill "$pid" 2>/dev/null
    rm -f "$PIDFILE"
else
    systemd-inhibit --what=idle:sleep:handle-lid-switch --who="stay-awake-toggle" --why="manual toggle" \
        "$HOME/.config/scripts/stay-awake-guard.sh" &
    echo $! > "$PIDFILE"
fi
pkill -RTMIN+8 waybar
