#!/bin/bash
# ~/.config/scripts/swaync-weather.sh
# Updates the weather label in swaync config and reloads.
# Run once at startup and on a timer (e.g. every 30 min via systemd or cron).
#
# Adds a "label#weather" widget to swaync showing:
#   🌦️  27°C  Colombo  ·  Feels 31°C  💧 78%  💨 12 km/h

export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin:$PATH"
SCRIPT_DIR=$(dirname -- "$(realpath -- "${BASH_SOURCE[0]}")")
SWAYNC_CONFIG="${SWAYNC_CONFIG:-$HOME/.config/swaync/config.json}"

# ── Fetch weather for Home and University ─────────────────────────
WEATHER_HOME_JSON=$(curl -sf --proto '=https' --max-time 8 "https://wttr.in/Veyangoda?format=j1" 2>/dev/null)
WEATHER_UNI_JSON=$(curl -sf --proto '=https' --max-time 8 "https://wttr.in/Katubedda?format=j1" 2>/dev/null)

if [[ -z "$WEATHER_HOME_JSON" ]] && [[ -z "$WEATHER_UNI_JSON" ]]; then
    WEATHER_TEXT="󰖑  Weather unavailable"
else
    # Network data goes in via env vars, never spliced into the Python source
    WEATHER_TEXT=$(WEATHER_HOME_JSON="$WEATHER_HOME_JSON" WEATHER_UNI_JSON="$WEATHER_UNI_JSON" python3 - <<'PYEOF'
import json, os, sys

def parse_weather(json_str, label_name):
    if not json_str.strip():
        return f"󰖑  {label_name} unavailable"
    try:
        data = json.loads(json_str)
        current = data["current_condition"][0]
        
        feels_like = current.get("FeelsLikeC", current["temp_C"])
        desc = current["weatherDesc"][0]["value"]
        
        # Map weather description to emoji
        desc_lower = desc.lower()
        if "thunder" in desc_lower:
            icon = "⛈️"
        elif "snow" in desc_lower or "blizzard" in desc_lower:
            icon = "❄️"
        elif "heavy rain" in desc_lower or "torrential" in desc_lower:
            icon = "🌧️"
        elif "rain" in desc_lower or "drizzle" in desc_lower or "shower" in desc_lower:
            icon = "🌦️"
        elif "overcast" in desc_lower or "cloudy" in desc_lower:
            icon = "☁️"
        elif "mist" in desc_lower or "fog" in desc_lower or "haze" in desc_lower:
            icon = "🌫️"
        elif "partly" in desc_lower or "partly cloudy" in desc_lower:
            icon = "⛅"
        elif "sunny" in desc_lower or "clear" in desc_lower:
            icon = "☀️"
        else:
            icon = "🌡️"
            
        return f"{icon}  {feels_like}°C  {label_name}"
    except Exception:
        return f"󰖑  {label_name} error"

home_json = os.environ.get("WEATHER_HOME_JSON", "")
uni_json = os.environ.get("WEATHER_UNI_JSON", "")

home_text = parse_weather(home_json, "Home")
uni_text = parse_weather(uni_json, "University")

print(f"{home_text}  ·  {uni_text}")
PYEOF
    )
fi

# Fallback if python failed
[[ -z "$WEATHER_TEXT" ]] && WEATHER_TEXT="󰖑  Weather unavailable"

# ── Patch swaync config ──────────────────────────────────────────
before=$(cksum < "$SWAYNC_CONFIG")
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$SCRIPT_DIR${PYTHONPATH:+:$PYTHONPATH}" python3 - "$SWAYNC_CONFIG" "$WEATHER_TEXT" <<'PYEOF' || exit 1
import sys
from swaync_config import edit_config

config_path  = sys.argv[1]
weather_text = sys.argv[2]

with edit_config(config_path) as cfg:
    wc = cfg.setdefault("widget-config", {})
    wc["label#weather"] = {"text": weather_text, "markup": False}

    widgets = cfg.get("widgets", [])
    if "label#weather" not in widgets:
        title_idx = widgets.index("title") if "title" in widgets else -1
        widgets.insert(title_idx + 1, "label#weather")
        cfg["widgets"] = widgets
PYEOF

# ── Reload swaync (only on a real change, see gcal-widget.sh) ────────
[[ "$(cksum < "$SWAYNC_CONFIG")" == "$before" ]] || swaync-client --reload-config
