#!/bin/bash
# ~/.config/scripts/stay-awake-guard.sh
# Runs inside the stay-awake inhibitor (see toggle-idle.sh). When the battery
# discharges below MIN_BATTERY %, it exits, so the inhibitor is released and
# the laptop sleeps as normal:
#   lid closed → suspend now (logind already ignored the lid event)
#   lid open   → hypridle suspends after its normal idle timeout
PIDFILE="${XDG_RUNTIME_DIR:-/tmp}/stay-awake.pid"
LOG="${XDG_RUNTIME_DIR:-/tmp}/lid.log"
MIN_BATTERY=30
INTERVAL=30
INHIBITOR=$PPID   # systemd-inhibit

battery_low() {
    local bat
    for bat in /sys/class/power_supply/BAT*; do
        [ "$(cat "$bat/status" 2>/dev/null)" = Discharging ] || continue
        [ "$(cat "$bat/capacity" 2>/dev/null)" -lt "$MIN_BATTERY" ] 2>/dev/null && return 0
    done
    return 1
}

while kill -0 "$INHIBITOR" 2>/dev/null; do
    if battery_low; then
        echo "$(date '+%F %T') stay-awake off: battery below ${MIN_BATTERY}%" >> "$LOG"
        rm -f "$PIDFILE"
        pkill -RTMIN+8 waybar
        notify-send -u critical "Stay-awake off" "Battery below ${MIN_BATTERY}%. Normal sleep is back."
        # Suspend from a detached process, after this script exits and the
        # inhibitor is gone. Otherwise the inhibitor blocks the suspend.
        # shellcheck disable=SC2016  # $1 expands in the child shell
        setsid -f bash -c 'sleep 2; grep -q closed /proc/acpi/button/lid/*/state 2>/dev/null &&
            { echo "$(date "+%F %T") lid closed, suspending" >> "$1"; systemctl suspend; }' _ "$LOG"
        exit 0
    fi
    sleep "$INTERVAL"
done
