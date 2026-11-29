# TODO: Bitwarden passkeys in qutebrowser

## 1. Objective and status

**Objective:** Sign in to websites inside qutebrowser using existing passkeys
stored in Bitwarden, with explicit local approval and correct WebAuthn behavior.

**Status (2026-11-19):** An experimental external-provider integration is
prepared in [passkeys/](passkeys/README.md), using rosec's virtual FIDO2 device
and Bitwarden provider on a separate bus. Packages 0.0.40-1 are installed and
the config check passes and the user enabled both services. Provider setup now
uses the installed `bitwarden-pm` kind; Bitwarden authentication succeeded and
the virtual key is present. Native WebAuthn UI is added, plus a `github.com`-scoped
workaround for the upstream `getClientCapabilities()` hang that stalls GitHub
before any authenticator request; real GitHub login remains unverified.
GitHub is the selected acceptance site.
The original custom-shim plan below remains an alternative, not implemented.
See the [feasibility report](BITWARDEN-PASSKEY-FEASIBILITY.md) for evidence.

**Success:** A website requests a passkey, a trusted local picker identifies the
website and matching accounts, the user approves one, and the website verifies
the resulting assertion. Private keys and vault session keys never reach page
JavaScript, browser command strings, logs, or the clipboard.

This is a custom authentication integration, not an extension of form filling.
Technical feasibility must be demonstrated before committing to an architecture.

## 2. Starting point

| Component | Observed state | Consequence |
| --- | --- | --- |
| qutebrowser | Installed Python package reports 3.7.0 | Recheck compatibility before implementation |
| Qt | Installed PyQt reports Qt 6.12.0 | Test the actual QtWebEngine runtime separately |
| Bitwarden CLI | Installed `bw --help` exposes no passkey assertion/signing command | Reading a vault item is not itself an authentication API |
| Browser integration | `bitwarden_fill.py`, `bitwarden-fill.js`, and `userscripts/qute-bitwarden` fill username/password fields | Keep password and passkey paths independent |
| Qt interaction API | PyQt exposes `webAuthUxRequested` | This supports authenticator interaction; it does not automatically make Bitwarden a provider |
| User credential | Existing passkey is stored in Bitwarden | Creating a new local credential would not authenticate as that existing passkey |
| Target website | GitHub, selected by user on 2026-11-19 | Existing Bitwarden passkey must pass actual login acceptance |

Do not assume that CLI vault responses expose usable private key material, that
a supported Bitwarden signing API exists, or that Qt can delegate requests to a
software provider. Those are Phase 0 questions.

## 3. Scope

### Initial implementation

- Existing credentials only: `navigator.credentials.get({publicKey: ...})`.
- Explicit, foreground requests from top-level HTTPS documents.
- A small, explicit allowlist of test origins before general rollout.
- Account selection and approval in trusted browser/native UI.
- Only algorithms, credential formats, and extensions proven by the prototype.
- Unsupported requests fail clearly without weakening their requirements.

### Deferred until independently designed and tested

- Creating, replacing, deleting, or importing passkeys.
- Conditional mediation, autofill discovery, and capability reporting for it.
- Cross-origin and same-origin iframe authentication.
- Related Origin Requests and cross-device/phone authentication.
- PRF, largeBlob, and other extensions beyond the initial supported subset.
- Automatic background approvals or credentials shared between profiles.

Deferred features must be reported as unsupported, not simulated as supported.

## 4. Phase 0 — Prove the missing capabilities

**Deliverable:** A short evidence report and an explicit architecture decision.
Use synthetic vault entries and a local WebAuthn relying party throughout.

- [x] Record versions of qutebrowser, QtWebEngine, PyQt, `bw`, and candidate SDKs.
- [ ] Record the target website and its required algorithms, user verification,
      mediation, and extensions without collecting production secrets.
- [x] Inspect Bitwarden's current supported SDK/provider interfaces first.
- [ ] Determine whether an existing passkey can be used through a supported
      signing interface without exporting its private key.
- [ ] If no signing interface exists, determine whether the installed CLI/SDK
      can access the complete credential locally. Inspect only synthetic data.
- [ ] Document key format, algorithm, credential ID encoding, RP ID, user handle,
      counter, discoverability, backup state, and any encryption requirements.
- [x] Verify licensing and maintenance implications of reusing Bitwarden code.
- [x] Determine whether Qt exposes a production software-provider hook that can
      receive a challenge and return an assertion for the original request.
- [ ] Determine what Qt validates before that hook, and what this project must
      validate itself. Read source when documentation is insufficient.
- [ ] If a native hook is unavailable, prototype browser-side interception and
      prove correct promise handling and `PublicKeyCredential`/response behavior.
- [ ] Verify actual assertion signatures using an independent relying party.
- [ ] Record limitations rather than claiming compatibility from one login.

**Proceed only if:** Existing synthetic Bitwarden credentials can produce valid
assertions and a trusted browser integration can bind them to the real requesting
document. If either fails, document the blocker and required upstream changes.

## 5. Architecture decision

Evaluate these options in order; do not select an option just because it is easy
to demonstrate on one site.

| Option | Required proof | Main concern |
| --- | --- | --- |
| Native Qt/browser provider backed by a maintained Bitwarden signing API | Both provider and signing APIs exist and work together | API availability and lifecycle support |
| Native provider backed by a local credential adapter | Credential access and native provider hook work | Private-key handling, metadata updates, and maintenance |
| Document-start WebAuthn shim backed by a trusted local broker | Safe document binding, complete required response behavior, compatibility with the browser | Reimplementing browser security checks and JavaScript semantics |
| Upstream browser/Qt change | Local approaches cannot preserve required guarantees | Larger maintenance and deployment effort |

Do not enable Chromium remote debugging or a virtual test authenticator in the
production design. Test infrastructure is not a substitute for a passkey provider.

### Proposed responsibility boundaries

1. **Browser adapter:** Capture supported requests and derive trusted document
   identity, origin, frame, profile, and lifecycle from browser-owned state.
2. **Request validator:** Validate WebAuthn requirements and supported features
   before searching credentials or prompting the user.
3. **Credential broker:** Access Bitwarden locally and find credentials by their
   actual RP IDs and credential IDs.
4. **Trusted approval UI:** Show the requesting origin, RP ID, and account; allow
   approval, cancellation, and vault unlock without exposing secrets to the page.
5. **Assertion provider:** Prefer maintained signing code; otherwise implement
   only explicitly supported algorithms and authenticator behavior.
6. **Response adapter:** Return the assertion to the original pending request
   exactly once and dispose of transient request state.

The page may receive the public credential response required by WebAuthn. It must
never receive the credential's private key, vault contents, or unlock secrets.

## 6. Security requirements

### Request identity and origin checks

- [ ] Obtain the real requesting origin from browser-owned state. Never trust
      a page message's claimed origin, URL, frame identity, or RP authorization.
- [ ] Require a secure context; deny certificate-error bypass contexts and
      opaque origins. Limit localhost exceptions to the development harness.
- [ ] Validate RP ID against the real origin using WebAuthn rules, IDNA handling,
      and a maintained Public Suffix List. Never use substring matching.
- [ ] Match credentials using stored RP ID and credential ID, not display names
      or the password helper's broad registered-domain candidate search.
- [ ] Reject unimplemented iframe and Related Origin Request cases explicitly.
- [ ] Bind each request to its window, stable tab identity, profile, frame, and
      document generation; tab position and URL alone are insufficient.
- [ ] Cancel on navigation, reload, frame destruction, tab/window closure, vault
      lock, browser shutdown, timeout, or the request's AbortSignal.
- [ ] Recheck document identity after approval and before delivering a response.
- [ ] Use unique, single-use request IDs. Reject duplicate or late responses and
      prevent one tab/profile from consuming another's response.

### IPC and secret handling

- [ ] Prefer in-process browser hooks or an authenticated local transport.
- [ ] Keep any runtime socket private to the user; validate ownership, peer
      identity where available, permissions, protocol version, and message size.
- [ ] Do not expose a signing service on HTTP, a network port, or an unrestricted
      page-accessible QWebChannel/message bridge.
- [ ] Treat isolated JavaScript worlds as one layer, not proof of authorization.
- [ ] Accept only bounded, schema-validated WebAuthn requests. Do not expose an
      arbitrary-signing endpoint, shell execution, or generic vault reads.
- [ ] Keep private keys and vault session keys out of FIFO commands, process
      arguments, environment dumps, temporary JSON files, clipboard, and logs.
- [ ] Audit every JS execution path and callback; only public assertion data may
      enter the page world. Do not reuse the password payload for passkey keys.
- [ ] Avoid persistent decrypted caches. Scope unavoidable memory use tightly;
      document runtime limits on reliable memory clearing and crash dumps.
- [ ] Fetch only necessary credentials where APIs permit; never export the whole
      vault as an integration shortcut.

### Consent and authenticator semantics

- [ ] Require explicit local approval for every initial-scope assertion.
- [ ] Prevent page content from choosing the account or imitating trusted consent.
- [ ] Define user presence and user verification separately. A click alone is
      not user verification, and a cached unlocked vault is not automatically UV.
- [ ] For `userVerification: required`, use a defensible verification mechanism
      consistent with provider policy or reject the request. Never forge UV.
- [ ] Set UP, UV, BE, BS, and extension flags only when actually satisfied and
      consistent with the credential/provider's semantics.
- [ ] Preserve credential counter semantics; determine whether counters are
      supported, synchronized, or zero by design before choosing behavior.
- [ ] Never hand-edit vault counter metadata without a supported, conflict-safe
      update path. Test concurrent use from other Bitwarden clients.

## 7. Phase 1 — Independent assertion prototype

**Deliverable:** A non-browser prototype using synthetic credentials only.

- [ ] Preserve exact challenge bytes and credential/user-handle encodings.
- [ ] Construct valid `clientDataJSON` with `type: webauthn.get`, the actual
      origin, challenge, and applicable cross-origin fields.
- [ ] Construct correct authenticator data, including the SHA-256 RP ID hash,
      flags, counter, and any supported extension output.
- [ ] Sign authenticator data plus SHA-256 of the exact `clientDataJSON` bytes.
- [ ] Confirm algorithm identifiers, key loading, and signature serialization
      against maintained WebAuthn implementations and published test vectors.
- [ ] Preserve `rawId`, base64url `id`, `type`, `userHandle`, response bytes,
      `authenticatorAttachment`, and extension results as applicable.
- [ ] Test both allowCredentials selection and discoverable credential lookup;
      never choose an arbitrary credential when no safe match exists.
- [ ] Demonstrate rejection of a modified challenge, RP ID, origin, or signature
      by the independent relying party.

**Exit criterion:** The relying party accepts valid assertions and rejects the
negative cases without relying on the same code to construct and verify them.

## 8. Phase 2 — Browser request lifecycle

**Deliverable:** An opt-in adapter supporting one test origin.

- [ ] Integrate the selected architecture behind a disabled-by-default flag.
- [ ] If using a shim, install before page scripts and cover relevant realms;
      explicitly reject unsupported iframe calls rather than silently missing them.
- [ ] Preserve non-publicKey credential operations and native methods where
      appropriate. Define routing so one challenge cannot start two providers.
- [ ] Implement timeout, AbortSignal, cancellation, and one-shot resolution.
- [ ] Use appropriate DOMException behavior for cancellation, unsupported
      requests, invalid security context, and internal failures.
- [ ] Advertise only implemented capabilities; do not falsely claim platform
      authentication, conditional mediation, or supported extensions.
- [ ] Verify response prototypes, ArrayBuffers, serialization, `toJSON()` where
      required, and common relying-party library expectations.
- [ ] Keep mode changes and account prompts associated with the original window.
- [ ] Make `:config-source` idempotent: cancel pending work and avoid stacking
      hooks, signals, providers, commands, or injected scripts.

## 9. Phase 3 — Bitwarden and trusted UI

**Deliverable:** One supported end-to-end login with an existing test passkey.

- [ ] Reuse appropriate CLI discovery and unlock conventions from
      `userscripts/bitwarden`; keep separate request schemas and credential paths.
- [ ] Separate vault unlock from per-assertion approval and user verification.
- [ ] Display the browser-derived origin, RP ID, and selected account in trusted
      UI. Treat vault labels as untrusted text and escape control characters.
- [ ] Support locked vault, expired session, offline access where supported,
      duplicate accounts, missing/deleted credentials, and explicit cancellation.
- [ ] Bound subprocess execution and clean up children after cancellation.
- [ ] Ensure user cancellation leaves no credential response and no error spam.
- [ ] Show actionable local errors without revealing credential existence or
      vault details to unrelated pages.
- [ ] Document exactly which operations read or modify vault state.

## 10. Phase 4 — Verification matrix

Use synthetic credentials and a local relying party for automated tests. Reserve
real-account checks for manual acceptance after security requirements pass.

| Area | Required cases |
| --- | --- |
| Protocol | Challenge encoding, RP hash, signature format, user handle, flags, counters, allowCredentials, discoverable credentials |
| Origin isolation | Wrong origin/RP, subdomain boundary, public suffix, IDN/punycode, deceptive hostnames, invalid TLS, iframe requests |
| Lifecycle | Navigation/reload while picker open, close tab/window, reorder tabs, switch focus, abort, timeout, stale response, simultaneous requests |
| Vault | Locked/expired session, missing key, unsupported algorithm, malformed credential, offline behavior, external vault changes |
| IPC | Unauthorized peer, forged document identity, replayed ID, oversized/malformed payload, duplicate response, symlink/path attacks where applicable |
| Consent | Cancel picker/unlock/verification, required UV unavailable, misleading account labels, background request, repeated prompt flooding |
| Compatibility | Common WebAuthn libraries, byte types, response serialization, unsupported extensions, non-publicKey get calls |
| Privacy | Separate profiles, private windows, no persistent private-window metadata, no secret-bearing logs/files/argv/clipboard |
| Regression | Existing password fill, password-only fill, cancellation, URL checks, repeated config reload |

- [ ] Add focused tests under `.githooks/tests/` once behavior is implemented.
- [ ] Add appropriate checks to `.githooks/check-qutebrowser`.
- [ ] Use Chromium virtual authenticators only in isolated test harnesses.
- [ ] Test cancellation at every asynchronous boundary.
- [ ] Check logs and temporary artifacts using recognizable synthetic secrets.
- [ ] Have the trust boundaries and WebAuthn validation independently reviewed.
- [ ] Record actual versions and test results; do not mark live-site behavior
      verified based solely on mocks or DOM tests.

## 11. Phase 5 — Rollout and operation

- [ ] Default to disabled; enable one explicit development origin first.
- [ ] Trial an account with a working recovery method; keep that recovery path.
- [ ] Record supported versions, algorithms, origins, and known limitations.
- [ ] Document installation, unlock/approval flow, timeout, and recovery behavior
      in `README.md` beside the existing password shortcuts.
- [ ] Add a status command reporting feature/version support without secrets.
- [ ] Add a disable command/flag that cancels outstanding requests and removes
      hooks. Document whether a browser restart is required for full removal.
- [ ] Define rollback for config, dependencies, injected scripts, and background
      services. Rollback must not delete or modify existing Bitwarden passkeys.
- [ ] Pin or constrain dependencies; review updates that change browser hooks,
      key formats, verification semantics, or vault access.
- [ ] Keep diagnostics minimal: request ID, stage, error category, versions, and
      timing. No full URLs with queries, key material, or vault payloads.

## 12. Proposed files after the architecture decision

These are placeholders, not a commitment to a particular transport or SDK.

| Path | Responsibility |
| --- | --- |
| `passkey_provider.py` | Browser hooks, trusted document identity, validation, request lifecycle |
| `passkey_bridge.js` | Only if a shim is necessary: request/response adaptation, no private keys |
| `userscripts/bitwarden-passkey` or a local package | Narrow credential-provider adapter and trusted approval flow |
| `.githooks/tests/test_bitwarden_passkeys_*.py` | Protocol, isolation, lifecycle, vault, and integration coverage |
| `config.py` | Explicit feature flag and idempotent provider registration |
| `README.md` | Supported workflow, setup, troubleshooting, and rollback |

## 13. Definition of done

- [ ] Phase 0 feasibility report identifies a viable architecture with evidence.
- [ ] Existing Bitwarden test passkey authenticates on the selected website.
- [ ] All in-scope security requirements and verification cases pass.
- [ ] Unsupported features fail without false capability claims or weaker checks.
- [ ] Required UV is satisfied correctly or rejected; no flag spoofing.
- [ ] No private keys or vault sessions enter the page, logs, command transport,
      clipboard, or persistent decrypted storage.
- [ ] Navigation, cancellation, concurrency, private windows, and config reload
      behave correctly.
- [ ] Existing password workflows pass their regression checks.
- [ ] Setup, limitations, dependency versions, recovery, and rollback are documented.
- [ ] Independent review is complete before expanding the origin allowlist.

## 14. References and evidence to keep current

- [WebAuthn specification](https://www.w3.org/TR/webauthn-3/): RP validation,
  assertions, authenticator data, flags, extensions, and browser behavior.
- [Bitwarden passkey documentation](https://bitwarden.com/help/storing-passkeys/):
  supported clients and user workflows.
- [Bitwarden CLI documentation](https://bitwarden.com/help/cli/): supported vault
  operations; verify installed command capabilities separately.
- [Bitwarden SDK repository](https://github.com/bitwarden/sdk-internal): investigate
  actual interfaces, availability, stability, and licensing before selecting it.
- [Qt WebAuth interaction API](https://doc.qt.io/qt-6/qwebenginewebauthuxrequest.html):
  interaction requests; do not confuse UI hooks with a credential-provider API.
- [qutebrowser WebAuthn issue](https://github.com/qutebrowser/qutebrowser/issues/3043):
  browser support history and upstream limitations.
- [qutebrowser capability-detection issue](https://github.com/qutebrowser/qutebrowser/issues/8930):
  a reported Qt/WebAuth capability hang; disabling WebAuth is not a passkey solution.

Before coding, add dated findings with source links, exact tested versions,
chosen architecture, rejected alternatives, and unresolved blockers below.

### Decision log

| Date | Decision or finding | Evidence | Remaining action |
| --- | --- | --- | --- |
| 2026-11-09 | Plan created; implementation remains unproven | Local package/API inspection and CLI help | Complete Phase 0 |
| 2026-11-19 | Native Qt/CLI route unavailable in installed APIs; custom bridge remains unproven | [Feasibility report](BITWARDEN-PASSKEY-FEASIBILITY.md) | Target website, synthetic assertion proof, trusted document-binding prototype, browser tests outside the restricted runner |
| 2026-11-19 | Added isolated rosec launcher/config as an external CTAP2-provider option; GitHub selected | [Setup and validation](passkeys/README.md); eleven launcher tests | Install dependencies, local Bitwarden authentication, HID/UV/lifecycle verification and GitHub login; no real-provider success claimed |
| 2026-11-19 | Fixed capability detection against installed rosec 0.0.40: use parsed configuration, not the restricted `config get` getter | Fourteen tests pass, including installed CLI parser and existing private-config validation | Rerun setup locally, authenticate Bitwarden, verify GitHub login |
| 2026-11-19 | Fixed installed WASM provider kind to `bitwarden-pm` and detect existing instances on reruns | Sixteen tests pass, including installed plugin policy and exact add-command validation; user enabled the services | Resume setup, authenticate locally, verify HID and GitHub login |
| 2026-11-19 | Verified Bitwarden unlock and virtual key; added missing Qt WebAuthn interaction handler to qutebrowser | Provider journal and sysfs; eight real-Qt/synthetic-request UI tests; full config reload checks | Reload config, retry GitHub, record actual native state/failure and final login result |
| 2026-11-19 | User still sees no interaction; added CLI device/metadata diagnostics and per-tab UI counters | Twenty-one launcher/diagnostic and ten Qt UI tests pass | Obtain desktop `diagnose` and `:webauth-status` output; determine failing layer before further changes |
| 2026-11-19 | Found a second blocker: `getClientCapabilities()` never settles on secure origins (qutebrowser #8930 / QTBUG-149575), so GitHub stalls before `credentials.get()` and no authenticator request or dialog appears | Upstream issue reports and a locally reproduced module import; Chromium FIDO HID/dialog classes confirmed present in QtWebEngineCore | Add a `github.com`-scoped document-start capability workaround and a `:webauth-diag` probe; verify `workaroundActive=true` on the page before retrying |
| 2026-11-19 | Added the capability workaround, `:webauth-diag`, and explicit `FinishTokenCollection` handling; extended tests | Fourteen Qt UI tests pass; full `.githooks/check-qutebrowser` passes (added early `QtWebEngineWidgets` import to the private-tabs suite so it can still load the new `config.py`) | Reload config on the desktop, confirm `:webauth-diag`/`:webauth-status`, retry GitHub, capture `RUST_LOG=debug` journal, record final result |
| 2026-11-19 | Ruled out the rosec udev rule as a discovery blocker: Chromium's FIDO HID path filters hidraw devices by report descriptor, not the `ID_SECURITY_TOKEN`/`uaccess`/`security-device` tags the rule clears; added argument-free page instrumentation (`credentials.get`/`create` counts, `isUVPAA`, resolved capability report) to `:webauth-diag` to localise a stalled login | Chromium `hid_service_linux.cc` / `fido_hid_discovery.cc` source; Node harness confirming the shim resolves the capability promise, counts calls, and calls through unchanged; fifteen Qt UI tests pass | Run `:webauth-diag` before and after clicking passkey sign-in; if `getCalls=0` the page never reached WebAuthn, if `getCalls>=1` inspect Qt UX wiring and the `RUST_LOG=debug` journal |
| 2026-11-27 | GitHub dialog stuck at "Waiting for the security-key provider": provider was locked. Journal: vault unlocked 11:53:08Z, background `sync` hit `timeout: global` at 11:54:17Z, the WASM plugin was recreated, and the provider was left locked, so rosec never answered the CTAP request. Bitwarden API was reachable again afterwards | `manage.py diagnose` (`locked: true`, virtual key `/dev/hidraw3` present); service journal | Waiting state now shows an "Unlock Bitwarden" button (`unlock-gui`); 19 Qt UI tests and full `check-qutebrowser` pass. Upstream rosec: a failed sync should not drop the unlocked session. Retry the GitHub login after unlocking |
