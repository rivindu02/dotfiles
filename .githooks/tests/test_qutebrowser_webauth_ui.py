"""Exercise actual Qt dialogs/signals with synthetic authenticator requests."""

import os
import json
from pathlib import Path
import runpy
import shutil
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QPA_PLATFORMTHEME"] = ""
from qutebrowser.qt import sip
from qutebrowser.qt.core import QObject, pyqtSignal
from qutebrowser.qt.widgets import QApplication, QLineEdit, QWidget
from qutebrowser.qt.webenginecore import QWebEngineWebAuthUxRequest

ROOT = Path(__file__).resolve().parents[2]
HELPER = ROOT / ".config/qutebrowser/webauth_ui.py"
NS = runpy.run_path(str(HELPER))
APP = QApplication(["qute-webauth-ui-test"])
State = QWebEngineWebAuthUxRequest.WebAuthUxState
Reason = QWebEngineWebAuthUxRequest.PinEntryReason
Error = QWebEngineWebAuthUxRequest.PinEntryError


class Request(QObject):
    stateChanged = pyqtSignal(object)

    def __init__(self, state=State.NotStarted):
        super().__init__()
        self.current = state
        self.cancelled = 0
        self.selected = []
        self.pins = []
        self.retried = 0
        self.names = ["<b>synthetic account</b>", "second account"]
        self.pin_info = SimpleNamespace(reason=Reason.Challenge, error=Error.NoError, minPinLength=4)

    def state(self): return self.current
    def relyingPartyId(self): return "github.com"
    def userNames(self): return self.names
    def pinRequest(self): return self.pin_info
    def requestFailureReason(self):
        return QWebEngineWebAuthUxRequest.RequestFailureReason.Timeout
    def setSelectedAccount(self, name): self.selected.append(name)
    def setPin(self, pin): self.pins.append(pin)
    def retry(self): self.retried += 1
    def advance(self, state):
        self.current = state
        self.stateChanged.emit(state)
    def cancel(self):
        self.cancelled += 1
        self.advance(State.Cancelled)


class Scripts:
    """Minimal stand-in for QWebEngineScriptCollection."""

    def __init__(self):
        self.items = []

    def find(self, name):
        return [script for script in self.items if script.name() == name]

    def insert(self, script):
        self.items.append(script)

    def remove(self, script):
        self.items.remove(script)


class Page(QObject):
    webAuthUxRequested = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.native_scripts = Scripts()

    def scripts(self):
        return self.native_scripts


class View(QWidget):
    def __init__(self):
        super().__init__()
        self.native_page = Page(self)
    def page(self): return self.native_page


class Tab(QObject):
    abort_questions = pyqtSignal()
    def __init__(self):
        super().__init__()
        self._widget = View()
        self.js_calls = []

    def run_js_async(self, code, callback=None, *, world=None):
        self.js_calls.append((code, callback, world))


class WebAuthTests(unittest.TestCase):
    def setUp(self):
        self.parent = QWidget()
        self.addCleanup(self.parent.close)

    def dialog(self, state):
        request = Request(state)
        dialog = NS["WebAuthDialog"](request, self.parent)
        self.addCleanup(dialog.reject)
        return request, dialog

    def test_account_selection_requires_explicit_choice(self):
        request, dialog = self.dialog(State.SelectAccount)
        dialog.submit()
        self.assertEqual(request.selected, [])
        dialog.accounts.setCurrentRow(1)
        dialog.submit()
        self.assertEqual(request.selected, ["second account"])
        self.assertEqual(dialog.accounts.item(0).text(), request.names[0])

    def test_pin_stays_in_native_request_and_is_cleared_from_ui(self):
        request, dialog = self.dialog(State.CollectPin)
        self.assertEqual(dialog.pin.echoMode(), QLineEdit.EchoMode.Password)
        dialog.pin.setText("123")
        dialog.submit()
        self.assertEqual(request.pins, [])
        dialog.pin.setText("synthetic-pin")
        dialog.submit()
        self.assertEqual(request.pins, ["synthetic-pin"])
        self.assertEqual(dialog.pin.text(), "")

    def test_new_pin_requires_confirmation(self):
        request, dialog = self.dialog(State.NotStarted)
        request.pin_info.reason = Reason.Set
        request.advance(State.CollectPin)
        dialog.pin.setText("1234")
        dialog.pin_confirm.setText("5678")
        dialog.submit()
        self.assertEqual(request.pins, [])
        dialog.pin_confirm.setText("1234")
        dialog.submit()
        self.assertEqual(request.pins, ["1234"])
        self.assertEqual(dialog.pin_confirm.text(), "")

    def test_success_closes_without_cancelling_native_request(self):
        request, dialog = self.dialog(State.NotStarted)
        request.advance(State.Completed)
        self.assertIsNone(dialog.request)
        dialog.reject()
        self.assertEqual(request.cancelled, 0)

    def test_user_cancellation_and_request_destruction_close_prompt(self):
        request, dialog = self.dialog(State.NotStarted)
        dialog.reject()
        dialog.reject()
        self.assertEqual(request.cancelled, 1)
        other, other_dialog = self.dialog(State.CollectPin)
        other_dialog.pin.setText("synthetic-secret")
        sip.delete(other)
        self.assertIsNone(other_dialog.request)
        self.assertEqual(other_dialog.pin.text(), "")

    def test_failure_displays_native_reason_and_retries_only_on_click(self):
        request, dialog = self.dialog(State.RequestFailed)
        self.assertIn("Timeout", dialog.explanation.text())
        self.assertEqual(request.retried, 0)
        dialog.submit()
        self.assertEqual(request.retried, 1)

    def test_tab_abort_and_replacement_cancel_original_request(self):
        tab = Tab()
        NS["attach"](tab)
        self.addCleanup(tab._widget.close)
        first, second = Request(), Request()
        tab._widget.page().webAuthUxRequested.emit(first)
        tab._widget.page().webAuthUxRequested.emit(second)
        self.assertEqual(first.cancelled, 1)
        tab.abort_questions.emit()
        self.assertEqual(second.cancelled, 1)
        self.assertIsNone(tab._qute_webauth_ui.dialog)

    def test_reload_replaces_connections_and_cancels_pending_prompt(self):
        tab = Tab()
        self.addCleanup(tab._widget.close)
        NS["attach"](tab)
        request = Request()
        tab._widget.page().webAuthUxRequested.emit(request)
        from qutebrowser.browser.webengine import webenginetab
        original = webenginetab.WebEngineTab._connect_signals._qute_webauth_original
        reloaded = runpy.run_path(str(HELPER))
        reloaded["attach"](tab)
        self.assertEqual(request.cancelled, 1)
        self.assertIs(webenginetab.WebEngineTab._connect_signals._qute_webauth_original, original)
        self.assertEqual(tab._widget.page().receivers(tab._widget.page().webAuthUxRequested), 1)
        self.assertEqual(tab.receivers(tab.abort_questions), 1)

    def test_attach_failure_keeps_native_tab_setup(self):
        calls = []
        connect = NS["connect_signals"]
        with patch.dict(connect.__globals__, {
            "_original": calls.append,
            "attach": lambda _tab: (_ for _ in ()).throw(AttributeError("_widget")),
        }), self.assertLogs("misc", level="ERROR"):
            connect("tab")
        self.assertEqual(calls, ["tab"])

    def test_controller_counts_native_ui_requests_and_last_state(self):
        tab = Tab()
        self.addCleanup(tab._widget.close)
        NS["attach"](tab)
        request = Request()
        tab._widget.page().webAuthUxRequested.emit(request)
        request.advance(State.SelectAccount)
        self.assertEqual(tab._qute_webauth_ui.request_count, 1)
        self.assertEqual(tab._qute_webauth_ui.last_state, "SelectAccount")
        tab.abort_questions.emit()
        self.assertEqual(tab._qute_webauth_ui.last_state, "Cancelled")

    def test_status_reports_only_native_ui_counters(self):
        tab = Tab()
        self.addCleanup(tab._widget.close)
        NS["attach"](tab)
        browser = SimpleNamespace(widget=SimpleNamespace(currentWidget=lambda: tab))
        with patch.object(NS["objreg"], "get", return_value=browser):
            with patch.object(NS["message"], "info") as message:
                NS["webauth_status"](0)
        self.assertIn("native requests=0; last state=none", message.call_args.args[0])

    def test_capability_shim_installed_once_in_main_world_at_document_start(self):
        tab = Tab()
        self.addCleanup(tab._widget.close)
        NS["attach"](tab)
        NS["attach"](tab)
        scripts = tab._widget.page().scripts().find(NS["SHIM_NAME"])
        self.assertEqual(len(scripts), 1)
        script = scripts[0]
        self.assertEqual(script.injectionPoint(),
                         NS["QWebEngineScript"].InjectionPoint.DocumentCreation)
        self.assertEqual(script.worldId(),
                         NS["QWebEngineScript"].ScriptWorldId.MainWorld)
        self.assertFalse(script.runsOnSubFrames())
        self.assertIn("__qutePatched", script.sourceCode())
        ready = tab._widget.page().scripts().find(NS["SHIM_NAME"] + "_ready")
        self.assertEqual(len(ready), 1)
        self.assertEqual(ready[0].injectionPoint(),
                         NS["QWebEngineScript"].InjectionPoint.DocumentReady)
        self.assertEqual(ready[0].sourceCode(), script.sourceCode())

    def test_capability_shim_source_only_allows_listed_hosts(self):
        source = NS["capability_shim_source"]()
        self.assertIn('"github.com"', source)
        self.assertIn("window.location.hostname", source)
        self.assertIn("getClientCapabilities", source)
        for host in NS["CAPABILITY_HOSTS"]:
            self.assertIn(host, source)

    def test_capability_shim_instruments_without_capturing_arguments(self):
        source = NS["capability_shim_source"]()
        self.assertIn("__quteWebauth", source)
        self.assertIn("getCalls", source)
        self.assertIn("createCalls", source)
        self.assertIn("isUserVerifyingPlatformAuthenticatorAvailable", source)
        # Counters only: the wrappers must not retain call arguments.
        self.assertIn("original.apply(this, arguments)", source)
        self.assertNotIn("state.lastArgs", source)

    @unittest.skipUnless(shutil.which("node"), "Node.js not installed")
    def test_usb_hint_preserves_security_parameters_and_caller_options(self):
        harness = r'''
const assert = require("assert");
const id = new Uint8Array([1,2]), challenge = new Uint8Array([3,4]);
const signal = new AbortController().signal;
let received;
const native = Promise.resolve(null);
global.window = {location:{hostname:"github.com"}, PublicKeyCredential:{
  getClientCapabilities:()=>{throw Error("must not be invoked")},
  isUserVerifyingPlatformAuthenticatorAvailable:()=>Promise.resolve(false)
}, navigator:{credentials:{get:function(arg){received=arg;return native}}}};
eval(SOURCE);
const cred = Object.freeze({id,type:"public-key",transports:Object.freeze(["internal","hybrid"])});
const pk = Object.freeze({challenge,rpId:"github.com",userVerification:"required",allowCredentials:Object.freeze([cred])});
const options = Object.freeze({publicKey:pk,signal,mediation:"required"});
assert.strictEqual(window.navigator.credentials.get(options),native);
assert.notStrictEqual(received,options);
assert.strictEqual(received.signal,signal);
assert.strictEqual(received.publicKey.challenge,challenge);
assert.strictEqual(received.publicKey.allowCredentials[0].id,id);
assert.equal(received.publicKey.userVerification,"required");
assert.equal(received.publicKey.rpId,"github.com");
assert.equal(received.mediation,"required");
assert.deepEqual(received.publicKey.allowCredentials[0].transports,["internal","hybrid","usb"]);
assert.deepEqual(cred.transports,["internal","hybrid"]);
for (const transports of [undefined,[],["usb"],["ble"]]) {
  const unchanged={publicKey:{challenge,allowCredentials:[{id,type:"public-key",transports}]}};
  window.navigator.credentials.get(unchanged);
  assert.strictEqual(received,unchanged);
}
assert.equal(window.__quteWebauth.usbHintCalls,1);
'''
        code = "const SOURCE = " + json.dumps(NS["capability_shim_source"]()) + ";\n" + harness
        subprocess.run([shutil.which("node"), "-e", code], check=True, timeout=5,
                       capture_output=True, text=True)

    @unittest.skipUnless(shutil.which("node"), "Node.js not installed")
    def test_credential_outcomes_preserve_native_promise_and_sanitize_errors(self):
        harness = r'''
const assert = require("assert");
const options = {synthetic: true};
const native = Promise.reject(Object.assign(new Error("PRIVATE_MESSAGE"), {name:"NotAllowedError"}));
let calls = 0;
let capsCalls = 0;
global.window = {location:{hostname:"github.com"}, PublicKeyCredential:{
  getClientCapabilities:()=>{capsCalls++;throw Error("Broken native capability API must never be called")},
  isUserVerifyingPlatformAuthenticatorAvailable:()=>Promise.resolve(false)
}, navigator:{credentials:{get:function(arg) {
  assert.strictEqual(this, window.navigator.credentials);
  assert.strictEqual(arg, options); calls++; return native;
}, create:()=>Promise.resolve({privateCredential:"PRIVATE_CREDENTIAL"})}}};
eval(SOURCE);
assert.strictEqual(window.navigator.credentials.get(options), native);
window.navigator.credentials.create();
setTimeout(()=>{
  const state = window.__quteWebauth;
  assert.equal(calls, 1);
  assert.equal(capsCalls, 0);
  assert.equal(state.getResult.status,"rejected");
  assert.equal(state.getResult.errorName,"NotAllowedError");
  assert.equal(state.createResult.status,"resolved");
  assert.equal(state.capabilities.status,"resolved");
  assert.equal(state.capabilities.value.conditionalGet,true);
  assert(!JSON.stringify(state).includes("PRIVATE_"));
},0);
'''
        code = "const SOURCE = " + json.dumps(NS["capability_shim_source"]()) + ";\n" + harness
        subprocess.run([shutil.which("node"), "-e", code], check=True, timeout=5,
                       capture_output=True, text=True)

    def test_waiting_state_offers_bitwarden_unlock(self):
        request, dialog = self.dialog(State.NotStarted)
        self.assertFalse(dialog.unlock_button.isHidden())
        self.assertIn("locked", dialog.explanation.text())
        with patch.object(NS["QProcess"], "startDetached") as start:
            dialog.unlock_button.click()
        start.assert_called_once_with(
            "python3", [str(NS["PASSKEY_MANAGER"]), "unlock-gui"])
        self.assertTrue(NS["PASSKEY_MANAGER"].is_file())
        request.advance(State.FinishTokenCollection)
        self.assertTrue(dialog.unlock_button.isHidden())

    def test_finish_token_collection_points_at_provider_window(self):
        request, dialog = self.dialog(State.NotStarted)
        request.advance(State.FinishTokenCollection)
        text = dialog.explanation.text()
        self.assertIn("rosec", text)
        self.assertNotIn("PIN", text)

    def test_diag_reports_capability_api_state_from_page(self):
        tab = Tab()
        self.addCleanup(tab._widget.close)
        NS["attach"](tab)
        browser = SimpleNamespace(widget=SimpleNamespace(currentWidget=lambda: tab))
        with patch.object(NS["objreg"], "get", return_value=browser):
            with patch.object(NS["message"], "info") as message:
                NS["webauth_diag"](0)
                self.assertEqual(len(tab.js_calls), 1)
                code, callback, world = tab.js_calls[0]
                self.assertIn("getClientCapabilities", code)
                self.assertIn("__quteWebauth", code)
                self.assertIn("getCalls", code)
                self.assertEqual(world, NS["usertypes"].JsWorld.main)
                callback('{"hasGetClientCapabilities": true, "workaroundActive": true}')
                self.assertIn("workaroundActive", message.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
