"""Test launcher isolation/lifecycle. Does not claim WebAuthn or rosec compatibility."""

import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / ".config/qutebrowser/passkeys/manage.py"
spec = importlib.util.spec_from_file_location("passkeys", SCRIPT)
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="qute-passkey-launcher-")
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.environment = {
            "XDG_RUNTIME_DIR": str(self.folder / "runtime"),
            "XDG_CONFIG_HOME": str(self.folder / "config"),
            "XDG_DATA_HOME": str(self.folder / "data"),
            "XDG_CACHE_HOME": str(self.folder / "cache"),
            "DBUS_SESSION_BUS_ADDRESS": "unix:path=/synthetic-desktop-bus",
            "ROSEC_SOCKET": "/synthetic-existing-rosec-bus",
        }
        self.patcher = patch.dict(os.environ, self.environment)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def handoff(self, value="unix:path=/synthetic-private-bus"):
        directory = helper.private_dir(helper.runtime_path())
        path = directory / "bus.json"
        path.write_text(json.dumps(value))
        path.chmod(0o600)
        return path

    def test_private_storage_and_existing_socket_override_removed(self):
        env = helper.provider_env()
        self.assertNotIn("ROSEC_SOCKET", env)
        self.assertEqual(env["XDG_DATA_HOME"], str(self.folder / "data" / helper.NAME))
        self.assertEqual(env["XDG_CACHE_HOME"], str(self.folder / "cache" / helper.NAME))
        self.assertEqual(env["XDG_RUNTIME_DIR"], self.environment["XDG_RUNTIME_DIR"])
        self.assertEqual(helper.config_path(), self.folder / "config" / helper.NAME / "config.toml")

    def test_client_uses_private_bus_and_only_supported_commands(self):
        self.handoff()
        with patch.object(helper.subprocess, "run") as run:
            helper.client("unlock")
        args, kwargs = run.call_args
        self.assertEqual(args[0], ["rosec", "--config", str(helper.config_path()), "unlock"])
        self.assertEqual(kwargs["env"]["DBUS_SESSION_BUS_ADDRESS"], "unix:path=/synthetic-private-bus")
        self.assertNotIn("ROSEC_SOCKET", kwargs["env"])
        with self.assertRaises(KeyError):
            helper.client_args("enable")

    def test_add_uses_packaged_bitwarden_pm_kind(self):
        self.assertEqual(helper.client_args("add"),
                         ["rosec", "--config", str(helper.config_path()),
                          "provider", "add", "bitwarden-pm", "--id", "bitwarden"])

    def test_gui_unlock_uses_rosec_owned_prompt_on_private_bus(self):
        self.handoff()
        with patch.object(helper.subprocess, "run") as run:
            helper.client("unlock-gui")
        self.assertEqual(run.call_args.args[0][-2:], ["unlock", "--gui"])
        self.assertEqual(run.call_args.kwargs["env"]["DBUS_SESSION_BUS_ADDRESS"],
                         "unix:path=/synthetic-private-bus")

    def test_provider_state_reports_locked_without_leaking_labels(self):
        self.handoff()
        row = ["bitwarden", "SYNTHETIC_PRIVATE_LABEL", "bitwarden-pm", True,
               False, False, 0, 0, ["Fido2"]]
        for locked in (True, False):
            row[3] = locked
            reply = json.dumps({"type": "a(sssbbbttas)", "data": [[row]]})
            with patch.object(helper.subprocess, "run", return_value=SimpleNamespace(stdout=reply)):
                result = helper.provider_state()
            self.assertEqual(result, {"present": True, "locked": locked, "fido2": True})
            self.assertNotIn("SYNTHETIC_PRIVATE_LABEL", json.dumps(result))

    def test_provider_state_rejects_unknown_wire_format(self):
        self.handoff()
        with patch.object(helper.subprocess, "run", return_value=SimpleNamespace(stdout='{"type":"unknown"}')):
            with self.assertRaises(RuntimeError):
                helper.provider_state()

    @unittest.skipUnless(Path("/usr/lib/rosec/providers/rosec_bitwarden_pm.wasm.policy.toml").exists(),
                         "Bitwarden provider package not installed")
    def test_provider_kind_matches_installed_plugin_manifest(self):
        import tomllib
        policy = tomllib.loads(Path("/usr/lib/rosec/providers/rosec_bitwarden_pm.wasm.policy.toml").read_text())
        self.assertEqual(helper.PROVIDER_KIND, policy["kind"])

    def test_rejects_public_permissions_symlinks_and_network_bus_addresses(self):
        path = self.handoff()
        path.chmod(0o644)
        with self.assertRaises(RuntimeError):
            helper.read_bus()
        path.unlink()
        path.symlink_to(self.folder / "elsewhere")
        with self.assertRaises(OSError):
            helper.read_bus()
        path.unlink()
        for value in ("tcp:host=example.test,port=1234", {}, "unix:path=x\nother"):
            self.handoff(value)
            with self.subTest(value=value), self.assertRaises(RuntimeError):
                helper.read_bus()

    def test_rejects_oversized_handoff_and_non_private_directory(self):
        self.handoff("unix:" + "x" * 4096)
        with self.assertRaises(RuntimeError):
            helper.read_bus()
        helper.runtime_path().chmod(0o755)
        with self.assertRaises(RuntimeError):
            helper.read_bus()

    def test_daemon_removes_handoff_and_propagates_child_exit_status(self):
        fake_bin = self.folder / "bin"
        fake_bin.mkdir()
        fake = fake_bin / "rosecd"
        fake.write_text("#!/usr/bin/env python3\nimport json,os,pathlib,sys\n"
                        "p=pathlib.Path(os.environ['XDG_RUNTIME_DIR'])/'qutebrowser-bitwarden-passkeys'/'bus.json'\n"
                        "assert json.loads(p.read_text()) == 'unix:path=/synthetic-private-bus'\n"
                        "assert p.stat().st_mode & 0o777 == 0o600\n"
                        "assert 'ROSEC_SOCKET' not in os.environ\n"
                        "assert os.environ['XDG_DATA_HOME'].endswith('/data/qutebrowser-bitwarden-passkeys')\n"
                        "assert sys.argv[1:] == ['--config',os.environ['EXPECTED_CONFIG']]\n"
                        "sys.exit(23)\n")
        fake.chmod(0o755)
        env = dict(os.environ, PATH=str(fake_bin) + os.pathsep + os.environ["PATH"],
                   DBUS_SESSION_BUS_ADDRESS="unix:path=/synthetic-private-bus",
                   EXPECTED_CONFIG=str(helper.config_path()))
        result = subprocess.run(["python", str(SCRIPT), "daemon"], env=env,
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 23, result.stderr)
        self.assertFalse((helper.runtime_path() / "bus.json").exists())

    def test_serve_starts_a_new_bus_instead_of_using_desktop_bus(self):
        with patch.object(helper.subprocess, "call", return_value=0) as call:
            with patch.object(helper.sys, "argv", [str(SCRIPT), "serve"]):
                self.assertEqual(helper.main(), 0)
        self.assertEqual(call.call_args.args[0],
                         ["dbus-run-session", "--", helper.sys.executable, str(SCRIPT), "daemon"])

    def test_template_has_no_account_or_writable_provider_and_enables_authenticator(self):
        import tomllib
        config = tomllib.loads((SCRIPT.parent / "config.toml").read_text())
        self.assertTrue(config["service"]["fido2"])
        self.assertEqual(config["service"]["wasm_verify"], "required")
        self.assertFalse(config["service"]["ssh_fuse"])
        self.assertFalse(config["service"]["totp_fuse"])
        self.assertTrue(config["autolock"]["on_session_lock"])
        self.assertNotIn("provider", config)

    def test_generated_unit_uses_private_runtime_and_quotes_paths(self):
        with patch.object(helper, "HERE", Path('/tmp/space and "quote%/passkeys')):
            unit = helper.unit_text()
        self.assertIn('space and \\"quote%%/passkeys/manage.py"', unit)
        self.assertIn("RuntimeDirectoryMode=0700", unit)
        self.assertIn("UMask=0077", unit)
        self.assertIn('Environment="XDG_CONFIG_HOME=' + self.environment["XDG_CONFIG_HOME"] + '"', unit)
        self.assertNotIn("gnome-keyring", unit)
        self.assertNotIn("org.freedesktop.secrets", unit)

    def test_setup_configures_only_dedicated_services_and_uses_local_authentication(self):
        with patch.object(helper.shutil, "which", return_value="/synthetic/bin"):
            with patch.object(helper.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout="[service]\nfido2=true\n")) as run:
                with patch.object(helper, "client", return_value=SimpleNamespace(returncode=0)) as client:
                    helper.setup()
        self.assertEqual(stat.S_IMODE(helper.config_path().stat().st_mode), 0o600)
        self.assertEqual(helper.config_path().read_text(), (SCRIPT.parent / "config.toml").read_text())
        invocations = [call.args[0] for call in run.call_args_list]
        self.assertIn(["sudo", "systemctl", "enable", "--now", "rosec-uhid.socket"], invocations)
        self.assertIn(["systemctl", "--user", "enable", "--now", helper.UNIT], invocations)
        self.assertFalse(any("gnome-keyring" in str(args) for args in invocations))
        self.assertFalse(any(args[:2] == ["rosec", "enable"] for args in invocations))
        self.assertEqual(client.call_args_list[-1].args, ("add",))

    def test_setup_preserves_existing_provider_config_and_unlocks_instead_of_adding(self):
        private = helper.private_dir(helper.config_path().parent)
        existing = '[service]\nfido2=true\n[[provider]]\nkind="bitwarden-pm"\nid="personal"\n'
        (private / "config.toml").write_text(existing)
        with patch.object(helper.shutil, "which", return_value="/synthetic/bin"):
            with patch.object(helper.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout="[service]\nfido2=true\n")):
                with patch.object(helper, "client", return_value=SimpleNamespace(returncode=0)) as client:
                    helper.setup()
        self.assertEqual(helper.config_path().read_text(), existing)
        self.assertEqual(client.call_args_list[-1].args, ("unlock",))

    def test_old_provider_build_stops_before_service_changes(self):
        with patch.object(helper.shutil, "which", return_value="/synthetic/bin"):
            with patch.object(helper.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout="[service]\n")) as run:
                with self.assertRaisesRegex(RuntimeError, "must support FIDO2"):
                    helper.setup()
        self.assertEqual(run.call_count, 1)
        self.assertFalse((self.folder / "config/systemd/user" / helper.UNIT).exists())

    def test_config_validation_rejects_missing_disabled_or_nonboolean_fido2(self):
        for config in ("", "[service]\nfido2=false", '[service]\nfido2="true"'):
            with self.subTest(config=config):
                with patch.object(helper.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout=config)):
                    with self.assertRaisesRegex(RuntimeError, "must support FIDO2"):
                        helper.validate_config(self.folder / "config.toml")

    def test_config_validation_reports_stderr_without_dumping_config(self):
        result = SimpleNamespace(returncode=1, stderr="Error: synthetic config error\n",
                                 stdout="SYNTHETIC_PRIVATE_CONFIG_CONTENT")
        with patch.object(helper.subprocess, "run", return_value=result):
            with self.assertRaisesRegex(RuntimeError, "synthetic config error") as caught:
                helper.validate_config(self.folder / "config.toml")
        self.assertNotIn("SYNTHETIC_PRIVATE_CONFIG_CONTENT", str(caught.exception))

    @unittest.skipUnless(shutil.which("rosec"), "rosec not installed")
    def test_installed_rosec_parses_fido2_via_full_config(self):
        config = self.folder / "config.toml"
        config.write_text((SCRIPT.parent / "config.toml").read_text())
        helper.validate_config(config)

    def test_count_queries_public_metadata_without_unlocking_or_showing_rows(self):
        self.handoff()
        output = json.dumps([{"label": "SYNTHETIC_PRIVATE_LABEL", "attributes": {}}, {}])
        with patch.object(helper.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout=output)) as run:
            self.assertEqual(helper.visible_passkey_count(), 2)
        argv = run.call_args.args[0]
        self.assertEqual(argv[3:], ["search", "--no-unlock", "--format=json", "rosec:passkey=true"])
        self.assertNotIn("--no-dedup", argv)

    def test_count_rejects_unrecognized_output_instead_of_reporting_zero(self):
        self.handoff()
        for stdout in ('{"unexpected": []}', '"SYNTHETIC_PRIVATE_LABEL"'):
            with self.subTest(stdout=stdout):
                with patch.object(helper.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout=stdout)):
                    with self.assertRaises(RuntimeError):
                        helper.visible_passkey_count()

    def test_diagnose_does_not_emit_provider_status_or_passkey_rows(self):
        def run(args, **kwargs):
            if "--version" in args:
                return SimpleNamespace(stdout="", stderr="synthetic version")
            if "ProviderList" in args:
                row = ["bitwarden", "SYNTHETIC_SECRET", "bitwarden-pm", True,
                       False, False, 0, 0, ["Fido2"]]
                return SimpleNamespace(stdout=json.dumps({"type": "a(sssbbbttas)", "data": [[row]]}))
            return SimpleNamespace(stdout='{"rosec_devices": []}')
        self.handoff()
        with patch.object(helper, "client", return_value=SimpleNamespace(returncode=0, stdout="SYNTHETIC_SECRET")):
            with patch.object(helper, "visible_passkey_count", return_value=3):
                with patch.object(helper.subprocess, "run", side_effect=run):
                    with patch("sys.stdout", new_callable=io.StringIO) as stdout:
                        helper.diagnose()
        report = json.loads(stdout.getvalue())
        self.assertEqual(report["visible_passkey_entries"], 3)
        self.assertTrue(report["daemon_reachable"])
        self.assertTrue(report["bitwarden"]["locked"])
        self.assertIn(":passkey-unlock", report["action"])
        self.assertEqual(report["rosecd"], "synthetic version")
        self.assertNotIn("SYNTHETIC_SECRET", stdout.getvalue())

    def test_hid_probe_distinguishes_missing_node_from_no_device(self):
        import runpy
        probe = runpy.run_path(str(SCRIPT.parent / "hid_probe.py"))["probe"]
        sysfs, dev = self.folder / "sys", self.folder / "dev"
        for name, identity in (("hidraw0", "0003:00001209:00000053"),
                               ("hidraw1", "0003:00001234:00005678")):
            device = sysfs / name / "device"
            device.mkdir(parents=True)
            (device / "uevent").write_text("HID_ID=" + identity + "\n")
        report = probe(sysfs, dev)
        self.assertEqual(report, {"rosec_devices": [
            {"device": str(dev / "hidraw0"), "error": "device-node-not-visible"}]})

    @unittest.skipUnless(importlib.util.find_spec("fido2"), "python-fido2 not installed")
    def test_hid_probe_queries_getinfo_only_and_closes_device(self):
        import runpy
        from fido2 import hid
        from fido2 import ctap2
        probe = runpy.run_path(str(SCRIPT.parent / "hid_probe.py"))["probe"]
        sysfs, dev = self.folder / "sys", self.folder / "dev"
        (sysfs / "hidraw0/device").mkdir(parents=True)
        (sysfs / "hidraw0/device/uevent").write_text("HID_ID=0003:00001209:00000053\n")
        dev.mkdir()
        (dev / "hidraw0").touch()
        descriptor = SimpleNamespace(vid=0x1209, pid=0x0053)
        device = Mock()
        info = SimpleNamespace(versions=["FIDO_2_1"], options={"rk": True, "uv": False}, pin_uv_protocols=[])
        ctap = SimpleNamespace(info=info)
        with patch.object(hid, "get_descriptor", return_value=descriptor):
            with patch.object(hid, "open_connection", return_value=Mock()):
                with patch.object(hid, "CtapHidDevice", return_value=device):
                    with patch.object(ctap2, "Ctap2", return_value=ctap) as ctap_class:
                        report = probe(sysfs, dev)
        ctap_class.assert_called_once_with(device)
        device.close.assert_called_once_with()
        self.assertEqual(report["rosec_devices"][0]["options"], {"rk": True, "uv": False})


if __name__ == "__main__":
    unittest.main()
