"""Refresh ad-block lists when they are more than a week old.

qutebrowser downloads its block lists only when :adblock-update runs. This
module runs that command once, shortly after startup, when the cached host
list is stale or missing. Each profile (including web apps) has its own lists.
"""

from pathlib import Path
import time

from qutebrowser.components import adblockcommands, hostblock
from qutebrowser.config import config as qute_config
from qutebrowser.qt.core import QTimer
from qutebrowser.utils import log, standarddir

MAX_AGE_SECONDS = 7 * 24 * 60 * 60
# Wait for the blockers to be initialised after the config is loaded.
START_DELAY_MS = 15000


def lists_are_stale():
    try:
        hosts = Path(standarddir.data()) / "blocked-hosts"
    except KeyError:
        # standarddir is not initialised (for example in tests).
        return False
    try:
        return time.time() - hosts.stat().st_mtime > MAX_AGE_SECONDS
    except FileNotFoundError:
        return True


def refresh():
    if hostblock.host_blocker is None or not qute_config.val.content.blocking.enabled:
        return
    log.misc.info("Ad-block lists are over a week old; running :adblock-update.")
    adblockcommands.adblock_update()


# :config-source runs this file again. Schedule at most one refresh per process.
if not getattr(adblockcommands, "_qute_refresh_scheduled", False) and lists_are_stale():
    adblockcommands._qute_refresh_scheduled = True
    QTimer.singleShot(START_DELAY_MS, refresh)
