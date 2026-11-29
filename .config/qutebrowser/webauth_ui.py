"""Repair QtWebEngine's WebAuthn capability report and show native requests.

QtWebEngine's ``PublicKeyCredential.getClientCapabilities()`` never settles on
secure origins (qutebrowser issue 8930, QTBUG-149575). Sites that await it -
including GitHub's passkey sign-in - stall before calling
``navigator.credentials.get()``, so no request ever reaches the authenticator.
This module injects a document-start workaround for an explicit host allowlist
and connects the native interaction UI that qutebrowser 3.7 leaves unhandled.

The script also adds a USB transport hint to GitHub's internal/hybrid-only
credential descriptors, so Qt can discover the same Bitwarden key via rosec.
Credential creation and assertions,
origin and TLS checks, user-presence/user-verification flags, and every secret
stay with QtWebEngine and the security-key provider.
"""

import collections
import json
from pathlib import Path

from qutebrowser.browser.webengine import webenginetab
from qutebrowser.api import cmdutils, message
from qutebrowser.misc import objects
from qutebrowser.qt import sip
from qutebrowser.qt.core import QObject, QProcess, Qt
from qutebrowser.qt.webenginecore import QWebEngineScript
from qutebrowser.qt.widgets import (
    QDialog, QLabel, QLineEdit, QListWidget, QPushButton, QVBoxLayout,
)
from qutebrowser.utils import log, objreg, usertypes

# Same helper as the :passkey-unlock alias in config.py.
PASSKEY_MANAGER = Path(__file__).resolve().parent / "passkeys" / "manage.py"

# Origins where the capability workaround runs. The upstream bug affects every
# secure origin, but this list is kept explicit so the change stays reviewable.
# Add a host only after testing that site's passkey flow.
CAPABILITY_HOSTS = ("github.com",)
SHIM_NAME = "_qute_webauthn_capabilities"

# Values a working Chromium reports on a host whose only authenticator is an
# external security key: no platform authenticator, but the hybrid transport is
# present, so passkeyPlatformAuthenticator is true. These are exactly the
# answers the broken promise should have produced; they do not add capabilities.
_SHIM_TEMPLATE = r"""
(function () {
  "use strict";
  var hosts = __HOSTS__;
  var host = window.location.hostname;
  var allowed = hosts.some(function (name) {
    return host === name || host.slice(-(name.length + 1)) === "." + name;
  });
  if (!allowed) { return; }
  var PKC = window.PublicKeyCredential;
  if (!PKC || typeof PKC.getClientCapabilities !== "function") { return; }
  if (PKC.getClientCapabilities.__qutePatched) { return; }

  // Diagnostic counts and settlement status only. No challenges, credential
  // IDs, arguments, returned credentials, or error messages are recorded.
  var state = window.__quteWebauth = window.__quteWebauth || {
    capabilities: { status: "unstarted" },
    isUVPAA: { status: "unstarted" },
    getCalls: 0,
    createCalls: 0,
    getResult: { status: "unstarted" },
    createResult: { status: "unstarted" },
    usbHintCalls: 0,
    lastError: null
  };

  var fallback = {
    conditionalCreate: false,
    conditionalGet: true,
    hybridTransport: true,
    passkeyPlatformAuthenticator: true,
    userVerifyingPlatformAuthenticator: false,
    relatedOrigins: false,
    signalAllAcceptedCredentials: true,
    signalCurrentUserDetails: true,
    signalUnknownCredential: true
  };
  var patched = function () {
    // Do not call the broken native API, even behind a timeout. On Qt 6.11
    // it also breaks the frame's authenticator connection: a subsequent
    // credentials.get() immediately rejects with NotSupportedError.
    return Promise.resolve(Object.assign({}, fallback));
  };
  patched.__qutePatched = true;
  PKC.getClientCapabilities = patched;

  // Probe the capability report the page will actually see.
  try {
    var capsStarted = Date.now();
    Promise.resolve(patched.call(PKC)).then(function (value) {
      state.capabilities = {
        status: "resolved", ms: Date.now() - capsStarted, value: value
      };
    }).catch(function (error) {
      state.capabilities = {
        status: "rejected", ms: Date.now() - capsStarted, error: String(error)
      };
    });
  } catch (error) {
    state.capabilities = { status: "threw", error: String(error) };
  }

  try {
    if (typeof PKC.isUserVerifyingPlatformAuthenticatorAvailable === "function") {
      Promise.resolve(PKC.isUserVerifyingPlatformAuthenticatorAvailable())
        .then(function (value) {
          state.isUVPAA = { status: "resolved", value: !!value };
        }).catch(function (error) {
          state.isUVPAA = { status: "rejected", error: String(error) };
        });
    }
  } catch (error) {
    state.isUVPAA = { status: "threw", error: String(error) };
  }

  // Record credential operation outcomes and return the original promise.
  // The get wrapper also adapts transport hints for the external provider.
  try {
    var container = window.navigator && window.navigator.credentials;
    if (container) {
      ["get", "create"].forEach(function (name) {
        var original = container[name];
        if (typeof original !== "function" || original.__quteWrapped) { return; }
        var wrapped = function (options) {
          if (name === "get") { state.getCalls += 1; }
          else { state.createCalls += 1; }
          var key = name + "Result";
          var started = Date.now();
          var result = { status: "pending" };
          state[key] = result;
          function failed(error) {
            var names = ["AbortError", "NotAllowedError", "NotSupportedError",
              "SecurityError", "TypeError", "InvalidStateError", "UnknownError",
              "OperationError", "NotReadableError"];
            result.status = "rejected";
            result.ms = Date.now() - started;
            result.errorName = error && names.indexOf(error.name) !== -1 ? error.name : "Error";
          }
          var promise;
          try {
            var callArgs = arguments;
            // Bitwarden passkeys registered through an extension are marked
            // internal/hybrid by GitHub. rosec serves the same credential via
            // USB HID. Add that routing hint without changing credential IDs,
            // challenges, RP IDs, verification, or the caller's option objects.
            if (name === "get" && options && options.publicKey &&
                Array.isArray(options.publicKey.allowCredentials)) {
              var changed = false;
              var allow = options.publicKey.allowCredentials.map(function (cred) {
                var transports = cred.transports;
                if (Array.isArray(transports) && transports.length &&
                    transports.every(function (t) { return t === "internal" || t === "hybrid"; })) {
                  changed = true;
                  return Object.assign({}, cred, { transports: transports.concat(["usb"]) });
                }
                return cred;
              });
              if (changed) {
                state.usbHintCalls += 1;
                callArgs = Array.prototype.slice.call(arguments);
                callArgs[0] = Object.assign({}, options, {
                  publicKey: Object.assign({}, options.publicKey, { allowCredentials: allow })
                });
              }
            }
            promise = callArgs === arguments ? original.apply(this, arguments) : original.apply(this, callArgs);
          } catch (error) {
            failed(error);
            throw error;
          }
          // Observe settlement without replacing the original promise or
          // retaining a credential, assertion, options, or error message.
          promise.then(function () {
            result.status = "resolved";
            result.ms = Date.now() - started;
          }, failed);
          return promise;
        };
        wrapped.__quteWrapped = true;
        try { Object.defineProperty(wrapped, "name", { value: name }); } catch (e) {}
        try {
          container[name] = wrapped;
        } catch (error) {
          state.lastError = "wrap " + name + ": " + String(error);
        }
      });
    }
  } catch (error) {
    state.lastError = String(error);
  }
})();
"""


def capability_shim_source():
    """Return the document-start JavaScript that settles the capability report."""
    return _SHIM_TEMPLATE.replace("__HOSTS__", json.dumps(list(CAPABILITY_HOSTS)))


def install_capability_shim(page):
    """Install or refresh the capability workaround on one page, idempotently."""
    scripts = page.scripts()
    # A redirected document was observed without the document-start script's
    # state despite the script remaining installed. Retry idempotently at ready.
    for name, point in (
        (SHIM_NAME, QWebEngineScript.InjectionPoint.DocumentCreation),
        (SHIM_NAME + "_ready", QWebEngineScript.InjectionPoint.DocumentReady),
    ):
        for existing in scripts.find(name):
            scripts.remove(existing)
        script = QWebEngineScript()
        script.setName(name)
        script.setInjectionPoint(point)
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        script.setRunsOnSubFrames(False)
        script.setSourceCode(capability_shim_source())
        scripts.insert(script)


class WebAuthDialog(QDialog):
    def __init__(self, request, parent, on_state=None):
        super().__init__(parent)
        self.request = request
        self.on_state = on_state
        self.setWindowTitle("Passkey / security key")
        self.setWindowModality(Qt.WindowModality.WindowModal)
        layout = QVBoxLayout(self)
        self.site = QLabel("Relying party: " + request.relyingPartyId())
        self.site.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.site)
        self.explanation = QLabel()
        self.explanation.setTextFormat(Qt.TextFormat.PlainText)
        self.explanation.setWordWrap(True)
        layout.addWidget(self.explanation)
        self.accounts = QListWidget()
        layout.addWidget(self.accounts)
        self.pin = QLineEdit()
        self.pin.setEchoMode(QLineEdit.EchoMode.Password)
        self.pin.setPlaceholderText("Security-key PIN (not your Bitwarden master password)")
        layout.addWidget(self.pin)
        self.pin_confirm = QLineEdit()
        self.pin_confirm.setEchoMode(QLineEdit.EchoMode.Password)
        self.pin_confirm.setPlaceholderText("Confirm new security-key PIN")
        layout.addWidget(self.pin_confirm)
        self.continue_button = QPushButton("Continue")
        self.continue_button.clicked.connect(self.submit)
        layout.addWidget(self.continue_button)
        # rosec answers nothing while Bitwarden is locked, and it re-locks after
        # a failed background sync, so the waiting state offers a direct unlock.
        self.unlock_button = QPushButton("Unlock Bitwarden")
        self.unlock_button.clicked.connect(self.unlock_provider)
        layout.addWidget(self.unlock_button)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        layout.addWidget(cancel)
        self.accounts.itemDoubleClicked.connect(lambda _item: self.submit())
        self.pin.returnPressed.connect(self.submit)
        self.pin_confirm.returnPressed.connect(self.submit)
        request.stateChanged.connect(self.update_state)
        request.destroyed.connect(self.request_destroyed)
        self.update_state()

    def update_state(self, _state=None):
        if self.request is None:
            return
        state = self.request.state().name
        if self.on_state is not None:
            self.on_state(state)
        if state in ("Completed", "Cancelled"):
            self.finish(state == "Completed")
            return
        self.accounts.hide()
        self.pin.hide()
        self.pin_confirm.hide()
        self.pin.clear()
        self.pin_confirm.clear()
        self.continue_button.hide()
        self.continue_button.setText("Continue")
        self.unlock_button.hide()
        if state == "SelectAccount":
            self.accounts.clear()
            self.accounts.addItems(self.request.userNames())
            self.accounts.show()
            self.continue_button.show()
            self.explanation.setText("Select an account to continue with this security key.")
        elif state == "CollectPin":
            info = self.request.pinRequest()
            reason = info.reason.name
            wording = "Enter the security key's PIN."
            if reason in ("Set", "Change"):
                wording = "Choose a new security-key PIN."
                self.pin_confirm.show()
            if info.error.name != "NoError":
                wording += "\nPrevious PIN request: " + info.error.name
            wording += f"\nMinimum PIN length: {info.minPinLength}."
            self.explanation.setText(wording)
            self.pin.show()
            self.pin.setFocus()
            self.continue_button.show()
        elif state == "FinishTokenCollection":
            self.explanation.setText(
                "Approve this request in the security-key provider's window "
                "(rosec), or touch your security key.\n"
                "This dialog closes by itself when the browser finishes."
            )
        elif state == "RequestFailed":
            reason = self.request.requestFailureReason().name
            self.explanation.setText("The authenticator request failed: " + reason)
            self.continue_button.setText("Retry")
            self.continue_button.show()
        else:
            self.explanation.setText(
                "Waiting for the security-key provider to respond.\n"
                "If rosec displays an approval window, complete it there.\n"
                "If nothing happens, Bitwarden is probably locked: unlock it, "
                "then cancel and sign in with the passkey again.\n"
                "You can cancel this request at any time."
            )
            self.unlock_button.show()

    def unlock_provider(self):
        QProcess.startDetached("python3", [str(PASSKEY_MANAGER), "unlock-gui"])

    def submit(self):
        request = self.request
        if request is None:
            return
        state = request.state().name
        if state == "SelectAccount":
            row = self.accounts.currentRow()
            accounts = request.userNames()
            if 0 <= row < len(accounts):
                request.setSelectedAccount(accounts[row])
        elif state == "CollectPin":
            info = request.pinRequest()
            pin = self.pin.text()
            if len(pin) < max(1, info.minPinLength):
                self.explanation.setText("Enter a PIN meeting the security key's minimum length.")
                return
            if info.reason.name in ("Set", "Change") and pin != self.pin_confirm.text():
                self.explanation.setText("The new PIN entries do not match.")
                return
            self.pin.clear()
            self.pin_confirm.clear()
            # The PIN goes only to Qt's native authenticator request, never
            # to page JavaScript, command strings, logs, or this config file.
            request.setPin(pin)
        elif state == "RequestFailed":
            request.retry()

    def finish(self, success=False):
        request, self.request = self.request, None
        self.pin.clear()
        self.pin_confirm.clear()
        if request is not None and not sip.isdeleted(request):
            request.stateChanged.disconnect(self.update_state)
            request.destroyed.disconnect(self.request_destroyed)
        self.done(QDialog.DialogCode.Accepted if success else QDialog.DialogCode.Rejected)

    def reject(self):
        request = self.request
        if request is not None and not sip.isdeleted(request):
            request.cancel()
        if self.request is not None:
            self.finish()

    def request_destroyed(self, _object=None):
        self.request = None
        self.finish()


class WebAuthController(QObject):
    def __init__(self, tab):
        super().__init__(tab)
        self.tab = tab
        self.page = tab._widget.page()
        self.dialog = None
        self.request_count = 0
        self.last_state = "none"
        self.state_history = collections.deque(maxlen=8)
        self.page.webAuthUxRequested.connect(self.requested)
        self.tab.abort_questions.connect(self.cancel)

    def requested(self, request):
        self.cancel()
        self.request_count += 1
        dialog = WebAuthDialog(request, self.tab._widget, on_state=self.record_state)
        self.dialog = dialog

        def finished(_code):
            if self.dialog is dialog:
                self.dialog = None
            dialog.deleteLater()

        dialog.finished.connect(finished)
        if dialog.request is not None:
            dialog.show()
            dialog.raise_()
        else:
            finished(0)

    def record_state(self, state):
        self.last_state = state
        self.state_history.append(state)

    def cancel(self):
        if self.dialog is not None:
            self.dialog.reject()

    def uninstall(self):
        self.cancel()
        self.page.webAuthUxRequested.disconnect(self.requested)
        self.tab.abort_questions.disconnect(self.cancel)
        self.deleteLater()


def attach(tab):
    previous = getattr(tab, "_qute_webauth_ui", None)
    if previous is not None:
        previous.uninstall()
    install_capability_shim(tab._widget.page())
    tab._qute_webauth_ui = WebAuthController(tab)


# qutebrowser 3.7 has no connection for webAuthUxRequested. Attach after its
# native tab setup. Keep the upstream method across :config-source reloads.
_original = getattr(webenginetab.WebEngineTab._connect_signals,
                    "_qute_webauth_original", webenginetab.WebEngineTab._connect_signals)


def connect_signals(tab):
    _original(tab)
    # This relies on private tab internals. If an upgrade changes them, keep
    # new tabs usable; :webauth-status then reports the missing handler.
    try:
        attach(tab)
    except Exception:
        log.misc.exception("WebAuthn UI could not attach to a tab")


connect_signals._qute_webauth_original = _original
webenginetab.WebEngineTab._connect_signals = connect_signals

objects.commands.pop("webauth-status", None)
objects.commands.pop("webauth-diag", None)


@cmdutils.register(name="webauth-status")
@cmdutils.argument("win_id", value=cmdutils.Value.win_id)
def webauth_status(win_id: int):
    """Show whether this tab received a native WebAuthn interaction request."""
    browser = objreg.get("tabbed-browser", scope="window", window=win_id)
    tab = browser.widget.currentWidget()
    controller = getattr(tab, "_qute_webauth_ui", None)
    if controller is None:
        message.error("WebAuthn: this tab has no interaction handler; run :config-source.")
        return
    states = ",".join(controller.state_history) or "none"
    message.info(
        f"WebAuthn UI attached; native requests={controller.request_count}; "
        f"last state={controller.last_state}; states={states}; "
        f"capability workaround for {', '.join(CAPABILITY_HOSTS)}. "
        "This counts UI requests, not completed logins."
    )


@cmdutils.register(name="webauth-diag")
@cmdutils.argument("win_id", value=cmdutils.Value.win_id)
def webauth_diag(win_id: int):
    """Report this tab's WebAuthn capability API and workaround state."""
    browser = objreg.get("tabbed-browser", scope="window", window=win_id)
    tab = browser.widget.currentWidget()
    code = (
        "(function () {"
        " var p = window.PublicKeyCredential;"
        " var s = window.__quteWebauth || null;"
        " return JSON.stringify({"
        "  hasPublicKeyCredential: !!p,"
        "  hasGetClientCapabilities: !!(p && p.getClientCapabilities),"
        "  workaroundActive: !!(p && p.getClientCapabilities"
        "    && p.getClientCapabilities.__qutePatched),"
        "  instrumentation: s ? {"
        "    capabilities: s.capabilities, isUVPAA: s.isUVPAA,"
        "    getCalls: s.getCalls, createCalls: s.createCalls,"
        "    getResult: s.getResult, createResult: s.createResult,"
        "    usbHintCalls: s.usbHintCalls,"
        "    lastError: s.lastError} : null});"
        "})()"
    )

    def report(output):
        if output is None:
            message.error("WebAuthn capability check: no result (is the page loaded?).")
        else:
            message.info(
                "WebAuthn capability check: " + str(output)
                + " (see :messages for the full report)"
            )

    tab.run_js_async(code, callback=report, world=usertypes.JsWorld.main)


for window in list(objreg.window_registry):
    try:
        browser = objreg.get("tabbed-browser", scope="window", window=window)
    except (KeyError, objreg.RegistryUnavailableError):
        continue
    for tab in browser.widgets():
        if isinstance(tab, webenginetab.WebEngineTab):
            attach(tab)
            tab.run_js_async(capability_shim_source(), world=usertypes.JsWorld.main)
