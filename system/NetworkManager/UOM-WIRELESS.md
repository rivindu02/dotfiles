# UOM Wireless portal

The saved campus login address found in Brave history is
<https://wlan.uom.lk/login.html>. It has not been verified from the campus network
in this session. No login credentials are stored in these dotfiles.

## Why the redirect stops with Quad9

Before sign-in, the campus network blocks all outside traffic except its own DNS
servers and the portal. With the default resolver, any lookup succeeds, the
first plain-HTTP request is intercepted, and the browser lands on the login
page. With Quad9, every lookup goes to 9.9.9.9. The campus blocks that, so
lookups time out, no HTTP request is ever sent, and nothing is redirected.
Pages just keep loading.

The portal probe also needs DNS. NetworkManager and qutebrowser's
`captive_portal.py` both fetch `http://ping.archlinux.org/nm-check.txt` to spot
the portal. The script therefore routes two names to campus DNS on the UOM link:
`~wlan.uom.lk` (the login page) and `~ping.archlinux.org` (the probe). Everything
else still uses Quad9.

NetworkManager has saved more than one profile for this SSID (`UoM_Wireless`,
`UoM_Wireless 1`, `UoM_Wireless 2`). As of 2026-11-27 all three use campus DHCP
DNS, which works with the portal, so the script is only needed if a profile is
switched to manual Quad9 DNS again. Then run it for each profile, because any of
them can be the one that connects. The duplicates are removal
candidates (see `AUDIT.md` §5).

Do not apply `system/doh-quad9/` as written. Its `dns=none` stops NetworkManager
from passing campus DNS to systemd-resolved, so neither exception can work.

From the repository root, run this in your desktop terminal:

```sh
bash system/apply-uom-wireless-dns.sh
```

If NetworkManager saved the connection under a different name, pass that name:

```sh
nmcli -f NAME,TYPE connection show
bash system/apply-uom-wireless-dns.sh 'your saved UOM profile name'
```

The script verifies that the selected profile is Wi-Fi, its SSID is
`UoM_Wireless`, `UoM.Wireless`, or `UoM-Wireless`, and IPv4 uses DHCP. It pins
the connection UUID and reads all previous settings before modifying it.
It prints a rollback command; save it before reconnecting.

It enables DHCP DNS, clears manually configured DNS server addresses on this
profile, appends `~wlan.uom.lk` and `~ping.archlinux.org` to DNS routing domains, and disables DNS-over-TLS
on this link. IPv6 DNS is adjusted too if its method is `auto`. This lets the
campus DNS answer the portal lookup without waiting for a TLS attempt. DNS
search/routing domains already on the profile are preserved. Global Quad9 and
Tailscale settings are not edited. Other names still follow the resolver's
existing routing rules, including any DNS domains supplied by campus DHCP.

The settings apply at the next reconnect; the script does not disconnect you.
NetworkManager may require local administrator authentication to edit a profile.
The script does not change MAC addresses, routes, browser TLS validation, or
credentials, and does not submit a login.

## Verify on campus

Reconnect to the selected campus network, then run:

```sh
resolvectl status
resolvectl query wlan.uom.lk
curl --connect-timeout 5 --max-time 15 -o /dev/null -w 'HTTP %{http_code}\n' https://wlan.uom.lk/login.html
```

Check that `resolvectl status` shows campus DNS servers and `~wlan.uom.lk` on
the Wi-Fi link, and the lookup uses that link. A returned HTTP status establishes
an HTTPS response, not successful sign-in. Open the portal in qutebrowser and
check that the form loads and sign-in grants internet access. Do not use `curl
-k` to hide certificate failures. If the lookup succeeds but the portal remains
blank, compare the same URL in Brave; that requires browser/page investigation
rather than assuming DNS is the cause.

To undo, run the rollback command printed by the script and reconnect. It
restores the exact DNS settings captured before that invocation.

## Validation and limitations

The script is checked with Bash syntax, ShellCheck, and isolated fake-nmcli
tests covering profile guards, DHCP/IPv6 behavior, rollback, failure handling,
and repeated application. The current restricted runner cannot access
NetworkManager, resolver services, or the campus network, so neither profile
installation nor live portal/sign-in success is verified.

Reference behavior: [NetworkManager DNS routing domains](https://www.networkmanager.dev/docs/api/latest/settings-ipv4.html)
and [systemd-resolved query routing](https://www.freedesktop.org/software/systemd/man/latest/systemd-resolved.service.html).
