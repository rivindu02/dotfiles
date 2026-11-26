"""Detect UoM's HTTP interception without changing normal HTTPS navigation."""

import time

from qutebrowser.qt.core import QObject, QProcess, QTimer, QUrl
from qutebrowser.qt.network import QNetworkAccessManager, QNetworkRequest
from qutebrowser.qt.widgets import QApplication
from qutebrowser.utils import objreg

# A login tab closed without signing in opens again after this delay, so a
# dismissed tab does not come back on every 30-second check.
REARM_SECONDS = 300


class CampusPortal(QObject):
    """Poll only on campus, and open at most one login tab per portal session."""

    def __init__(self):
        super().__init__(QApplication.instance())
        self.opened = False
        self.opened_at = 0.0
        self.reply = None
        self.network = QNetworkAccessManager(self)
        self.process = QProcess(self)
        self.process.finished.connect(self.wifi_checked)
        self.process_timeout = QTimer(self)
        self.process_timeout.setSingleShot(True)
        self.process_timeout.timeout.connect(self.process.kill)
        self.timer = QTimer(self)
        self.timer.setInterval(30000)
        self.timer.timeout.connect(self.check)
        self.timer.start()
        self.initial = QTimer(self)
        self.initial.setSingleShot(True)
        self.initial.timeout.connect(self.check)
        self.initial.start(3000)

    def browsers(self):
        for win_id in list(objreg.window_registry):
            try:
                browser = objreg.get("tabbed-browser", scope="window", window=win_id)
            except (KeyError, objreg.RegistryUnavailableError):
                continue
            if not browser.is_private:
                yield browser

    def check(self):
        if (self.process.state() != QProcess.ProcessState.NotRunning
                or self.reply is not None or not list(self.browsers())):
            return
        self.process.start("nmcli", ["-t", "-f", "ACTIVE,SSID", "device", "wifi",
                                     "list", "--rescan", "no"])
        self.process_timeout.start(5000)

    def wifi_checked(self, code, _status):
        self.process_timeout.stop()
        output = bytes(self.process.readAllStandardOutput()).decode(errors="replace")
        if code != 0:
            return
        if "yes:UoM_Wireless" not in output.splitlines():
            self.opened = False
            return
        request = QNetworkRequest(QUrl("http://ping.archlinux.org/nm-check.txt"))
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        request.setAttribute(QNetworkRequest.Attribute.CacheLoadControlAttribute,
                             QNetworkRequest.CacheLoadControl.AlwaysNetwork)
        request.setTransferTimeout(5000)
        self.reply = self.network.get(request)
        self.reply.finished.connect(self.probe_finished)

    def probe_finished(self):
        reply, self.reply = self.reply, None
        target = reply.url().resolved(QUrl(bytes(reply.rawHeader(b"Location")).decode(
            "utf-8", errors="replace")))
        # UoM returns HTTP 200 with Location and an HTML redirect, rather than
        # a conventional 302. Accept only its verified HTTPS login endpoint.
        is_portal = (target.scheme() == "https" and target.host() == "wlan.uom.lk"
                     and target.port(443) == 443 and target.path() == "/login.html"
                     and not target.userInfo())
        body = bytes(reply.readAll())
        if is_portal:
            browsers = list(self.browsers())
            existing = next(((browser, tab) for browser in browsers
                             for tab in browser.widgets()
                             if tab.url().host() == "wlan.uom.lk"), None)
            if (self.opened and existing is None
                    and time.monotonic() - self.opened_at > REARM_SECONDS):
                self.opened = False
            if browsers and not self.opened:
                if existing is not None:
                    browser, tab = existing
                    # A restored/background login tab must be visible again
                    # when the campus session expires. Refresh its old form.
                    tab.load_url(target)
                    browser.widget.setCurrentWidget(tab)
                else:
                    try:
                        browser = objreg.get("tabbed-browser", scope="window",
                                             window="last-focused")
                    except (KeyError, objreg.RegistryUnavailableError):
                        browser = browsers[-1]
                    if browser not in browsers:
                        browser = browsers[-1]
                    browser.tabopen(target, background=False, related=False)
                window = browser.window()
                window.raise_()
                window.activateWindow()
                self.opened = True
                self.opened_at = time.monotonic()
        elif (reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) == 200
              and body.strip() == b"NetworkManager is online"):
            # Successful sign-in rearms detection if the session later expires.
            self.opened = False
        reply.deleteLater()

    def stop(self):
        self.timer.stop()
        self.initial.stop()
        self.process_timeout.stop()
        self.process.finished.disconnect(self.wifi_checked)
        self.process.kill()
        if self.reply is not None:
            self.reply.finished.disconnect(self.probe_finished)
            self.reply.abort()
        self.deleteLater()


# Config reloads replace the watcher instead of stacking polling timers.
try:
    previous = objreg.get("campus-portal")
except KeyError:
    pass
else:
    previous.stop()
    objreg.delete("campus-portal")
objreg.register("campus-portal", CampusPortal())
