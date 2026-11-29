# Quad9 DNS over HTTPS

Public DNS follows this path:

```text
Applications → systemd-resolved (127.0.0.53)
             → dnscrypt-proxy (127.0.0.1 / ::1)
             → Quad9 Secure via HTTPS, TCP/443

MagicDNS → systemd-resolved → tailscaled's local DNS service
                           (100.100.100.100 / fd7a:115c:a1e0::53)
```

Quad9 Secure supplies malware/phishing blocking, DNSSEC validation, and no
EDNS Client Subnet. The four static stamps embed the documented IPv4/IPv6
addresses and `/dns-query`. Each address is also the HTTPS authority. TLS uses
the system CA store and checks the certificate's IP subject alternative name
(all four addresses were verified in Quad9's certificate). Separate authorities
avoid dnscrypt-proxy 2.1.20's shared hostname address-cache collision. There are
no remote resolver lists or plaintext bootstrap
resolvers. Only DoH is configured; HTTP/3, DNSCrypt and ODoH are disabled.
The stamps are static and must be updated if Quad9 changes its service addresses.

The existing systemd-resolved service and stub-resolv.conf symlink are retained
for Tailscale split DNS and short MagicDNS names. Public DNSSEC validation is
performed by Quad9 over authenticated DoH, with `require_dnssec=true` in the
proxy. dnscrypt-proxy is not itself a DNSSEC validator. systemd-resolved's
experimental duplicate local validation is disabled (`DNSSEC=no`) to avoid
startup feature-probing failures against a temporarily unavailable proxy.
Invalid signatures still return SERVFAIL to applications. Tailscale controls
its private unsigned zone. dnscrypt-proxy caches
answers locally and honors short authoritative TTLs.

NetworkManager still manages connectivity. Its DNS configuration is disabled
with **both** `dns=none` and `systemd-resolved=false`, so DHCP, IPv6 RA and saved
profile DNS settings cannot repopulate systemd-resolved after a network change.
Tailscale supplies its own split DNS directly to systemd-resolved. The late
resolved drop-in resets the old global DNS and fallback lists and disables DoT
on the local hop. The older `20-dns-over-tls.conf` remains overridden for easy
rollback; do not remove `90-quad9-doh.conf` on its own unless restoring old DNS.

Only `dnscrypt-proxy` is installed. Its service is enabled, its socket unit is
disabled, and a service drop-in retries startup after failures. NetworkManager,
systemd-resolved and tailscaled remain enabled. No firewall changes are made.

## Apply and verify

From this directory, run with local administrator authentication:

```sh
sudo bash apply.sh
```

The installer backs up relevant files, the resolv.conf symlink, package state,
resolver status and service state under `/var/backups/quad9-doh-TIMESTAMP` before
installing or changing configuration. It installs from the existing synchronized
pacman databases, without a database-only refresh or unrelated full upgrade.
The active network connection is not disconnected. Restarting tailscaled briefly
interrupts its connections while it reapplies split DNS.

Repeat live verification (temporarily stops the proxy to test fail-closed DNS
and restarts the DNS/Tailscale services):

```sh
sudo python3 verify.py
```

The verifier checks A/AAAA answers over both loopback families, system NSS,
Quad9's protocol TXT response (`doh`), valid and bogus DNSSEC, Quad9's threat
block test, cache TTLs, full and short MagicDNS, an online peer if available,
public DNS failure with the proxy stopped while MagicDNS remains functional,
service persistence and DNS reload. During the checks it counts outbound
packet headers on physical interfaces: Quad9 TCP/443 must be present and
DNS/DoT on ports 53/853/9953/8853 must be absent. It does not store packet payloads.
The verification report is saved in the backup directory.

Verified on 2026-11-20: all live checks passed. Observation counted 79 outbound
Quad9 HTTPS packets to `149.112.112.112` and 34 to `9.9.9.9`, and zero outbound
DNS/DoT packets on the monitored ports. Public DNS failed with the proxy stopped,
while MagicDNS continued working. Full/short MagicDNS names resolved, and the
online iPhone replied to Tailscale ping through DERP. All four services were
active/enabled and Tailscale reported no health warnings. Physical interfaces
had no DNS servers after the DNS reload and service restarts. IPv6 upstream
was untested because the hotspot had no IPv6 default route. No reboot or
physical network change was performed.

The successful installation's backup and report are under
`/var/backups/quad9-doh-20261120T061004Z/`. An earlier pre-package backup is under
`/var/backups/quad9-doh-20261120T060825Z/`; use the successful installation's
rollback script below.

## Rollback

The exact backup path is printed by the installer. To restore the settings
captured by the most recent invocation:

```sh
sudo bash -c 'exec bash "$(cat /var/backups/quad9-doh-latest)/rollback.sh"'
```

Or run `sudo bash /var/backups/quad9-doh-TIMESTAMP/rollback.sh` for a specific
backup. Rollback restores/removes only this installation's files, reloads DNS,
restarts resolved/Tailscale and restores the previously enabled services.
The dnscrypt-proxy package stays installed but is disabled if it was previously
absent. Optionally remove that package afterward with `sudo pacman -R dnscrypt-proxy`.
Rollback restores the original opportunistic DoT/plaintext-fallback policy.

## Limits

- An IPv6 default route is required to test IPv6 upstream DoH. IPv6 loopback
  and AAAA resolution still work on IPv4-only networks. IPv4 and IPv6 Quad9
  endpoints are configured together so reachable endpoints can be selected.
- Service reload/restart checks exercise persistent settings without rebooting
  or disconnecting Wi-Fi. A physical roam and reboot require later verification.
- If Quad9 DoH is blocked or unavailable, uncached public DNS fails. Captive
  portals and names available only through campus/LAN DNS may consequently fail.
  In particular, NetworkManager's existing `~wlan.uom.lk` exception is suppressed.
  Restoring that plaintext exception would relax the strict DoH policy.
- MagicDNS is answered locally by tailscaled; it does not use Quad9 DoH. Remote
  Tailscale traffic is encrypted by Tailscale. Future tailnet-wide DNS overrides,
  exit nodes or new split DNS routes may change the public DNS path; reverify
  if those settings change. No tailnet administration settings are modified.
- This governs applications using the system resolver. Applications with their
  own DNS/DoH, containers, VMs and VPN-specific resolvers can bypass it. There is
  no machine-wide firewall ban on other DNS traffic. Existing local mDNS remains
  enabled; it is local discovery, not public upstream DNS. LLMNR stays disabled.
- Packet observation verifies the tested traffic/window, not every future
  application or network. DNSSEC only authenticates zones that are signed;
  threat blocking cannot detect every malicious domain.

References: [ArchWiki dnscrypt-proxy](https://wiki.archlinux.org/title/Dnscrypt-proxy),
[ArchWiki NetworkManager](https://wiki.archlinux.org/title/NetworkManager),
[NetworkManager DNS settings](https://networkmanager.dev/docs/api/latest/NetworkManager.conf.html),
[Quad9 services](https://docs.quad9.net/services/),
[Quad9 verification](https://docs.quad9.net/FAQs/),
[Tailscale Linux DNS](https://tailscale.com/docs/reference/linux-dns).
