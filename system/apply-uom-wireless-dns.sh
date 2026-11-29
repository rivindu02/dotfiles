#!/usr/bin/env bash
# Route the campus login hostname, and the portal probe host, through DHCP DNS
# on a saved UOM Wi-Fi profile. Before sign-in the campus blocks Quad9, so the
# probe (NetworkManager and qutebrowser's captive_portal.py both fetch
# http://ping.archlinux.org/nm-check.txt) must resolve via campus DNS to be redirected.
set -euo pipefail

if [[ ${1:-} == --help || $# -gt 1 ]]; then
    printf 'Usage: bash %s [NetworkManager-profile-name]\n' "$0"
    printf 'Default profile: UoM_Wireless. Changes apply on the next reconnect.\n'
    exit 0
fi

profile=${1:-UoM_Wireless}
# Resolve once and use the UUID so a renamed/duplicate profile cannot redirect
# subsequent reads or the modification to a different connection.
uuid=$(nmcli -g connection.uuid connection show id "$profile")
get_setting() {
    nmcli --escape no -g "$1" connection show uuid "$uuid"
}

connection_type=$(get_setting connection.type)
if [[ $connection_type != 802-11-wireless ]]; then
    printf 'Refusing to change a non-Wi-Fi profile.\n' >&2
    exit 1
fi
ssid=$(get_setting 802-11-wireless.ssid)
case "$ssid" in
    UoM_Wireless|UoM.Wireless|UoM-Wireless) ;;
    *) printf 'Refusing to change a profile whose SSID is not a recognized UOM network: %s\n' "$ssid" >&2; exit 1 ;;
esac
ipv4_method=$(get_setting ipv4.method)
if [[ $ipv4_method != auto ]]; then
    printf 'This fix requires DHCP (ipv4.method=auto); no settings changed.\n' >&2
    exit 1
fi

domains='~wlan.uom.lk,~ping.archlinux.org'
changes=(ipv4.ignore-auto-dns no ipv4.dns '' +ipv4.dns-search "$domains"
         connection.dns-over-tls 0)
properties=(ipv4.ignore-auto-dns ipv4.dns ipv4.dns-search connection.dns-over-tls)
ipv6_method=$(get_setting ipv6.method)
if [[ $ipv6_method == auto ]]; then
    changes+=(ipv6.ignore-auto-dns no ipv6.dns '' +ipv6.dns-search "$domains")
    properties+=(ipv6.ignore-auto-dns ipv6.dns ipv6.dns-search)
fi

# Print an exact rollback command before changing anything. These properties
# contain resolver settings only; never request or display Wi-Fi credentials.
rollback=(nmcli connection modify uuid "$uuid")
for property in "${properties[@]}"; do
    value=$(get_setting "$property")
    # nmcli displays this enum as e.g. "0 (no)"; modification takes its number.
    if [[ $property == connection.dns-over-tls ]]; then
        value=${value%% *}
    fi
    rollback+=("$property" "$value")
done
printf 'Save this command to restore the previous DNS settings:\n'
printf '%q ' "${rollback[@]}"
printf '\n\n'

nmcli connection modify uuid "$uuid" "${changes[@]}"
printf 'Updated DNS settings for %s (%s).\n' "$profile" "$ssid"
printf 'Reconnect to campus Wi-Fi to apply. Then run:\n'
printf '  resolvectl query wlan.uom.lk\n'
printf '  curl --connect-timeout 5 --max-time 15 -o /dev/null -w "HTTP %%{http_code}\\n" https://wlan.uom.lk/login.html\n'
printf 'Open https://wlan.uom.lk/login.html in qutebrowser and test sign-in.\n'
