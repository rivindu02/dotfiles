#!/usr/bin/env python3
"""Live DNS checks and header-only outbound observation; uses no extra packages."""
import collections
import json
import secrets
import socket
import struct
import subprocess
import threading
import time
import uuid


def run(*args, check=True):
    return subprocess.run(args, text=True, capture_output=True, check=check, timeout=45).stdout


def query(name, qtype=1, server='127.0.0.53', timeout=15):
    ident = secrets.randbelow(65536)
    labels = b''.join(bytes([len(x)]) + x.encode() for x in name.rstrip('.').split('.')) + b'\0'
    # Request DNSSEC records and authenticated-data indication.
    request = struct.pack('!6H', ident, 0x0120, 1, 0, 0, 1) + labels
    request += struct.pack('!HH', qtype, 1) + b'\0' + struct.pack('!HHIH', 41, 1232, 0x8000, 0)
    family = socket.AF_INET6 if ':' in server else socket.AF_INET
    with socket.socket(family, socket.SOCK_DGRAM) as sock:
        sock.settimeout(timeout)
        sock.connect((server, 53))
        sock.send(request)
        data = sock.recv(65535)
    rid, flags, qd, an, ns, ar = struct.unpack('!6H', data[:12])
    assert rid == ident
    def skip_name(pos):
        while data[pos]:
            if data[pos] & 0xc0 == 0xc0:
                return pos + 2
            pos += data[pos] + 1
        return pos + 1
    pos = 12
    for _ in range(qd):
        pos = skip_name(pos) + 4
    records = []
    for _ in range(an):
        pos = skip_name(pos)
        typ, cls, ttl, size = struct.unpack('!HHIH', data[pos:pos+10])
        pos += 10
        raw = data[pos:pos+size]
        if typ == 1 and size == 4:
            value = socket.inet_ntop(socket.AF_INET, raw)
        elif typ == 28 and size == 16:
            value = socket.inet_ntop(socket.AF_INET6, raw)
        elif typ == 16:
            value = raw[1:1+raw[0]].decode(errors='replace')
        else:
            value = f'type={typ}'
        records.append((typ, ttl, value))
        pos += size
    return {'rcode': flags & 15, 'ad': bool(flags & 32), 'answers': records, 'authority': ns}


counts = collections.Counter()
stop = threading.Event()
capture_errors = []
quad9 = {'9.9.9.9', '149.112.112.112', '2620:fe::fe', '2620:fe::9'}


def observe(sock):
    try:
        while not stop.is_set():
            try:
                packet, addr = sock.recvfrom(65535)
            except socket.timeout:
                continue
            if addr[0] in ('lo', 'tailscale0') or addr[2] != socket.PACKET_OUTGOING:
                continue
            eth = int.from_bytes(packet[12:14], 'big')
            ip = packet[14:]
            if eth == 0x0800:
                proto, dest, pos = ip[9], socket.inet_ntop(socket.AF_INET, ip[16:20]), (ip[0] & 15)*4
            elif eth == 0x86dd:
                proto, dest, pos = ip[6], socket.inet_ntop(socket.AF_INET6, ip[24:40]), 40
                # Walk hop-by-hop, routing and destination-option headers.
                while proto in (0, 43, 60):
                    proto, pos = ip[pos], pos + (ip[pos+1]+1)*8
            else:
                continue
            if proto not in (6, 17) or len(ip) < pos+4:
                continue
            port = int.from_bytes(ip[pos+2:pos+4], 'big')
            if port in (53, 853, 9953, 8853):
                counts[f'forbidden {addr[0]} {dest}:{port}'] += 1
            if port == 443 and proto == 6 and dest in quad9:
                counts[f'Quad9 HTTPS {dest}:443'] += 1
    except Exception as exc:
        capture_errors.append(str(exc))


def main():
    with socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(3)) as sock:
        sock.settimeout(0.2)
        thread = threading.Thread(target=observe, args=(sock,), daemon=True)
        thread.start()
        try:
            # Include fresh TLS connections and bootstrap in the observation window.
            run('systemctl', 'restart', 'dnscrypt-proxy')
            run('resolvectl', 'reset-server-features')
            for _ in range(30):
                try:
                    result = query('example.com', server='127.0.0.1', timeout=2)
                    if result['rcode'] == 0 and result['answers']:
                        break
                except (OSError, AssertionError):
                    time.sleep(0.5)
            else:
                raise AssertionError('Encrypted proxy did not recover after restart')
            run('resolvectl', 'reset-server-features')
            run('resolvectl', 'flush-caches')
            for server in ('127.0.0.1', '::1', '127.0.0.53'):
                for typ in (1, 28):
                    result = query('example.com', typ, server)
                    assert result['rcode'] == 0 and any(x[0] == typ for x in result['answers']), result
                print(f'PASS A and AAAA via {server}', flush=True)
            assert socket.getaddrinfo('archlinux.org', 443)
            print('PASS system NSS/getaddrinfo resolution', flush=True)
            proto = query('proto.on.quad9.net', 16)
            assert any(x[2] == 'doh' for x in proto['answers']), proto
            print('PASS Quad9 protocol TXT = doh', flush=True)
            signed = query('cloudflare.com', server='127.0.0.1')
            assert signed['rcode'] == 0 and signed['ad'], signed
            bogus = query('dnssec-failed.org')
            assert bogus['rcode'] == 2, bogus
            print('PASS Quad9 DNSSEC: valid answer authenticated at proxy; bogus signature SERVFAIL via system resolver', flush=True)
            blocked = query('isitblocked.org', server='127.0.0.1')
            assert blocked['rcode'] == 3 and blocked['authority'] == 0, blocked
            print('PASS Quad9 threat-block test NXDOMAIN with no authority records', flush=True)
            # A fresh cache entry: TTL must decrease on the second direct proxy query.
            first = query('www.iana.org', server='127.0.0.1')
            time.sleep(1.2)
            second = query('www.iana.org', server='127.0.0.1')
            assert first['rcode'] == second['rcode'] == 0
            assert first['answers'] and second['answers']
            assert second['answers'][0][1] < first['answers'][0][1], (first, second)
            print('PASS local proxy cache (decreasing TTL)', flush=True)
            status = json.loads(run('tailscale', 'status', '--json'))
            assert status['BackendState'] == 'Running'
            hostname = status['Self']['DNSName'].rstrip('.')
            magic = query(hostname)
            assert magic['rcode'] == 0 and magic['answers'], magic
            short = hostname.split('.')[0]
            assert socket.getaddrinfo(short, None)
            print(f'PASS MagicDNS full and short hostname: {hostname}, {short}', flush=True)
            peers = [p for p in status.get('Peer', {}).values() if p.get('Online')]
            if peers:
                peer = peers[0]['DNSName'].rstrip('.')
                assert query(peer)['rcode'] == 0
                ping = subprocess.run(['tailscale', 'ping', '--c', '1', '--timeout', '8s', peer], text=True, capture_output=True, timeout=15)
                print(f'Tailscale peer ping: {ping.stdout.strip()} {ping.stderr.strip()}', flush=True)
            # Failure must not trigger the previous public/ISP resolvers.
            try:
                run('systemctl', 'stop', 'dnscrypt-proxy')
                run('resolvectl', 'flush-caches')
                try:
                    failure = query(f'{uuid.uuid4().hex}.example.com', timeout=8)
                    assert failure['rcode'] == 2, failure
                except (socket.timeout, ConnectionRefusedError):
                    pass
                assert query(hostname)['rcode'] == 0
                print('PASS fail-closed public DNS with proxy stopped; MagicDNS still works', flush=True)
            finally:
                run('systemctl', 'start', 'dnscrypt-proxy')
            # Re-read persistent DNS settings and reinitialize resolved/Tailscale.
            run('nmcli', 'general', 'reload', 'conf,dns-full')
            run('systemctl', 'restart', 'systemd-resolved')
            run('systemctl', 'restart', 'tailscaled')
            for _ in range(20):
                try:
                    if query('example.com', timeout=3)['rcode'] == 0 and query(hostname, timeout=3)['rcode'] == 0:
                        break
                except OSError:
                    pass
                time.sleep(0.5)
            else:
                raise AssertionError('DNS/MagicDNS did not recover after service restart')
            for unit in ('dnscrypt-proxy', 'systemd-resolved', 'NetworkManager', 'tailscaled'):
                assert run('systemctl', 'is-enabled', unit).strip() == 'enabled'
                assert run('systemctl', 'is-active', unit).strip() == 'active'
            for link in json.loads(run('ip', '-j', 'link', 'show')):
                if link['ifname'] in ('lo', 'tailscale0'):
                    continue
                dns = run('resolvectl', 'dns', link['ifname']).strip()
                assert not dns.split(':', 1)[1].strip(), dns
            print('PASS persistent services and DNS reload; physical links have no DNS servers', flush=True)
            routes = json.loads(run('ip', '-j', '-6', 'route', 'show', 'default'))
            print('IPv6 upstream: ' + ('default route exists' if routes else 'UNTESTED: no IPv6 default route'), flush=True)
            print(run('resolvectl', 'status'), flush=True)
        finally:
            stop.set()
            thread.join(timeout=2)
    assert not capture_errors, capture_errors
    print('Outbound packet header counts: ' + json.dumps(dict(counts)), flush=True)
    assert not any(k.startswith('forbidden') for k in counts), counts
    assert any(k.startswith('Quad9 HTTPS') for k in counts), counts
    print('PASS observed Quad9 TCP/443; zero outbound DNS/DoT on physical interfaces during normal, restart and failure tests', flush=True)


if __name__ == '__main__':
    main()
