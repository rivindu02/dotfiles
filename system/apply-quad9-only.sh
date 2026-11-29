#!/usr/bin/env bash
# Make saved Wi-Fi/Ethernet profiles use only the global Quad9 resolver
# (system/resolved/20-dns-over-tls.conf). NetworkManager otherwise gives each
# DHCP link the router's DNS plus the implicit "~." route, so systemd-resolved
# queries the router in parallel with Quad9.
# UOM campus profiles are skipped: the portal needs campus DNS before sign-in
# (see system/apply-uom-wireless-dns.sh and NetworkManager/UOM-WIRELESS.md).
# Changes apply on the next reconnect. Captive portals on other networks
# (cafes, hotels) will not redirect; undo with the printed rollback commands.
set -euo pipefail

if [[ ${1:-} == --help || $# -gt 1 ]]; then
    printf 'Usage: bash %s [--dry-run]\n' "$0"
    exit 0
fi
dry_run=0
[[ ${1:-} == --dry-run ]] && dry_run=1

rollback_file=${XDG_STATE_HOME:-$HOME/.local/state}/quad9-only-rollback.sh
get_setting() {
    nmcli --escape no -g "$1" connection show uuid "$2"
}

rollback=()
targets=()
while IFS=: read -r uuid type; do
    [[ $type == 802-11-wireless || $type == 802-3-ethernet ]] || continue
    if [[ $type == 802-11-wireless ]]; then
        case "$(get_setting 802-11-wireless.ssid "$uuid")" in
            UoM_Wireless|UoM.Wireless|UoM-Wireless) continue ;;
        esac
    fi
    [[ $(get_setting ipv4.method "$uuid") == auto ]] || continue
    changes=(ipv4.ignore-auto-dns yes)
    undo=(ipv4.ignore-auto-dns "$(get_setting ipv4.ignore-auto-dns "$uuid")")
    if [[ $(get_setting ipv6.method "$uuid") == auto ]]; then
        changes+=(ipv6.ignore-auto-dns yes)
        undo+=(ipv6.ignore-auto-dns "$(get_setting ipv6.ignore-auto-dns "$uuid")")
    fi
    targets+=("$(get_setting connection.id "$uuid")")
    rollback+=("$(printf '%q ' nmcli connection modify uuid "$uuid" "${undo[@]}")")
    (( dry_run )) || nmcli connection modify uuid "$uuid" "${changes[@]}"
done < <(nmcli -t -f UUID,TYPE connection show)

printf 'Profiles%s:\n' "$( (( dry_run )) && echo ' that would change' || echo ' changed')"
printf '  %s\n' "${targets[@]}"
(( dry_run )) && exit 0

mkdir -p "$(dirname "$rollback_file")"
{
    printf '#!/usr/bin/env bash\n# Restore DHCP DNS settings from %s\n' "$(date -Is)"
    printf '%s\n' "${rollback[@]}"
} > "$rollback_file"
printf '\nRollback: bash %q\n' "$rollback_file"
printf 'Reconnect Wi-Fi to apply, then check: resolvectl status wlo1 (no DNS servers listed)\n'
