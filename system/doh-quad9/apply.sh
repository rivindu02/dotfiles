#!/usr/bin/env bash
set -euo pipefail
[[ $EUID == 0 ]] || { echo 'Run with sudo bash or pkexec bash.' >&2; exit 1; }
source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
backup=/var/backups/quad9-doh-$(date -u +%Y%m%dT%H%M%SZ)
install -d -m 700 "$backup"
printf '%s\n' "$backup" > /var/backups/quad9-doh-latest
paths=(etc/resolv.conf etc/systemd/resolved.conf etc/systemd/resolved.conf.d
       etc/NetworkManager/NetworkManager.conf etc/NetworkManager/conf.d
       etc/dnscrypt-proxy etc/systemd/system/dnscrypt-proxy.service.d)
for path in "${paths[@]}"; do
    if [[ -e /$path || -L /$path ]]; then
        mkdir -p "$backup/$(dirname "$path")"
        cp -a -- "/$path" "$backup/$path"
    fi
done
for unit in dnscrypt-proxy.service dnscrypt-proxy.socket systemd-resolved.service NetworkManager.service tailscaled.service; do
    printf '%s %s %s\n' "$unit" "$(systemctl is-enabled "$unit" 2>/dev/null || :)" "$(systemctl is-active "$unit" 2>/dev/null || :)" >> "$backup/services.txt"
done
pacman -Q > "$backup/packages.txt"
resolvectl status > "$backup/resolver-before.txt"
cat > "$backup/rollback.sh" <<'ROLLBACK'
#!/usr/bin/env bash
set -euo pipefail
[[ $EUID == 0 ]] || exit 1
backup=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
systemctl disable --now dnscrypt-proxy.service
# Remove only the files introduced by this installation.
for path in etc/systemd/resolved.conf.d/90-quad9-doh.conf etc/NetworkManager/conf.d/90-quad9-doh.conf etc/systemd/system/dnscrypt-proxy.service.d/90-restart.conf; do
    if [[ -e $backup/$path || -L $backup/$path ]]; then
        cp -a -- "$backup/$path" "/$path"
    else
        rm -f -- "/$path"
    fi
done
if [[ -e $backup/etc/dnscrypt-proxy/dnscrypt-proxy.toml ]]; then
    cp -a -- "$backup/etc/dnscrypt-proxy/dnscrypt-proxy.toml" /etc/dnscrypt-proxy/dnscrypt-proxy.toml
elif [[ -e $backup/package-default.toml ]]; then
    cp -a -- "$backup/package-default.toml" /etc/dnscrypt-proxy/dnscrypt-proxy.toml
fi
systemctl daemon-reload
nmcli general reload conf,dns-full
systemctl restart systemd-resolved
systemctl restart tailscaled
while read -r unit enabled active; do
    case $enabled in
        enabled) if ! systemctl is-enabled --quiet "$unit"; then systemctl enable "$unit"; fi ;;
        disabled) systemctl disable "$unit" ;;
    esac
    case $active in
        active) systemctl start "$unit" ;;
    esac
done < "$backup/services.txt"
echo 'Previous DNS configuration restored; dnscrypt-proxy package retained.'
ROLLBACK
chmod 700 "$backup/rollback.sh"
echo "Backup and rollback: $backup"
# Do not refresh repository databases alone: Arch does not support partial upgrades.
# Install from the currently synchronized package databases.
pacman -S --needed --noconfirm dnscrypt-proxy
cp -a /etc/dnscrypt-proxy/dnscrypt-proxy.toml "$backup/package-default.toml"
install -m 644 "$source_dir/dnscrypt-proxy.toml" /etc/dnscrypt-proxy/dnscrypt-proxy.toml
if ! dnscrypt-proxy -config /etc/dnscrypt-proxy/dnscrypt-proxy.toml -check; then
    bash "$backup/rollback.sh"
    exit 1
fi
install -d /etc/systemd/system/dnscrypt-proxy.service.d
cat > /etc/systemd/system/dnscrypt-proxy.service.d/90-restart.conf <<'UNIT'
[Unit]
StartLimitIntervalSec=0
[Service]
Restart=on-failure
RestartSec=5s
UNIT
systemctl daemon-reload
systemctl disable --now dnscrypt-proxy.socket 2>/dev/null || :
systemctl enable dnscrypt-proxy.service
systemctl restart dnscrypt-proxy.service
# Verify that the encrypted forwarder works before switching the system resolver.
ready=false
for attempt in {1..30}; do
    echo "Checking encrypted resolver readiness ($attempt/30)"
    if dnscrypt-proxy -resolve example.com -config /etc/dnscrypt-proxy/dnscrypt-proxy.toml; then
        ready=true
        break
    fi
    sleep 1
done
if [[ $ready != true ]]; then
    bash "$backup/rollback.sh"
    exit 1
fi
install -m 644 "$source_dir/90-quad9-doh.conf" /etc/systemd/resolved.conf.d/90-quad9-doh.conf
install -m 644 "$source_dir/90-quad9-doh-nm.conf" /etc/NetworkManager/conf.d/90-quad9-doh.conf
# Reload the DNS plugin without disconnecting the active Wi-Fi connection.
nmcli general reload conf,dns-full
for unit in systemd-resolved NetworkManager tailscaled; do
    if ! systemctl is-enabled --quiet "$unit"; then systemctl enable "$unit"; fi
done
# resolved persists per-link state across daemon restarts. Clear DNS formerly
# supplied by NM; future link changes cannot reintroduce it with dns=none.
while IFS=: read -r _ interface _; do
    interface=${interface// /}
    interface=${interface%%@*}
    case $interface in lo|tailscale0) continue ;; esac
    resolvectl revert "$interface"
done < <(ip -o link show)
systemctl restart systemd-resolved
systemctl restart tailscaled
resolvectl flush-caches
python3 "$source_dir/verify.py" | tee "$backup/verification.txt"
echo "Rollback: sudo bash $backup/rollback.sh"
