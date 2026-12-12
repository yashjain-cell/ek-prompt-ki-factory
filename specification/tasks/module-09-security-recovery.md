# M09 — Security & recovery: tasks

Spec: [../modules/09-security-recovery.md](../modules/09-security-recovery.md). Source: Prompt 1 engineering rules (secrets, confidential code, destructive git, auditability); Prompt 5 security items ("never upload secrets to external models"); Prompt 3 §3 and §8.

Security and recovery items already tracked in other modules are **not repeated here**:
- Confidential projects use local providers only (M02-T23).
- Destructive git safeguards (M04-T07).
- Safe file change application (M04-T08).
- Process sandboxing (M04-T10).
- Instance lock (M01-T13).
- Crash recovery (M01-T12, M04-T06, M04-T21).

### [?] M09-T01 — Secrets never logged, persisted or exposed
- **Description:** API keys are read from env at call time only. They never go into the database, events, logs, API responses, the registry version hash or error details.
- **Outcome:** Prompt 1: "use environment variables for secrets".
- **Depends on:** M02-T01
- **Verification:** —
- **Notes:** This holds by design: keys are only read in `Provider.api_key` and sent as the `Authorization` header; the registry snapshot excludes them; error text holds the response body, not the request. **There's no test that scans stored data and logs for a known key value.** Add one.

### [ ] M09-T02 — Detect and redact secrets before sending content to external providers
- **Description:** Before any prompt goes to a non-local provider, scan the repository content in it (file contents, README, command output) for secrets (key patterns, `.env`-style assignments, private keys, high-entropy tokens) and replace them with placeholders. Files like `.env` and `*.pem` are never sent at all. Redactions are recorded as events, without the secret values.
- **Outcome:** Prompt 5: "never upload secrets to external models".
- **Depends on:** M02-T08
- **Verification:** Test: a fixture file containing a planted key reaches the fake provider redacted; `.env` is never included.

### [x] M09-T03 — API bound to localhost by default
- **Description:** `FACTORYX_HOST` defaults to `127.0.0.1`, so the control API isn't reachable from the network unless that's configured on purpose.
- **Outcome:** There's no unauthenticated remote control by default.
- **Depends on:** M01-T03
- **Verification:** `config.py` default. Every real-process smoke run listened on `127.0.0.1`.

### [ ] M09-T04 — Optional API token authentication
- **Description:** If `FACTORYX_API_TOKEN` is set, every REST and WebSocket request needs it (bearer token). The dashboard sends it. If the token isn't set and the host isn't localhost, a warning is logged at startup.
- **Outcome:** The dashboard can safely be exposed on a LAN.
- **Depends on:** M01-T18
- **Verification:** API tests: 401 without the token, 200 with it; WebSocket refused without it.

### [ ] M09-T05 — Clean up orphaned child processes after a crash
- **Description:** The process IDs of child processes are recorded (M04-T10). On restart, any recorded process still alive that FactoryX started (checked by PID plus start time) is terminated, and the cleanup is reported.
- **Outcome:** Prompt 3 §8: persist child process metadata and recover safely.
- **Depends on:** M04-T10
- **Verification:** Test: a long-running child left over from a simulated crash is killed on restart.

### [ ] M09-T06 — Prompt-injection hardening
- **Description:** Repository content is always delimited and labelled as untrusted data in prompts, and roles are told to ignore instructions found inside it. Whatever an agent outputs, its effects stay limited by M04-T08 (paths, full-content rule), M04-T10 (command policy) and M09-T02 (no secrets leave).
- **Outcome:** A malicious README can't make agents exfiltrate data or touch anything outside their sandbox.
- **Depends on:** M04-T10
- **Verification:** Test: a planted instruction in a README doesn't change which commands run or which files can be written.

### [?] M09-T07 — Network and package-install policy for commands agents run
- **Description:** A configurable policy covering package installs (`npm install`, `pip install`) and network access: allowed, or allowed only from the lockfile, or denied. Every install is recorded.
- **Outcome:** No uncontrolled downloads or supply-chain surprises during a run.
- **Depends on:** M04-T10
- **Verification:** Partial: `FACTORYX_INSTALL_POLICY` (lockfile | allow | deny) governs Node installs before checks; installs run through the process service and are recorded as `install` test runs (`tests/test_checks.py::test_node_without_lockfile_is_blocked_by_install_policy`). Network policy and Python installs are not covered.

### [ ] M09-T08 — Security self-review of FactoryX before the buildathon
- **Description:** A review of FactoryX's own code: dependency audit, a search for secrets and hardcoded model ids, API input validation, and path handling.
- **Outcome:** FactoryX meets the rules it enforces on others.
- **Depends on:** M09-T01 to M09-T07
- **Verification:** Review notes are recorded in `modules/09-security-recovery.md`; any findings are fixed or listed.
