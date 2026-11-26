# Bitwarden passkey feasibility — 2026-11-19

## Follow-up: external authenticator route

The user selected GitHub for acceptance. A separate option has now been found:
[rosec documents Bitwarden-backed virtual FIDO2 authentication](https://jmylchreest.github.io/rosec/fido2-passkeys).
This uses the browser's normal authenticator transport rather than a native
Qt injection hook or page shim. The [prepared integration](passkeys/README.md)
runs it on a separate D-Bus session and avoids desktop keyring replacement.
Twenty-one launcher/diagnostic tests pass and generated user-unit syntax validates. The user
has installed rosec, Bitwarden provider, and UHID broker packages at 0.0.40-1.
The actual CLI and existing private config pass the corrected capability check:
`config show --show-defaults` includes FIDO2, whereas `config get` has a restricted
key list and rejects that setting. The user enabled both services, then the
provider-add command rejected the documented `bitwarden` alias. The launcher
now uses `bitwarden-pm`, verified against the installed plugin policy, and
recognizes that kind on subsequent setup runs. Later logs confirm successful
Bitwarden authentication and creation of the virtual authenticator; sysfs lists
`rosec virtual authenticator` at hidraw3. GitHub still waits for browser input.
Inspection found no `webAuthUxRequested` handler in installed qutebrowser 3.7;
the new `webauth_ui.py` supplies the missing native interaction UI. Ten Qt
dialog/signal tests pass, and the full config reloads twice successfully.
Actual HID exchanges, assertions, and GitHub login remain unverified; this
change addresses a missing browser component without claiming it explains
every possible failure at this stage.
The user reports no visible change after reloading. Added `manage.py diagnose`
for public metadata count and bounded CTAP2 getInfo, and `:webauth-status` for
native interaction-UI counters. Host output is pending; restricted-runner
device/bus failures cannot establish that the host has the same failure.

A second upstream blocker explains the silence before the dialog stage:
`PublicKeyCredential.getClientCapabilities()` never settles on secure origins
(qutebrowser issue 8930, upstream QTBUG-149575). GitHub awaits that promise
before calling `navigator.credentials.get()`, so no request reaches the
authenticator and no interaction UI is shown. `webauth_ui.py` now injects a
document-start main-world workaround for an explicit `github.com` allowlist that
supplies the report the broken promise should have produced, plus a
`:webauth-diag` probe. That probe also records, without capturing arguments,
whether the page reached `credentials.get()`/`create()` and what
`isUVPAA()` returned, so a stalled login can be localised to the page flow
versus Qt's dialog/authenticator layer. The workaround does not patch
`get()`/`create()` semantics, weaken TLS, or override authenticator flags;
QtWebEngineCore was confirmed to contain Chromium's FIDO HID and dialog
controllers, and Chromium's FIDO HID path filters devices by report descriptor,
not the `ID_SECURITY_TOKEN`/`uaccess` tags that rosec's udev rule clears, so the
transport below the page layer is present. Fifteen Qt UI tests pass and the
full `.githooks/check-qutebrowser` run is green. The GitHub login itself remains
unverified, so this is a candidate integration, not completion of the original
definition of done. Earlier findings below describe the initial investigation
and do not rule out this external-authenticator option.

The deferred task is [BITWARDEN-PASSKEY-TODO.md](BITWARDEN-PASSKEY-TODO.md).
A repository search found no other qutebrowser TODO document or actionable
TODO/FIXME in the local helpers. **The passkey task is not complete.** Phase 0
has established limitations of the native route; it has not demonstrated a
working custom provider. Existing password filling remains the available path.

## Installed versions

| Component | Observed version | Evidence |
| --- | --- | --- |
| qutebrowser | 3.7.0 | `qutebrowser.__version__` |
| Qt / PyQt | 6.12.0 / 6.12.0 | `QT_VERSION_STR` / `PYQT_VERSION_STR` |
| QtWebEngine runtime | 6.11.3 | `qWebEngineVersion()` |
| Chromium runtime | 140.0.7339.264 | `qWebEngineChromiumVersion()` |
| Bitwarden CLI | 2026.9.0 | Installed package metadata and isolated `bw --version` |
| Candidate internal SDK source | Workspace version 4.0.0 on upstream `main` | [Workspace manifest](https://github.com/bitwarden/sdk-internal/blob/main/Cargo.toml); inspected, not installed or tested |

The Qt package version does not establish the WebEngine runtime version.
Upstream `main` links are moving references, not pinned dependencies.

## Provider and credential findings

1. The installed `QWebEngineWebAuthUxRequest` exposes `cancel`, `retry`,
   `setPin`, and `setSelectedAccount`. It exposes neither the challenge nor an
   assertion-return method. The installed header
   `/usr/include/qt6/QtWebEngineCore/qwebenginewebauthuxrequest.h` and PyQt
   method inspection agree with [Qt's public API documentation](https://doc.qt.io/qt-6/qwebenginewebauthuxrequest.html).
   This is authenticator interaction UI, not a software-provider interface.
   No native provider hook was found in the installed Python page API.
2. `bw --help` has no passkey assertion/signing command. Vault `get`/`list`
   operations and `serve` do not supply a WebAuthn provider. The official
   [CLI documentation](https://bitwarden.com/help/cli/) documents vault
   operations, not a signing integration for this browser.
3. Bitwarden does have internal FIDO code: [the FIDO module](https://github.com/bitwarden/sdk-internal/blob/main/crates/bitwarden-fido/src/lib.rs)
   exports `Fido2Authenticator`, `GetAssertionRequest`, and assertion result
   types. Its conversion code reads base64url PKCS#8 key bytes, RP ID, credential
   ID (UUID or `b64.` encoding), optional user handle, and a counter. This source
   evidence does not prove that an installed CLI response contains a usable
   credential or that an external application can use the API successfully.
4. The installed CLI bundle includes `Fido2CredentialView`,
   `Fido2CredentialExport`, and `CipherView.fromSdkCipherView`; the last calls
   `decrypt_fido2_credentials` and `decrypt_fido2_private_key`. This suggests a
   local credential adapter may be possible. It is **source inspection only**:
   no synthetic vault round trip, private-key load, signature verification,
   backup-flag policy, or conflict-safe counter update was demonstrated.
5. The [SDK README](https://github.com/bitwarden/sdk-internal/blob/main/README.md)
   states that the password-manager interface is unsupported for external use
   and unstable. The [FIDO manifest](https://github.com/bitwarden/sdk-internal/blob/main/crates/bitwarden-fido/Cargo.toml)
   declares `GPL-3.0-only OR LicenseRef-Bitwarden-SDK`. The repository
   [license](https://github.com/bitwarden/sdk-internal/blob/main/LICENSE)
   distinguishes the default dual-license code from `bitwarden_license`
   directories. Reuse needs a pinned revision, dependency/license review, and
   ongoing adaptation. No Bitwarden source has been copied into this repo.

## Architecture decision

The native Qt provider options cannot be implemented through the installed
public API. Selecting an account or entering a PIN cannot inject a Bitwarden
credential into Chromium's authenticator request.

The document-start shim remains a research option. No prototype has yet proved
browser-owned document identity, secure-context/certificate checks, navigation
cancellation, required user verification, or correct credential response
behavior. A successful signature in isolation would not establish those
properties. No bridge, remote-debugging endpoint, virtual authenticator, or
passkey capability override has been enabled.

**Decision:** Leave production integration absent until the plan's Phase 0
exit criteria pass. Prefer an upstream Qt provider API if one becomes
available; otherwise first prove the custom bridge against a synthetic local
relying party. This is a constraint on the current native approach, not proof
that a custom implementation is impossible.

## Checks performed

`python .githooks/check-qutebrowser`:

| Suites | Result |
| --- | --- |
| Webapps, command Enter, private tabs, browser tools, Bitwarden cancellation and security | Passed: 29 tests across six suites |
| Bitwarden DOM fill, YouTube ad skip, dark mode, PDF viewer | Could not run: Chromium terminated at `sandbox_host_linux.cc:41`, `Operation not permitted` |

An isolated rerun with `QTWEBENGINE_DISABLE_SANDBOX=1` hit the same outer
environment restriction. It did not establish browser behavior. No production
configuration was changed to disable sandboxing. Rerun the normal check command
on the desktop before considering the browser suites verified.

Follow-up testing on 2026-11-19 reproduced the same result: all 29 tests in
the six non-rendering suites passed, and all four browser suites terminated
before executing their tests. Supplemental checks in temporary profiles passed:

- The existing `test_reload_and_viewer_csp` assertions, invoked without creating
  a WebEngine page: installed PDF.js startup hash, worker polyfill prefix,
  helper reload, and CSP restrictions.
- Full `config.py` loading and two successive reloads.
- The real `_js_log_to_ui` handler suppresses the specified viewer notification,
  retains unrelated viewer errors and userscript alerts, and the exclusion
  mapping does not match an ordinary website source. Ordinary website console
  errors follow qutebrowser's existing log-level policy.
- Viewer local-resource access remains enabled while ordinary local HTML
  remains restricted.
- The actual math polyfill, with the native implementation removed in a Node
  process, passed 131 cases checked against Python exact rational sums, plus
  signed-zero, infinity, invalid-iterator cleanup, reload, and native-method
  preservation checks. This verifies the algorithm separately; it does not
  establish PDF rendering or browser integration.

No functional configuration changes were needed for these checks. Passkey
login cannot be exercised yet because no provider has been implemented.

CLI version/help checks ran with a temporary `BITWARDENCLI_APPDATA_DIR` and
without inherited `BW_*` variables. The normal CLI initially attempted to
create its settings lock in a read-only directory, so subsequent probes used
that isolated directory. No vault was unlocked, synced, read, exported, or
modified, and no browser profile was used by these checks.

## Remaining prerequisites

- GitHub is now the selected target; record its actual request requirements
  and verify them against the installed provider, including required UV.
- Create a synthetic test fixture/account and prove the CLI/SDK credential
  path without using production vault data.
- Verify an assertion independently, including altered challenge/origin/RP
  negative cases, and establish user-verification and credential-state policy.
- Prove trusted document binding and request lifecycle in a browser-capable
  environment before implementing an opt-in adapter.
- Complete the plan's security matrix and independent review before rollout.

Until these are proven, `,b` can open the page in Brave, where a separately
installed Bitwarden extension provides Bitwarden's documented
[browser passkey workflow](https://bitwarden.com/help/storing-passkeys/).
This does not transfer the qutebrowser session or satisfy the in-qutebrowser
objective; extension installation and a real login were not tested here.
