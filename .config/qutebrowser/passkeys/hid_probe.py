"""Query only rosec's public CTAP getInfo; never request an assertion or PIN."""

import json
import os
from pathlib import Path


def probe(sysfs=Path("/sys/class/hidraw"), dev=Path("/dev")):
    nodes = []
    for node in sorted(sysfs.glob("hidraw*")):
        try:
            fields = dict(line.split("=", 1) for line in
                          (node / "device/uevent").read_text().splitlines() if "=" in line)
        except OSError:
            continue
        if fields.get("HID_ID") != "0003:00001209:00000053":
            continue
        path = dev / node.name
        result = {"device": str(path)}
        nodes.append(result)
        if not path.exists():
            result["error"] = "device-node-not-visible"
            continue
        if not os.access(path, os.R_OK | os.W_OK):
            result["error"] = "device-access-denied"
            continue
        try:
            from fido2 import hid
            from fido2.ctap2 import Ctap2
            descriptor = hid.get_descriptor(str(path))
            if (descriptor.vid, descriptor.pid) != (0x1209, 0x0053):
                result["error"] = "unexpected-device-identity"
                continue
            device = hid.CtapHidDevice(descriptor, hid.open_connection(descriptor))
            try:
                info = Ctap2(device).info
                result.update(ctap2=True, versions=info.versions,
                              options=info.options, pin_uv_protocols=info.pin_uv_protocols)
            finally:
                device.close()
        except ImportError:
            result["error"] = "python-fido2-not-installed"
        except Exception as error:
            # Exception text may come from a device. Report only its class.
            result["error"] = type(error).__name__
    return {"rosec_devices": nodes}


if __name__ == "__main__":
    print(json.dumps(probe()))
