"""Exercise portal responses through real Qt networking, without campus access."""

import os
from pathlib import Path
import runpy
from http.server import BaseHTTPRequestHandler, HTTPServer
import threading
import time
import unittest
from unittest.mock import Mock

os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QPA_PLATFORMTHEME="",
                  QT_STYLE_OVERRIDE="Fusion")
from qutebrowser.qt.core import QUrl
from qutebrowser.qt.network import QNetworkRequest
from qutebrowser.qt.widgets import QApplication
from qutebrowser.utils import objreg

APP = QApplication([])
ROOT = Path(__file__).resolve().parents[2]
MODULE = runpy.run_path(str(ROOT / ".config/qutebrowser/captive_portal.py"))
WATCHER = objreg.get("campus-portal")
WATCHER.timer.stop()
WATCHER.initial.stop()


class Handler(BaseHTTPRequestHandler):
    location = ""
    body = b""

    def do_GET(self):
        self.send_response(200)
        if self.location:
            self.send_header("Location", self.location)
        self.end_headers()
        self.wfile.write(self.body)

    def log_message(self, *_args):
        pass


class PortalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        WATCHER.stop()

    def setUp(self):
        WATCHER.opened = False
        self.browser = Mock()
        self.browser.widgets.return_value = []
        WATCHER.browsers = lambda: iter([self.browser])

    def probe(self, location="", body=b""):
        Handler.location, Handler.body = location, body
        url = QUrl(f"http://127.0.0.1:{self.server.server_port}/")
        request = QNetworkRequest(url)
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        WATCHER.reply = WATCHER.network.get(request)
        WATCHER.reply.finished.connect(WATCHER.probe_finished)
        deadline = time.monotonic() + 3
        while WATCHER.reply is not None and time.monotonic() < deadline:
            APP.processEvents()
            time.sleep(.005)
        self.assertIsNone(WATCHER.reply, "Qt request failed to finish")

    def test_campus_http_200_location_opens_once_and_rearms_after_login(self):
        target = "https://wlan.uom.lk/login.html?redirect=ping.archlinux.org/"
        self.probe(target)
        self.assertEqual(self.browser.tabopen.call_args.args[0].toString(), target)
        self.probe(target)
        self.browser.tabopen.assert_called_once()
        self.probe(body=b"NetworkManager is online\n")
        self.probe(target)
        self.assertEqual(self.browser.tabopen.call_count, 2)

    def test_untrusted_and_insecure_targets_do_not_open(self):
        for target in ["http://wlan.uom.lk/login.html",
                       "https://wlan.uom.lk.evil.test/login.html",
                       "https://wlan.uom.lk:444/login.html",
                       "https://user@wlan.uom.lk/login.html",
                       "https://wlan.uom.lk/other", ""]:
            with self.subTest(target=target):
                self.probe(target)
        self.browser.tabopen.assert_not_called()

    def test_existing_background_login_tab_is_refreshed_and_focused_once(self):
        tab = Mock()
        tab.url.return_value = QUrl("https://wlan.uom.lk/login.html")
        self.browser.widgets.return_value = [tab]
        self.probe("https://wlan.uom.lk/login.html")
        self.browser.tabopen.assert_not_called()
        self.browser.widget.setCurrentWidget.assert_called_once_with(tab)
        tab.load_url.assert_called_once()
        self.browser.window.return_value.activateWindow.assert_called_once()
        self.probe("https://wlan.uom.lk/login.html")
        tab.load_url.assert_called_once()

    def test_closed_login_tab_rearms_only_after_delay(self):
        target = "https://wlan.uom.lk/login.html"
        self.probe(target)
        self.probe(target)
        self.browser.tabopen.assert_called_once()
        WATCHER.opened_at -= MODULE["REARM_SECONDS"] + 1
        self.probe(target)
        self.assertEqual(self.browser.tabopen.call_count, 2)

    def test_open_login_tab_does_not_rearm_after_delay(self):
        tab = Mock()
        tab.url.return_value = QUrl("https://wlan.uom.lk/login.html")
        self.browser.widgets.return_value = [tab]
        self.probe("https://wlan.uom.lk/login.html")
        WATCHER.opened_at -= MODULE["REARM_SECONDS"] + 1
        self.probe("https://wlan.uom.lk/login.html")
        tab.load_url.assert_called_once()

    def test_no_normal_window_does_not_open(self):
        WATCHER.browsers = lambda: iter([])
        self.probe("https://wlan.uom.lk/login.html")
        self.browser.tabopen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
