---
title: Receive events and use the API
covers:
  - examples/receive_events.py
  - engine/factory/api/addresses.py
  - engine/factory/outbound.py
  - engine/factory/tokens.py
---

# Receive events and use the API

## Try a local receiver

This example uses Python 3 and a development Engine running directly on the same machine.
Inside a container, a loopback address belongs to that container. For a separate receiver
use an HTTPS address reachable from the Engine. Use a receiver you trust with ticket titles.

1. In **Settings → Integrations → Outgoing webhooks**, choose **Add an address**. Enter
   `http://127.0.0.1:8765/events`. Select the event for a ticket changing state.
   Check the [example body](../reference/events.md) shown before saving.
2. Add the address. Copy its signing key now. You will only see it once.
3. From the clone, run the [example receiver](../../examples/receive_events.py) and paste the
   key at its prompt.

   ```sh
   python3 examples/receive_events.py
   ```

4. Start a draft ticket. The receiver prints the JSON, and Settings shows a successful delivery
   with HTTP 204. Stop the receiver with Ctrl+C and remove the address when finished.

To hear when a change needs a retry, select **Verification is on hold in Checks**.
The ticket stays in Checks, so a subscription to state changes alone misses the hold.
Open the ticket to retry as an owner.

For **Foreman updated**, expect the ticket, project and repository fields to be null.
The path is `/setup/about`. The event goes out only after a successful install.

For your own receiver, calculate HMAC-SHA256 over the exact bytes of the POST body using the
signing key as UTF-8 text. Compare `sha256=` followed by the lowercase hex digest with
`X-Foreman-Signature` using a constant-time comparison before parsing the JSON. A signature
proves authenticity, not freshness. Check the event time and handle duplicates before taking
an irreversible action. Return a 2xx response promptly. Redirects count as failures.

## Read tickets from a script

1. Open **Settings → Integrations → API tokens**, choose **Make a token**, name the script and choose **Read**.
   Copy the token once and save it in your secret manager.
2. Set CONSOLE to your private Console URL without the trailing slash. Supply TOKEN from your
   secret manager. Use HTTPS outside local development. Keep the Console private.
3. Send the token in the Authorization header. No browser cookie is needed.

   ```sh
   curl --fail --header "Authorization: Bearer $TOKEN" "$CONSOLE/api/tickets"
   ```

For a script that files tickets, issue a separate **Read and write tickets** token. Look up
the project id with `GET /api/projects`. Replace 1 below with that id. For a project with
several repositories also include the repository id as the JSON field named repo_id.

```sh
curl --fail --header "Authorization: Bearer $TOKEN" --json \
  '{"project_id":1,"title":"Update the guide","wanted":"Document the new shortcut.","start":false}' \
  "$CONSOLE/api/tickets"
```

This creates a draft. Check the ticket and the token's last use. A 401 means the credential
was missing or invalid. A 403 means the request was refused. Approval always needs the owner.
Select the trash icon beside the token and confirm to revoke it.
