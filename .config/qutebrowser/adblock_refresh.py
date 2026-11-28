"""Refresh ad-block lists when they are more than a week old.

qutebrowser downloads its block lists only when :adblock-update runs. This
module runs that command once, shortly after startup, when the cached host
list is stale or missing. Each profile (including web apps) has its own lists.
"""

from pathlib import Path
import sys
import time

# Do not import qutebrowser.components here. qutebrowser removes modules that
# config.py imports from sys.modules, then loads the components itself. An
# early import registers :adblock-update twice and qutebrowser fails at start.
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
    hostblock = sys.modules.get("qutebrowser.components.hostblock")
    commands = sys.modules.get("qutebrowser.components.adblockcommands")
    if hostblock is None or commands is None:
        return
    if hostblock.host_blocker is None or not qute_config.val.content.blocking.enabled:
        return
    log.misc.info("Ad-block lists are over a week old; running :adblock-update.")
    commands.adblock_update()


# :config-source runs this file again. Schedule at most one refresh per process.
# The flag is kept on a module that qutebrowser loads before config.py.
if not getattr(qute_config, "_qute_refresh_scheduled", False) and lists_are_stale():
    qute_config._qute_refresh_scheduled = True
    QTimer.singleShot(START_DELAY_MS, refresh)
