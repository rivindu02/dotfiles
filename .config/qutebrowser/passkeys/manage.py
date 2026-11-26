#!/usr/bin/env python3
"""Run a rosec Bitwarden authenticator on its own bus, beside GNOME Keyring.

This is a desktop integration for an external provider, not a WebAuthn shim.
Diagnostics count public passkey metadata; passwords and private keys are never read.
"""

import argparse
import json
import os
from pathlib import Path
import shutil
import signal
import stat
import subprocess
import sys
import time
import tomllib

NAME = "qutebrowser-bitwarden-passkeys"
UNIT = NAME + ".service"
PROVIDER_KIND = "bitwarden-pm"
HERE = Path(__file__).resolve().parent


def private_dir(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o700):
        raise RuntimeError(f"Expected a user-owned directory with mode 0700: {path}")
    return path


def config_path():
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / NAME / "config.toml"


def runtime_path():
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime:
        raise RuntimeError("XDG_RUNTIME_DIR is required; run from your desktop session.")
    return Path(runtime) / NAME


def provider_env():
    env = dict(os.environ)
    # rosec would otherwise prefer this variable over the private session bus.
    env.pop("ROSEC_SOCKET", None)
    data_base = Path(env.get("XDG_DATA_HOME", Path.home() / ".local/share"))
    cache_base = Path(env.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    env["XDG_DATA_HOME"] = str(data_base / NAME)
    env["XDG_CACHE_HOME"] = str(cache_base / NAME)
    return env


def read_bus():
    directory = private_dir(runtime_path())
    path = directory / "bus.json"
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, encoding="utf-8") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) != 0o600 or info.st_size > 4096):
            raise RuntimeError("Invalid private bus handoff.")
        address = json.load(stream)
    if not isinstance(address, str) or not address.startswith("unix:") or "\n" in address:
        raise RuntimeError("Invalid private bus address.")
    return address


def client_args(args):
    # Administrative enable/disable would migrate the desktop Secret Service.
    # This wrapper deliberately exposes only operations needed for passkeys.
    commands = {
        "status": ["status"], "unlock": ["unlock"],
        "unlock-gui": ["unlock", "--gui"], "lock": ["lock"],
        "sync": ["sync"], "add": ["provider", "add", PROVIDER_KIND, "--id", "bitwarden"],
    }
    return ["rosec", "--config", str(config_path()), *commands[args]]


def client(command, *, capture=False):
    env = provider_env()
    env["DBUS_SESSION_BUS_ADDRESS"] = read_bus()
    return subprocess.run(client_args(command), env=env, check=not capture,
                          capture_output=capture, text=True,
                          timeout=10 if capture else None)


def daemon():
    directory = private_dir(runtime_path())
    address = os.environ.get("DBUS_SESSION_BUS_ADDRESS", "")
    if not address.startswith("unix:"):
        raise RuntimeError("Launch the daemon with the serve command.")
    path = directory / "bus.json"
    # RuntimeDirectory is private to this service; replace stale state atomically.
    temporary = directory / "bus.tmp"
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        os.fchmod(stream.fileno(), 0o600)
        json.dump(address, stream)
    temporary.replace(path)
    child = None
    try:
        child = subprocess.Popen(["rosecd", "--config", str(config_path())], env=provider_env())

        def stop(_signum, _frame):
            if child.poll() is None:
                child.terminate()

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        return child.wait()
    finally:
        path.unlink(missing_ok=True)
        if child is not None and child.poll() is None:
            child.terminate()
            child.wait(timeout=10)


def unit_text():
    def quote(value):
        return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%") + '"'

    command = " ".join(map(quote, [sys.executable, HERE / "manage.py", "serve"]))
    bases = {
        "XDG_CONFIG_HOME": os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")),
        "XDG_DATA_HOME": os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share")),
        "XDG_CACHE_HOME": os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache")),
    }
    environment = "\n".join("Environment=" + quote(f"{key}={value}") for key, value in bases.items())
    return f"""[Unit]
Description=Bitwarden passkeys for browsers (isolated rosec)
PartOf=graphical-session.target
After=graphical-session.target

[Service]
Type=simple
ExecStart={command}
{environment}
RuntimeDirectory={NAME}
RuntimeDirectoryMode=0700
UMask=0077
Restart=on-failure
RestartSec=3
TimeoutStopSec=15
LimitCORE=0

[Install]
WantedBy=graphical-session.target
"""


def validate_config(config):
    # `config get` has an allowlist unrelated to the full daemon config:
    # rosec 0.0.40 supports FIDO2 but rejects `config get service.fido2`.
    # Inspect the daemon's parsed/merged representation instead, so older
    # builds that silently discard unknown TOML fields still fail closed.
    result = subprocess.run(
        ["rosec", "--config", str(config), "config", "show", "--show-defaults"],
        env=provider_env(), capture_output=True, text=True, timeout=10,
    )
    if result.returncode:
        detail = result.stderr.strip() or f"exit status {result.returncode}"
        raise RuntimeError("rosec could not validate its configuration: " + detail)
    settings = tomllib.loads(result.stdout)
    if settings.get("service", {}).get("fido2") is not True:
        raise RuntimeError("rosec must support FIDO2 and the private config must have service.fido2=true.")


def visible_passkey_count():
    env = provider_env()
    env["DBUS_SESSION_BUS_ADDRESS"] = read_bus()
    result = subprocess.run(
        ["rosec", "--config", str(config_path()), "search", "--no-unlock",
         "--format=json", "rosec:passkey=true"],
        env=env, capture_output=True, text=True, timeout=10,
    )
    if result.returncode:
        raise RuntimeError("passkey-metadata-query-failed")
    # Cache-based search returns public metadata. Never use --no-dedup,
    # inspect/get/export, or emit raw results in diagnostic output.
    rows = json.loads(result.stdout)
    if isinstance(rows, dict):
        rows = rows.get("items")
    if not isinstance(rows, list):
        raise RuntimeError("unexpected-search-output-format")
    return len(rows)


def provider_state():
    """Read lock/capability flags, never expose provider labels or account names."""
    result = subprocess.run(
        ["busctl", "--address=" + read_bus(), "--json=short", "call",
         "org.freedesktop.secrets", "/org/rosec/Daemon", "org.rosec.Daemon", "ProviderList"],
        capture_output=True, text=True, timeout=10, check=True,
    )
    reply = json.loads(result.stdout)
    if reply.get("type") != "a(sssbbbttas)":
        raise RuntimeError("unexpected-provider-list-format")
    rows, = reply["data"]
    for row in rows:
        if len(row) != 9 or not isinstance(row[3], bool) or not isinstance(row[8], list):
            raise RuntimeError("unexpected-provider-list-format")
        if row[0] == "bitwarden":
            return {"present": True, "locked": row[3], "fido2": "Fido2" in row[8]}
    return {"present": False}


def diagnose():
    report = {}
    for binary in ("rosec", "rosecd"):
        try:
            result = subprocess.run([binary, "--version"], capture_output=True,
                                    text=True, timeout=5, check=True)
            report[binary] = (result.stdout or result.stderr).strip()
        except (OSError, subprocess.SubprocessError) as error:
            report[binary] = {"error": type(error).__name__}
    try:
        report["daemon_reachable"] = client("status", capture=True).returncode == 0
        report["bitwarden"] = provider_state()
        if report["bitwarden"].get("locked"):
            report["action"] = "Provider locked: run :passkey-unlock in qutebrowser. Cached entries are not usable while locked. If it locks again immediately, inspect the service journal for sync timeouts or plugin invalidation."
        report["visible_passkey_entries"] = visible_passkey_count()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        report["provider_probe_error"] = type(error).__name__
    try:
        # HID INIT/getInfo can stall on a broken device. Kill only this probe
        # subprocess after ten seconds, never the running authenticator daemon.
        result = subprocess.run([sys.executable, str(HERE / "hid_probe.py")],
                                capture_output=True, text=True, timeout=10, check=True)
        report.update(json.loads(result.stdout))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        report["hid_probe_error"] = type(error).__name__
    print(json.dumps(report, indent=2))


def setup():
    if os.getuid() == 0:
        raise RuntimeError("Run as your desktop user, not root.")
    required = ["rosec", "rosecd", "rosec-prompt", "rosec-uhid", "dbus-run-session", "systemctl"]
    missing = [name for name in required if shutil.which(name) is None]
    if missing:
        raise RuntimeError("Missing " + ", ".join(missing) + ". Install first:\n"
                           "yay -S --needed rosec-bin rosec-provider-bitwarden-pm-bin rosec-uhid-bin")
    runtime_path()  # Fail before writing files outside a desktop session.
    config = config_path()
    private_dir(config.parent)
    if not config.exists():
        with config.open("x", encoding="utf-8") as stream:
            os.chmod(config, 0o600)
            stream.write((HERE / "config.toml").read_text())
    # Refuse older builds without the required configuration key before starting
    # services. Unknown config keys must not silently look like enabled FIDO2.
    validate_config(config)
    user_units = config.parent.parent / "systemd/user"
    user_units.mkdir(parents=True, exist_ok=True)
    unit = user_units / UNIT
    content = unit_text()
    if unit.exists() and unit.read_text() != content:
        raise RuntimeError(f"Refusing to overwrite a different unit: {unit}")
    unit.write_text(content)
    subprocess.run(["sudo", "modprobe", "uhid"], check=True)
    subprocess.run(["sudo", "systemctl", "enable", "--now", "rosec-uhid.socket"], check=True)
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "--user", "enable", "--now", UNIT], check=True)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            if client("status", capture=True).returncode == 0:
                break
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired):
            pass
        time.sleep(0.25)
    else:
        raise RuntimeError(f"Provider did not start. Inspect: journalctl --user -u {UNIT} -n 40")
    settings = tomllib.loads(config.read_text())
    if not any(p.get("kind") in (PROVIDER_KIND, "bitwarden") for p in settings.get("provider", [])):
        client("add")  # rosec owns local password/2FA prompts; no secrets enter this script.
    else:
        client("unlock")
    print("Provider configured. In qutebrowser, choose a security key at the site's passkey prompt.")
    print("A real qutebrowser login still needs to be verified; setup alone does not prove compatibility.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["setup", "serve", "daemon", "status", "unlock", "unlock-gui", "lock", "sync", "add", "stop", "diagnose"])
    args = parser.parse_args()
    if args.command == "setup":
        setup()
    elif args.command == "serve":
        return subprocess.call(["dbus-run-session", "--", sys.executable, str(HERE / "manage.py"), "daemon"])
    elif args.command == "daemon":
        return daemon()
    elif args.command == "stop":
        subprocess.run(["systemctl", "--user", "disable", "--now", UNIT], check=True)
    elif args.command == "diagnose":
        diagnose()
    else:
        client(args.command)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"Bitwarden passkeys: {error}", file=sys.stderr)
        sys.exit(1)
