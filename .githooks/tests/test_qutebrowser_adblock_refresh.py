"""Check that stale ad-block lists are refreshed once per process."""

import os
from pathlib import Path
import runpy
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from qutebrowser.components import adblockcommands
from qutebrowser.utils import standarddir

ROOT = Path(__file__).resolve().parents[2]
HELPER = ROOT / ".config/qutebrowser/adblock_refresh.py"


class AdblockRefreshTests(unittest.TestCase):
    def setUp(self):
        self.data = tempfile.TemporaryDirectory()
        self.addCleanup(self.data.cleanup)
        patcher = patch.dict(standarddir._locations, {standarddir._Location.data: self.data.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        adblockcommands.__dict__.pop("_qute_refresh_scheduled", None)
        self.hosts = Path(self.data.name) / "blocked-hosts"

    def load(self):
        with patch("qutebrowser.qt.core.QTimer.singleShot") as single_shot:
            ns = runpy.run_path(str(HELPER))
        return ns, single_shot

    def test_missing_or_old_lists_schedule_one_refresh(self):
        _ns, single_shot = self.load()
        single_shot.assert_called_once()
        _ns, single_shot = self.load()
        single_shot.assert_not_called()

        adblockcommands.__dict__.pop("_qute_refresh_scheduled", None)
        self.hosts.write_text("")
        old = time.time() - 8 * 24 * 60 * 60
        os.utime(self.hosts, (old, old))
        _ns, single_shot = self.load()
        single_shot.assert_called_once()

    def test_fresh_lists_do_not_refresh(self):
        self.hosts.write_text("")
        _ns, single_shot = self.load()
        single_shot.assert_not_called()

    def test_refresh_waits_for_blockers_and_respects_disabled_blocking(self):
        ns, _single_shot = self.load()
        refresh = ns["refresh"]
        update = Mock()
        config = Mock()
        with patch.dict(refresh.__globals__, {"qute_config": config}), \
                patch.object(adblockcommands, "adblock_update", update), \
                patch("qutebrowser.components.hostblock.host_blocker", None):
            refresh()
        update.assert_not_called()
        with patch.dict(refresh.__globals__, {"qute_config": config}), \
                patch.object(adblockcommands, "adblock_update", update), \
                patch("qutebrowser.components.hostblock.host_blocker", Mock()):
            config.val.content.blocking.enabled = False
            refresh()
            update.assert_not_called()
            config.val.content.blocking.enabled = True
            refresh()
            update.assert_called_once()


if __name__ == "__main__":
    unittest.main()
