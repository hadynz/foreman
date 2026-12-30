---
title: Sign in an agent account
covers:
  - engine/factory/accounts.py
  - engine/factory/agents/claude_code.py
  - engine/factory/agents/codex.py
  - console/src/pages/accounts.tsx
---

# Sign in an agent account

The factory drives coding-agent programs, and each needs an account to bill its use to. Two
agent programs are built in: Claude Code and Codex. You can add any number of accounts, also
several for one agent. [Accounts and usage](../concepts/accounts-and-usage.md) explains how they
are used.

Use [project variables](project-variables.md) for a test sign-in an agent needs while working.
The names that Claude Code and Codex use for their own sign-ins are reserved.

If you change the agent or kind of account in the form, paste the credential again. The form clears
it to avoid sending it to another provider.

The [run review](../concepts/accounts-and-usage.md#the-run-review) can estimate usage at API
list prices when the program reports tokens without a cost. This works with subscription
accounts and requires no additional API key.

## Before you start

- You are signed in to the Console as an owner.
- You have one of these, from the agent program's provider:
  - **an API key.** This is the simplest kind, and use is billed to the key;
  - **a subscription**, and a computer with a browser that has the agent program installed.
- For a subscription: you have read your provider's terms. They decide whether a subscription may
  be used by software that runs unattended. A company should expect to use API keys.

The **Providers** page lists accounts. The first checked provider fills Simple, Normal and
Hard in [Model routing](../concepts/sessions.md#model-routing). After a successful
check, the model picker can use the list saved by that account’s agent program. If the program
has not saved a list, the picker offers built-in suggestions. See
[Changing models between turns](../concepts/sessions.md#changing-models-between-turns).

To let [Automatic](../concepts/sessions.md#automatic-difficulty) assess implementation
tickets, put Claude Code or Codex in the Simple order. Claude Code can use either account
kind. Codex needs an API key and a specific Simple model. A Codex subscription can still
do the implementation. Each assessment can use provider allowance.

After the check, the [usage bars](../concepts/accounts-and-usage.md#remaining-allowance)
under a subscription show the percentage used. Hover over the row or focus an action to see
when each limit resets. Touch screens show the times alongside the bars. Foreman needs
both five-hour and weekly readings to compare providers. A checked account with unavailable
readings can still work in saved order.

Use the pulse icon to check an account again. This runs a small turn that uses provider
allowance. Once the answer arrives, Foreman stops the agent's program and waits for it to end. Foreman then reads the model list that the provider's program saved for the
account, so a check is also how you refresh the models offered in the picker. To remove an
account, select the trash icon and confirm.

When a provider launches a model that the picker does not list yet, press **Update models**
at the top of **Settings → Providers**. It checks every account, one after another, so it
uses a little allowance from each. On a provider's own screen it checks only that provider's
accounts. It then says how many models each provider offers and names the new ones. If no
account of a provider answers, the list stays as it was and the message says so.

To manage accounts for just one provider, open **Settings → Modules** and press the cog beside
**Claude Code** or **Codex**. The add form already has that provider selected.

## Steps

### With an API key

1. In the Console, open Settings → Providers, and press "Add an account". A form opens over the page.
2. Choose the agent, and the kind "API key".
3. Give it a label of your own if you want one, so you can tell your accounts apart. Leave it
   out and the factory names the account: see [How an account is named](#how-an-account-is-named).
4. Paste the key, and press "Add and check".
5. Wait for the account check. This can take up to a minute. The form closes if the check
   passes and explains what went wrong if it fails.

### With a Claude Code subscription

What the factory needs is an OAuth token, which Claude Code makes for you. It is not an API key
from the provider's console.

1. On a computer where you are signed in to Claude, run:

   ```sh
   claude setup-token
   ```

2. Approve in the browser when the command asks you to.
3. Look for the token in what the command prints next: one long OAuth token. It lasts about a
   year.
4. Copy that whole token, from its first character to its last, and nothing else.
5. In the Console, open Settings → Providers, and press "Add an account".
6. Choose the agent Claude Code and the kind "Subscription token".
7. Give it a label if you want one, paste the token, and press "Add and check".
8. Wait for the check.

The factory does not look at the token's shape, so it cannot tell you what a good one begins
with. Only the check shows whether it works.

### With a Codex subscription

Make a sign-in for the factory alone. Do not reuse the sign-in of a Codex you use yourself.

1. On a computer with a browser, run:

   ```sh
   mkdir ~/codex-factory && CODEX_HOME=~/codex-factory codex login
   ```

2. Sign in when the browser opens.
3. In the Console, open Settings → Providers, and press "Add an account".
4. Choose the agent Codex and its subscription kind.
5. Give it a label if you want one. Paste the whole contents of the file
   `~/codex-factory/auth.json`, and press "Add and check".
6. Delete the folder, so the sign-in is kept in one place only:

   ```sh
   rm -r ~/codex-factory
   ```

7. Wait for the check.

## How an account is named

An account with no label is named by the factory:

- **A Codex subscription** takes the email of the account you signed in with, when the sign-in
  you pasted holds it. The factory reads it from what you pasted and asks nobody.
- **Every other account** takes a plain name by agent and kind: "Claude subscription", "Claude
  API key", "Codex subscription", "Codex API key". The factory reads no name from the token of a
  Claude Code subscription.
- **A name that is taken** gets the next number: "Claude subscription 2".

## Check that it worked

- A green dot appears beside the account in **Settings → Providers**. Hover over it for the check time.
- On Home, the readiness line "An agent account answers" is gone.

## What can go wrong

- **The check fails.** The account says why, in the agent program's own words. A key may be
  mistyped, used up or revoked. A token may have run out. Add the account again with a fresh one.
- **Claude Code refuses a subscription's sign-in.** What you pasted may be an API key, or only
  part of the token. Run `claude setup-token` again and paste the whole OAuth token it prints.
- **An account's name cannot be changed.** Remove the account and add it again with the label
  you want.
- **The check is refused because agent sessions cannot run.** The check runs the agent program in
  a container, as a session does. See [Install on a Linux server](install.md).
- **A Codex subscription stops working.** Codex renews a sign-in about weekly, and each renewal
  ends older copies of it. If the same sign-in is also used somewhere else, one of the two stops
  working. That is why the factory gets a sign-in of its own, and why you delete the folder.
- **An account cannot be removed.** A session is using it. Wait for the session to end.
- **An account hits its usage limit.** The factory holds it until the limit resets and uses
  another account meanwhile. Add a second account if work must not wait.
- **The check costs a little.** It runs one tiny real turn, since nothing less shows that the
  account works.
- **What has been run for real.** A real Claude Code account has been added and has shipped a
  ticket. Codex has been run against the real program with made-up credentials only, never with
  a real account.
