# Use Foreman from an agent working outside a session

**Proposed · 1 January 2027 · For owner review**

An owner working with an agent in a separate checkout should be able to say "show me the
prototype" or "check this change with the test account" and stay in that conversation.
The agent brings the files or names a commit. Foreman returns a link or a result. The
owner keeps control of where the files go and which code can use the account.

Ship prototype publishing first. It exercises installation, access and revocation without
running anyone's code on the server. Add requests for a saved test separately. Both work
without starting another agent, spending model tokens, or making an issue or pull request.

## What the owner would see

### Try a prototype on a phone

1. The agent makes a static site with sample data. It shows the owner where the files will
   be stored and runs the proposed command from the checkout.

   ```sh
   foreman preview publish ./sample-site --title "Import settings" --key import-settings
   ```

2. The agent replies with **Import settings · revision 1**, a link that opens that exact
   revision in the signed-in Console. There was no Foreman ticket. Find it again under
   **Ideas → Prototypes**. Sharing with someone else remains an owner action in the Console.
3. The owner asks to move a control. Publishing changed files with the same key returns
   revision 2. Both links keep working. Neither revision becomes an agreed design automatically.

### Check a real Amazon sync

1. The agent pushes a change through the normal code host and requests a test. For example,
   these commands use a sample change number and the full commit from the checkout.

   ```sh
   foreman verify request amazon-sync --change 42 --commit "$(git rev-parse HEAD)"
   foreman verify status 817 --wait
   ```

2. The agent returns a private link to request 817. On the phone the owner sees the
   requesting client, repository, change, exact commit linked to the code host, test,
   time limit, test account variable **names**, and a warning that this code can use the
   account. **Allow once** starts that test only. **Decline** ends the request.
3. The agent can now say "On this commit the test account signed in, sync finished, and
   the test found a note with highlights." If Amazon asks for a code, the agent says
   "Sign-in stopped for a challenge. Sync remains unverified." Neither answer includes
   library contents, a screenshot or the email address.
4. For a release already on the default branch use `--main --commit <full-sha>`. The Engine
   resolves the repository's configured main branch, including one named `master`. Report
   the actual commit tested. A merged change's head and the resulting merge commit can differ.

These are proposed interfaces. All names, limits and defaults below are recommendations.

## What already exists

| Foreman today | Work needed |
| --- | --- |
| [Sessions](../concepts/sessions.md) use `factory` and a key for one turn. [API tokens](../concepts/integrations.md) read records or also work on tickets. | Give an outside client its own restricted access. Installing the session command alone leaves it without a session. |
| [Previews](../concepts/ideas-and-prototypes.md) validates a site, stores immutable revisions against a ticket or idea, and serves sandboxed files. | Accept a site without a session, find the right idea and return a private Console link. |
| [Project variables](../guides/project-variables.md) reach ticket and plan turns. [Repository images](../concepts/setup-scripts.md) provide the project's tools. | Run one saved test in a disposable copy with only its named inputs. Leave normal turns unchanged. |
| [Checks](../concepts/overview.md) track code host results. Retry verification examines a change again. | Record a separate test result. Keep Checks, evidence, the safety floor and merge decisions unchanged. |

A ticket can ask a Foreman agent to investigate today. It starts another conversation and
can incur usage. It also leaves a local prototype folder on the wrong machine. Neither
operation here requires general permission to write tickets.

## Connect once

- Ship a standalone `foreman` command from the same source tree, initially a Python standard
  library client for Linux and macOS. Publish a versioned download with a checksum in the
  release pipeline and document installation on PATH. Keep `factory` and its guide unchanged.
  An MCP client can call the same API later if a host lacks shell access.
- In **Settings → Integrations** the owner names a client, selects one project and one
  repository, chooses **Publish prototypes**, **Request tests** for specific saved tests,
  or both, and sets an expiry. Default to 30 days. Show last use and revoke separately.
  Existing read and write tokens gain no access.
- The owner configures the trusted HTTPS Console address and token shown once
  outside the conversation. Read it from the host's protected credential store through an owner-configured helper. Where
  the agent can read the same files, assume it can use or copy that limited token. Use a
  separately managed client process if the token itself must be hidden from the agent.
  Never accept it in command arguments, repository files or chat. Keep the destination
  outside checkout control, verify TLS and refuse redirects.
- `foreman doctor` reports client and server API versions, bound repository, allowed actions,
  enabled modules and available test names. Show an actionable distinction between missing
  client configuration, unreachable server, unsupported version, revoked access, disabled
  module and incomplete test setup. Never enumerate unrelated projects or variables.
  Add installation and discovery instructions to the host's agent guide when enabled.
- No public listener, owner cookie, Docker socket, direct Store access or session key is
  needed by the client. Use the existing Console address over an owner-authorised connection.
  A client with no route to it cannot use this feature.

## Engine contract

Use a separate credential type. Keep only its digest, owner, name, expiry, grants, immutable
project and repository IDs, creation and last use times, and revocation time. Check the
matched method and route in `factory.tokens` and `factory.api`, then enforce resource ownership
inside the operation. Invalidate grants if the project or repository is removed or rebound.
Keep a stable client ID on token rotation so the owner can retain prototype history.
A tool credential must never inherit the existing read allowlist or
be treated as a signed-in owner. Reject missing, mixed or invalid credentials. No fallback
to a cookie. Restrict the following routes to that credential type.

| Method and proposed path | Request | Safe response |
| --- | --- | --- |
| GET `/api/tools/v1/capabilities` | None | Version, repository, actions, readiness, storage destination |
| POST `/api/tools/v1/previews` | Key, title, archive, expected storage destination ID | Idea ID, revision number, preview ID, private relative path |
| POST `/api/tools/v1/runs` | Allowed test name, full commit, either change number or main | Request ID, state, commit, private relative path |
| GET `/api/tools/v1/runs/{id}` | ID issued to this client | Same fields plus safe result code, timestamps and whether the target still matches |

Reject unknown fields, including shell text, URLs, repository paths, environment overrides
and branch names. Resolve links against the configured Console origin only. Offer `--json`
on every command. Return 401 for unusable credentials, 403 for a missing grant, 404 for
unknown or other clients' IDs, 409 for changed inputs, 413 for size and 429 with a wait
time for throttling. Return stable codes and fixed explanations. Never echo a rejected body.

For each new write the CLI generates an idempotency key distinct from the prototype series
key. Reuse it on transport retries. Persist the client ID, operation, key, input digest
and outcome together. A replay returns the original result. Different inputs with the same
key conflict. Keep that record for the life of the client. Polling and reconnecting never
repeat a write. Record who requested each action, when, the target, the owner's decision
if any and the outcome. Keep credentials, request bodies and raw process output out of logs.

## Publish a revision

Use the **Ideas and prototypes** module. Bind a short key to one draft idea of the project
per client and repository. Create it on the first valid publish with `work.add_ticket`
using `kind="idea"` and `start=False`. No GitHub issue, session, question or automatic
exploration. Refuse further uploads once the owner starts or closes that idea. Reserve
attaching to existing tickets for later.

Reuse the archive format of `factory preview publish`. Factor the common operation out of
`modules/ideas/previews.publish` with an explicit ticket ID. Only the session route sets
`pending_preview_id`. Keep the lock, immutable folders, thumbnail checks, gallery,
sandbox policy and sharing controls. Return `/ideas/{id}?prototype={preview_id}` only.
The standalone file address grants access and must stay out of responses and logs.

- Show the owner that the normal prototypes branch can be copied to an ideas repository,
  including when one is selected later. Require acknowledgement at grant creation. Show
  the destination in the CLI before upload. Stop on a changed destination until the owner
  confirms it again. If an owner needs local-only storage, defer enabling this grant until
  that guarantee exists. A private viewer link alone cannot restrict Git access.
- Package only the named folder. Reject links, special files, hidden paths, traversal,
  duplicate paths and missing top-level `index.html`. Bound the request before decoding.
  Retain the 30 MiB packed and 2,000 entry limits. Add a 60 MiB expanded limit enforced
  while unpacking. Give a local dry run listing files and total size.
- Serialize concurrent publishes. Compare normalized file paths, contents and title with
  the latest revision to avoid duplicates from a second invocation. Validate before
  creating an idea. Recover an interrupted Git save using the operation ID before accepting
  a retry. Never push a partial save, leave an empty idea or create two revisions for one
  request. Keep internal recovery metadata out of the portable manifest.

## Run one saved test

### Who chooses what runs

An owner enables a repository-specific test under **Settings → Projects**. Save a name,
a pinned revision of a trusted test driver from the repository's main branch, fixed build
and test arguments, allowed project variable names and a timeout. Make every edit a new
version. The outside agent selects only the name and target. The Engine accepts no uploaded
code for execution. Start with GitHub and one repository image per run.

Check the target with the configured code host connection, including for changes created
outside Foreman. Extend the GitHub connector to confirm the head repository identity.
Require the current head of an open change from the same repository or the current main
commit. Refuse forks, unknown provenance, unpushed commits and abbreviated IDs. Fetch
through the Engine and verify the checked-out commit. Never silently substitute a newer
revision. A stacked change tests its head as pushed, including its ancestors.

### Owner decision and lifetime

1. Save the request as `awaiting_owner`. Return immediately. Link to a private Console
   page under the project. List pending requests there even if the chat link is lost.
   Expire unanswered requests after an hour. Allow one outstanding request per test and
   repository. Repeated requests for the same target return the existing request to the
   same client. Other clients get a busy response.
2. Record **Allow once** against the client, repository, target, full commit, test
   version, repository image fingerprint and variable versions. Only the signed-in owner
   can do this. Invalidate the decision on any change. Decline, expiry or revocation ends
   pending work. Recheck the displayed version on the decision itself. No action here
   authorises a merge.
3. Move through `queued` and `running`. Respect the Factory pause and capacity limits.
   Serialize use of a shared test account across clients in the project. Recheck access,
   target and configuration before starting and immediately before supplying credentials.
   If a precondition changed, stop as `stale`. If it cannot be checked, stop as `blocked`.
4. End as `passed`, `failed`, `blocked`, `stale`, `declined`, `expired` or `cancelled`.
   Mark a later change in the head separately from the historical outcome. Revocation
   cancels queued work and stops a running container. A restart with an uncertain outcome
   leaves the run blocked. Never resubmit a login on timeout, crash or lost connection.
   The owner alone can authorise a fresh attempt after resolving a block.

The status command exits successfully only for a passing run on a confirmed current
target. Return a distinct exit code for pending work or a stale result. A caller that stops
waiting can reconnect by ID. Never present a historical pass as verification of a new head.

### Where the account goes

Use the Engine's repository image and container machinery in `images.py` and `workbench.py`.
Build the pinned target as an unprivileged user in a fresh container with no test inputs.
Use a fresh runtime container with the trusted driver and only the expected build outputs.
Never run setup scripts from the proposed change with credentials. Mount no code host or
agent account, shared working copy, session API key or Docker socket. Enforce disk, memory,
time and output limits. Remove containers, vaults and temporary files on every exit and
sweep abandoned ones at startup.

Add a named lookup in `variables.py` separate from `for_turn`. Pass exactly the saved names
to the driver at runtime. Keep values out of command lines, image layers, stored container
configuration and error reports. Discard stdout, stderr, screenshots, cookies, notes and
other files. Accept only a bounded, versioned result with known milestones and reason codes.
An unexpected result or a plain zero exit without the required milestones cannot pass.

**Residual risk.** A plugin being tested can observe an authenticated session and make
network requests. Pinning the driver and filtering the output do not make hostile code safe.
Require a disposable, restricted test account and explicit trust in that revision. If the
owner cannot grant that trust, run fixtures only. Existing project variables remain available
to regular project ticket and plan turns. This proposal does not make those variables
exclusive to tests.

### First integration in the Kindle plugin

Keep Amazon-specific behaviour in the plugin repository. A separate plugin change supplies the
trusted driver and a structured result mode for `scripts/obsidian/amazon-login.mjs`. Use
the tools installed by `.factory/setup.sh`, build with `npm ci` and `npm run build`, and
exercise the built plugin through `scripts/obsidian/run.mjs` in a new vault. The existing
interactive script can save screenshots and print note paths. Disable both in this mode.

| Observation | Result to return |
| --- | --- |
| Either required project variable is missing | Block before opening Amazon. The email-only path cannot count. |
| Password rejected, unknown screen, code request or CAPTCHA | Stop immediately with a fixed reason. Hold further sign-ins for this account until the owner clears the hold. |
| Login completes but sync fails, writes no notes or shows no highlights | Fail with the last confirmed milestone. |
| Login, sync completion, a written note and its highlights are confirmed | Pass for the recorded commit. |

For tests that sign in, give the saved test a stable account identifier independent of
credential values. Reserve a persistent attempt for this project, account and commit
atomically before sign-in, across all clients and request keys. An interrupted attempt
counts. Allow one baseline and one candidate attempt on distinct commits when comparing a
change. For the same commit, return the prior outcome to its original client only if the
configuration still matches. Otherwise require owner intervention. A new client, key or
test version cannot clear a hold. No automatic retries.

## Delivery and proof

| Change | Acceptance test |
| --- | --- |
| 1. Restricted credentials, capability route and downloadable CLI | Install in a clean shell. Doctor identifies the correct repository. Exercise expiry, revocation, wrong repository, old tokens, mixed credentials and every forbidden route. Run existing token and session tests. |
| 2. Prototype publication | From a checkout with no ticket, open two revisions on a phone after sign-in. Verify private links, gallery, sandbox, sharing and module switch. Test malformed archives, concurrent retries, crash recovery and a changed mirror destination. No session or issue starts. |
| 3. Saved tests, owner decisions and disposable execution | Use a fake code host and a test driver with dummy variables. Test changed heads, forks, stale approvals, account locks, cancellation, restart and limits. Search API responses, logs, Store records outside secret storage and retained files for sentinel values. |
| 4. Kindle integration and operator guide | Simulate every row above offline. Confirm that the old email-only path cannot pass. Document setup, removal, owner decisions and resolving a hold. After explicit owner authorisation, run one real check on a trusted commit and report either the confirmed milestones or the precise gap. |

Update the relevant guides, reference and tests with each implementation change. Disable
access by revoking the client. Retain history and existing prototype revisions under their
normal access rules. No migration of existing tokens, live trial, settings change or client
installation is part of this proposal.

## Decisions for the owner before implementation

- Is a signed-in Console link sufficient for the first release? Recommended **yes**.
  The owner can already create and revoke a share link.
- Is saving each prototype series as a draft idea acceptable? Recommended **yes**.
  This keeps revision history and avoids a second gallery.
- Should a saved test be able to sign in unattended? Recommended **no** for the first
  release. Require one decision per exact revision, including main. Revisit only after
  observing how often the extra step gets in the way.
