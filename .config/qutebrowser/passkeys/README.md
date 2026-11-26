# Bitwarden passkeys in qutebrowser

This is a **prepared, experimental integration**, not a verified working login.
The 24 launcher/diagnostic checks pass, including a real configuration parse with installed
rosec 0.0.40 (32403d8). The user authenticated Bitwarden; logs confirm vault
unlock and virtual-authenticator creation, and sysfs lists the rosec HID device.
Direct HID and desktop service access are restricted in this runner, and
GitHub acceptance remains open.

Host audit on 2026-11-20 confirmed that the service responds and `/dev/hidraw3`
answers CTAP2 `getInfo`. An isolated Qt request also reached that device.
However, Bitwarden was **locked**, while the metadata search still returned
10 cached passkey entries. Cached entries do not mean the authenticator can
use them. The authenticator index excludes locked providers and does not open
an unlock prompt automatically. After `:config-source`, run `:passkey-unlock`
and complete rosec's native dialog before retrying GitHub. Screen lock and
the 15-minute idle timeout lock this separate provider again.

During the host audit, the graphical unlock succeeded, but a subsequent
Bitwarden sync timed out and rosec recreated its WASM plugin. The provider
then reported locked again. Public `/alive` checks succeeded over direct
IPv4, so a persistent host-wide connectivity failure was not reproduced.
An unlock followed by another immediate lock needs provider investigation;
changing the JavaScript shim or the Qt dialog does not repair that failure.

The matching rosec source also defines `NoCredentials` as `0x2b`, whereas
CTAP assigns `0x2b` to `UNSUPPORTED_OPTION` and `0x2e` to `NO_CREDENTIALS`.
The synthetic request for a nonexistent localhost credential reproduced
Chromium's error code 43. This is an upstream protocol defect on the no-match
path; it does not establish why a real GitHub credential failed to match.

The installed qutebrowser 3.7 does not connect Qt's `webAuthUxRequested` signal.
`../webauth_ui.py` now adds native account/PIN/failure dialogs for existing and
future tabs. Run `:config-source` to load it, then retry the request. This only
implements [Qt's authenticator interaction UI](https://doc.qt.io/qt-6/qwebenginewebauthuxrequest.html);
assertions, origin checks, and authenticator flags remain with Qt and rosec.
The browser's "partial passkey support" warning is not evidence that Bitwarden
authentication failed.

A second, upstream defect blocks GitHub before any dialog can appear:
`PublicKeyCredential.getClientCapabilities()` never settles on a secure origin
(qutebrowser issue 8930, upstream QTBUG-149575). GitHub awaits that promise
before calling `navigator.credentials.get()`, so no request ever reaches the
authenticator and no interaction UI is shown. For an explicit host allowlist
(currently only `github.com`), `webauth_ui.py` injects a document-start script
in the main world that directly supplies a compatibility capability report.
It never calls the native capability API: a real Qt 6.11 reproduction showed
that invoking it also makes a subsequent `credentials.get()` immediately
reject with `NotSupportedError` ("The user agent does not support public key
credentials."). A timeout race still invokes the broken API and is therefore
insufficient. The corrected shim lets a synthetic Qt request reach rosec.
The script also retries idempotently at document-ready, because a document
returned from Google sign-in was observed without the document-start state.
Sourcing the configuration applies it to existing documents too. A document
whose authenticator connection was already broken still needs a reload.
For the GitHub two-factor page, a further transport mismatch was observed:
the credential descriptor lists only `internal` and `hybrid`, while rosec is a
USB HID authenticator. The `get()` wrapper adds `usb` when a descriptor's
nonempty transport list contains only those two values. It copies the options
and descriptor, retaining credential-ID/challenge buffers, RP ID, abort signal,
mediation, and user-verification requirements unchanged. It does not mutate
the caller's options or replace the native promise. Descriptors without hints
or with external transport hints pass through unchanged. `usbHintCalls` counts
requests adjusted this way; no credential IDs or options are recorded.

It does not add authenticator capabilities, weaken TLS, or override
verification flags; credential operations and origin validation stay with
QtWebEngine and rosec. Run `:webauth-diag` on a
page to confirm the workaround is active. This diagnosis is based on upstream
reports and a locally reproduced import/runtime; the GitHub login itself is
still unverified on this desktop.

## Approach

[rosec's FIDO2 provider](https://jmylchreest.github.io/rosec/fido2-passkeys)
documents existing Bitwarden passkey sign-in through a virtual security key.
Its Bitwarden passkeys are read-only: new passkeys are not saved back to
Bitwarden. This integration configures no writable local vault. Browser origin
validation remains with native WebAuthn. Compatibility with this installed
qutebrowser/Qt version still needs an actual login test.

The launcher runs rosec on a separate `dbus-run-session` bus. It does not call
`rosec enable`, replace GNOME Keyring, or change the desktop Secret Service.
SSH and TOTP FUSE are disabled in the template. It retains provider verification
and locks on screen lock and after 15 idle minutes. Those are configured policies,
not independently verified claims about the external authenticator.

The underlying provider is third-party software with vault access, separate
from the official Bitwarden CLI. Its implementation and installed package
version are part of the trust boundary. Provider authentication is owned by
rosec, including password and 2FA prompts; the launcher never reads passwords,
vault exports, assertions, or private keys.

## Install and configure on this desktop

Run in a normal desktop terminal as your own user, from the dotfiles repository:

```sh
yay -S --needed rosec-bin rosec-provider-bitwarden-pm-bin rosec-uhid-bin
python .config/qutebrowser/passkeys/manage.py setup
```

These are the packages named by [rosec's installation guide](https://jmylchreest.github.io/rosec/installation).
The user installed all three at version 0.0.40-1. Setup checks for `service.fido2`
in rosec's parsed configuration before starting services. It uses `config show
--show-defaults`: version 0.0.40's `config get` does not expose this valid setting.
An older release may need updating. Package installation uses the AUR helper's
normal review flow; no downloaded scripts are piped into a shell here.

Setup writes a private config copy, installs a dedicated user unit, loads `uhid`,
and enables the system `rosec-uhid.socket` broker. It needs local `sudo` for the
module and system socket. It then starts the private-bus daemon and opens
rosec's interactive Bitwarden provider setup. Enter your account details and
password locally. An existing Bitwarden CLI session does not sign rosec in.
The installed WASM provider kind is `bitwarden-pm` (the stable instance ID used
by this launcher is `bitwarden`). Some upstream CLI examples use `bitwarden`
as a kind, but 0.0.40's installed package rejects that alias.
See [Bitwarden provider setup](https://jmylchreest.github.io/rosec/providers/bitwarden)
for cloud regions, Vaultwarden, device approval, and 2FA behavior.

The script preserves an existing private config and refuses to overwrite a
different user unit. If the setup prompt is cancelled, rerun setup to continue.
No desktop keyring migration or PAM changes are performed.

Private paths (default XDG locations):

| Path | Purpose |
| --- | --- |
| `~/.config/qutebrowser-bitwarden-passkeys/config.toml` | Account/configuration managed by rosec; mode 0600 on creation |
| `~/.local/share/qutebrowser-bitwarden-passkeys/` | Separate provider state, including any encrypted offline cache |
| `~/.cache/qutebrowser-bitwarden-passkeys/` | Separate cache root |
| `$XDG_RUNTIME_DIR/qutebrowser-bitwarden-passkeys/bus.json` | Local bus address only, mode 0600 inside mode 0700 directory |
| `~/.config/systemd/user/qutebrowser-bitwarden-passkeys.service` | Own graphical-session service |

## Use and verify with GitHub

1. Ensure your GitHub account already has a passkey stored in Bitwarden.
2. Run `:passkey-unlock` in qutebrowser to open rosec's own graphical unlock
   dialog. From a terminal, use `python .config/qutebrowser/passkeys/manage.py
   unlock-gui` (or `unlock` for terminal prompting).
   Run `python .config/qutebrowser/passkeys/manage.py status` and record
   `rosec --version` and `rosecd --version` when reporting compatibility.
3. Run `python .config/qutebrowser/passkeys/manage.py unlock` if locked.
4. In a private qutebrowser window, open
   <https://github.com/login?passkey=true> and select **Sign in with a passkey**.
   On that page, run `:webauth-diag` and confirm the output shows
   `hasGetClientCapabilities: true` and `workaroundActive: true`. Select the
   security-key option if the browser offers a choice. Confirm the matching
   account in the provider's local UI. A qutebrowser native dialog may
   separately ask for account selection or a security-key PIN. A security-key
   PIN is distinct from your Bitwarden master password. Cancel rather than
   guessing a PIN. The dialog also exposes Qt request failures and retry.
5. Verify GitHub signs you into the expected account, without falling back to a
   password. Cancel a second attempt and confirm it does not sign in. Lock the
   provider and verify that an assertion is not silently approved.
6. Check cancellation by closing/reloading the requesting tab during approval.
   Confirm normal password filling and desktop keyring access still work.

The login URL and initial steps follow [GitHub's passkey instructions](https://docs.github.com/en/authentication/authenticating-with-a-passkey/signing-in-with-a-passkey).
These steps have not yet passed on this desktop. A provider status response
alone is not a successful login or proof of user-verification semantics.

`libfido2` optionally supplies `fido2-token -L` to check device discovery. If the
device is missing, check the system broker and installed udev rules first. If
discovery works but GitHub does not accept the passkey, preserve the exact error
and installed versions for investigation. Do not weaken TLS or WebAuthn flags.

## Control and rollback

```sh
python .config/qutebrowser/passkeys/manage.py lock
python .config/qutebrowser/passkeys/manage.py unlock
python .config/qutebrowser/passkeys/manage.py sync
python .config/qutebrowser/passkeys/manage.py diagnose
python .config/qutebrowser/passkeys/manage.py stop
```

`stop` disables/stops only this user service. Closing the provider should remove
its virtual authenticator; that lifecycle is documented upstream but requires
live verification here. Restart with
`systemctl --user enable --now qutebrowser-bitwarden-passkeys.service`.

If no other rosec instance uses the broker, disable it with
`sudo systemctl disable --now rosec-uhid.socket`. The user unit and private
configuration/data may remain for resuming later. Rollback does not delete or
alter existing Bitwarden passkeys. No GNOME Keyring restoration is needed
because this integration never masks or replaces it.

## Diagnose a waiting GitHub request

Run `python .config/qutebrowser/passkeys/manage.py diagnose` in your desktop
terminal. Then in qutebrowser run `:config-source`, open
<https://github.com/login?passkey=true>, and run `:webauth-diag` followed by
`:webauth-status`. These checks do not require replacing the desktop keyring or
re-registering your passkey.

`:webauth-diag` runs in the current tab and reports the capability API state
plus diagnostic counters (run `:messages` for the full JSON). It shows whether
`PublicKeyCredential` and `getClientCapabilities` exist, whether the capability
workaround is active, the resolved capability report the page sees, the
`isUVPAA()` result, and how many times the page called `credentials.get()` and
`credentials.create()`. `getResult` and `createResult` report pending, resolved,
or rejected, elapsed milliseconds, and an allowlisted standard error name.
They never record challenges, credential IDs, arguments, returned credentials,
or error messages. The original native promise is returned unchanged.

Read it as a layer check:

- `workaroundActive=false` on github.com: the page loaded before
  `:config-source` (reload it) or its host is not in `CAPABILITY_HOSTS`.
- `capabilities.status=resolved` with `ms` near zero: the workaround supplied
  the compatibility report without invoking the broken native API. A result
  near 500 ms indicates the older timeout-race shim; reload configuration and
  then the page. The old document's broken connection cannot be repaired by
  replacing the function after the native call has run.
- `getCalls=0` after clicking "Sign in with a passkey": GitHub never reached
  `navigator.credentials.get()`, so the blocker is still in the page flow, not
  in Qt's dialog or the authenticator.
- `getCalls>=1` with `:webauth-status` still at `native requests=0`: the request
  reached `credentials.get()` but QtWebEngine produced no interaction request.
  This alone does not identify the cause: a locked provider, unmatched
  credential, rejected promise, or discovery still in progress can all leave
  the UI counter at zero. Check the provider lock state first.
- `getResult.status=rejected`: the native credential operation failed before
  GitHub could receive its result. `errorName` identifies the browser error;
  `NotAllowedError` covers several causes and does not prove cancellation.
- `getResult.status=resolved` followed by GitHub's "Authentication failed":
  the credential operation returned a result; investigate provider output and
  server acceptance, rather than assuming that no authenticator was reached.

To capture what rosec does during an attempt, enable its debug logging, retry,
then inspect the journal:

```sh
systemctl --user edit qutebrowser-bitwarden-passkeys.service   # add below, then save
#   [Service]
#   Environment=RUST_LOG=debug
systemctl --user restart qutebrowser-bitwarden-passkeys.service
journalctl --user -u qutebrowser-bitwarden-passkeys.service -f
```

`RUST_LOG=debug` is verbose and may include provider detail. Treat the journal
as sensitive, keep it local, and remove the override when finished. `rosecd`
uses both debug and trace events. Absence of `ctaphid` lines at debug level
does not establish that the browser failed to reach the authenticator.

The CLI report includes versions, whether the isolated daemon responds,
Bitwarden's lock state and FIDO2 support, the number of visible public passkey
entries, and rosec's public CTAP2 `getInfo`
capabilities. It opens only devices matching rosec's vendor/product identity;
it does not request an assertion, collect PINs, create credentials, or reset
the authenticator. The HID probe is bounded to ten seconds in its own process.
It uses `python-fido2`; if missing, install Arch's `python-fido2` package.

Interpret the report in stages:

- `daemon_reachable=false`: the service/bus cannot be reached from that terminal.
- `bitwarden.locked=true`: run `:passkey-unlock` and finish the native dialog.
  A nonzero cached entry count does not override this result. The count alone
  does not establish a GitHub credential match.
- `device-node-not-visible` or `device-access-denied`: kernel device access fails
  before a browser login can be tested. The restricted agent runner reports
  the former; a desktop result is needed before diagnosing the host.
- `ctap2=true`: the device answered `getInfo`; the reported verification/PIN
  options are capabilities, not proof that a real assertion satisfies UV.
- `:webauth-status` shows the count and last state of Qt **interaction UI**
  requests in that tab. Zero is not proof that JavaScript never requested a
  passkey; Qt may not yet have reached a state that requires this UI. A request
  count that stays zero while `:webauth-diag` shows `workaroundActive=true`
  does not distinguish a page stall from a provider failure.
- `:webauth-diag` `workaroundActive=false` on a github.com page means the
  capability workaround did not run: reload the page after `:config-source`.

Only counts and authenticator capabilities are printed. Do not use rosec's
`--no-dedup`, `inspect`, `get`, or `export` commands for shareable diagnostics;
those can reveal secrets. No TLS check or authenticator flag is weakened by
these tools; the capability workaround only supplies the report the broken
promise should have produced.

## Local checks

`python .githooks/tests/test_bitwarden_passkey_launcher.py` checks bus selection,
provider lock-state reporting, native GUI unlock selection,
file permissions, handoff validation, daemon cleanup, configuration, and unit
generation with synthetic state and a fake daemon. When rosec is installed it
also checks the template using the actual CLI parser and the provider kind
against the installed package manifest. It is also included in
`.githooks/check-qutebrowser`. Generated unit syntax was accepted by
`systemd-analyze --user verify` in this runner. The additional
`test_qutebrowser_webauth_ui.py` exercises seventeen cases with real Qt dialogs
and signals, synthetic request objects, and a script-collection double, without
starting Chromium. A Node harness verifies native-promise identity, call-through,
settlement reporting, USB-hint copying with unchanged security parameters,
and exclusion of credential/error-message data. These tests
do not verify a USB HID exchange, real assertion, provider consent prompt, or
GitHub session.
