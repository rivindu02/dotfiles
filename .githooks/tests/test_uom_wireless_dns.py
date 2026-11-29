"""Check profile guards with a fake bus and validate edits with real offline nmcli."""

import configparser
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "system/apply-uom-wireless-dns.sh"
UUID = "12345678-1234-1234-1234-123456789abc"
NMCLI = shutil.which("nmcli")
PROFILE = f"""[connection]
id=Campus custom name
uuid={UUID}
type=wifi
dns-over-tls=2
[wifi]
ssid=UoM_Wireless
[ipv4]
method=auto
dns=9.9.9.9;
dns-search=existing.example;
ignore-auto-dns=true
[ipv6]
method=auto
dns=2620:fe::fe;
dns-search=existing6.example;
ignore-auto-dns=true
"""


class UomDNSTests(unittest.TestCase):
    def invoke(self, overrides=None, fail=None, name="Campus custom name"):
        values = {
            "connection.uuid": UUID,
            "connection.type": "802-11-wireless",
            "802-11-wireless.ssid": "UoM_Wireless",
            "ipv4.method": "auto",
            "ipv6.method": "auto",
            "ipv4.ignore-auto-dns": "yes",
            "ipv6.ignore-auto-dns": "yes",
            "ipv4.dns": "9.9.9.9",
            "ipv6.dns": "2620:fe::fe",
            "ipv4.dns-search": "existing.example",
            "ipv6.dns-search": "existing6.example",
            "connection.dns-over-tls": "2 (yes)",
        }
        values.update(overrides or {})
        with tempfile.TemporaryDirectory(prefix="uom-dns-test-") as folder:
            tmp = Path(folder)
            fake = tmp / "nmcli"
            fake.write_text("#!/usr/bin/env python3\n" + """
import json, os, pathlib, sys
args = sys.argv[1:]
if '-g' in args:
    key = args[args.index('-g') + 1]
    if key == os.environ.get('FAIL_SETTING'):
        sys.exit(7)
    if key == 'connection.uuid':
        assert args[-2:] == ['id', os.environ['PROFILE_NAME']]
    else:
        assert args[-2:] == ['uuid', os.environ['PROFILE_UUID']]
    print(json.loads(os.environ['VALUES'])[key])
else:
    assert args[:4] == ['connection', 'modify', 'uuid', os.environ['PROFILE_UUID']]
    pathlib.Path(os.environ['CALLS']).write_text(json.dumps(args))
""")
            fake.chmod(0o755)
            calls = tmp / "calls.json"
            env = dict(os.environ, PATH=str(tmp) + os.pathsep + os.environ["PATH"],
                       VALUES=json.dumps(values), CALLS=str(calls),
                       PROFILE_NAME=name, PROFILE_UUID=UUID, FAIL_SETTING=fail or "")
            result = subprocess.run(["bash", str(SCRIPT), name], env=env,
                                    capture_output=True, text=True, timeout=10)
            return result, json.loads(calls.read_text()) if calls.exists() else None

    def test_guards_reject_other_networks_and_static_addressing(self):
        for override in ({"connection.type": "802-3-ethernet"},
                         {"802-11-wireless.ssid": "Home WiFi"},
                         {"ipv4.method": "manual"}):
            with self.subTest(override=override):
                result, calls = self.invoke(override)
                self.assertNotEqual(result.returncode, 0)
                self.assertIsNone(calls)

    def test_failed_reads_never_modify_profile(self):
        for key in ("connection.uuid", "ipv4.method", "ipv6.method", "ipv6.dns-search"):
            with self.subTest(key=key):
                result, calls = self.invoke(fail=key)
                self.assertNotEqual(result.returncode, 0)
                self.assertIsNone(calls)

    def test_ipv6_disabled_is_not_modified(self):
        result, calls = self.invoke({"ipv6.method": "disabled"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(any(arg.startswith("ipv6.") or arg.startswith("+ipv6.")
                             for arg in calls))

    @unittest.skipUnless(NMCLI, "nmcli is required for offline profile validation")
    def test_real_nmcli_round_trip_preserves_domains_and_restores_settings(self):
        result, calls = self.invoke(name="Campus name with 'quotes' and spaces")
        self.assertEqual(result.returncode, 0, result.stderr)

        def modify(profile, arguments):
            done = subprocess.run([NMCLI, "--offline", "connection", "modify", *arguments],
                                  input=profile, text=True, capture_output=True, timeout=10)
            self.assertEqual(done.returncode, 0, done.stderr)
            return done.stdout

        def parse(profile):
            parser = configparser.ConfigParser(interpolation=None)
            parser.read_string(profile)
            return parser

        updated = modify(PROFILE, calls[4:])
        # A second application must not duplicate the routing domain.
        self.assertEqual(parse(updated), parse(modify(updated, calls[4:])))
        config = parse(updated)
        for family in ("ipv4", "ipv6"):
            self.assertNotIn("dns", config[family])
            self.assertFalse(config[family].getboolean("ignore-auto-dns", fallback=False))
            self.assertIn("~wlan.uom.lk;", config[family]["dns-search"])
            self.assertIn("~ping.archlinux.org;", config[family]["dns-search"])
        self.assertIn("existing.example;", config["ipv4"]["dns-search"])
        self.assertIn("existing6.example;", config["ipv6"]["dns-search"])
        self.assertEqual(config["connection"]["dns-over-tls"], "0")
        rollback_line = result.stdout.splitlines()[1]
        # Bash %q uses shell escaping, so parse with Bash rather than shlex.
        decoded = subprocess.run(["bash", "-c", 'eval "set -- $1"; printf "%s\\0" "$@"',
                                  "rollback-test", rollback_line],
                                 capture_output=True, check=True)
        rollback = decoded.stdout.decode().rstrip("\0").split("\0")
        restored = parse(modify(updated, rollback[5:]))
        before = parse(PROFILE)
        for section in ("connection", "wifi", "ipv4", "ipv6"):
            self.assertEqual(dict(before[section]), dict(restored[section]))


if __name__ == "__main__":
    unittest.main()
