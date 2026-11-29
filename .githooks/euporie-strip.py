#!/usr/bin/env python3
# git clean filter: drop the "recent_files" lists euporie writes into its
# config.json, so opened notebook paths never get committed.
import json
import sys


def reject_constant(_value):
    raise ValueError("Non-JSON constant")


def refuse_input():
    # Never echo input: it can contain private file paths.
    print(
        "euporie-strip: invalid JSON; refusing to output unfiltered content.",
        file=sys.stderr,
    )
    sys.exit(1)


try:
    cfg = json.loads(
        sys.stdin.buffer.read().decode("utf-8"), parse_constant=reject_constant
    )
    if not isinstance(cfg, dict):
        raise ValueError("Expected an object")
    cfg.pop("recent_files", None)
    for section in list(cfg):
        value = cfg[section]
        if isinstance(value, dict):
            value.pop("recent_files", None)
            if not value:
                del cfg[section]
    output = (json.dumps(cfg, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
except (ValueError, RecursionError):
    refuse_input()
sys.stdout.buffer.write(output)
