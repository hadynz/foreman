---
title: The public address
terms:
  - Public address
  - Incoming notification
  - Delivery
covers:
  - engine/factory/modules/github/hooks.py
  - engine/factory/hooks.py
---

# The public address

## What it is

- The **public address** is an https address you bring and point at one path of the factory:
  `/hooks/`. Incoming notifications arrive there. Neither the Console nor a prototype is ever
  served there.
- An **incoming notification** is a message from a code host or a ticket source to the factory,
  saying that something changed. The factory takes it as a reason to look, never as the truth.
- A **delivery** is one incoming notification as its sender records it: what was sent, when, and
  what came back.

A public address is optional. Without one, the factory asks GitHub what changed, on a timer.

## Why it exists

A factory on a private network cannot be reached from outside. So by default it asks: a
repository's issues every minute, the checks of waiting changes every twenty seconds. That loses
nothing but a little time.

With a public address GitHub tells the factory at once, and the factory asks less often. Only one
path is public, and it can do one thing: make the factory look. The Console stays private.

## How it works

1. **You bring the address.** You set up a tunnel or a reverse proxy yourself, and point it at
   the `/hooks/` path of the factory's port. The factory makes no tunnel.
2. **You tell the factory the base address**, such as `https://factory.example.com`, in the
   Console under Settings, Public address. It must be https.
3. **The factory sets the address on its GitHub App**, with a secret.
4. **GitHub sends a notification** when an issue, a pull request, a check or a push changes.
5. **The factory checks the notification's signature** against the secret, keeps when it arrived,
   and answers at once. A notification with a wrong signature is refused, and the refusal never
   says why.
6. **The factory looks.** It asks GitHub for the current state, with the same code its timers
   use. Nothing in the notification is acted on. A forged or repeated notification can only cause
   a look.
7. **The timers stay on, slower.** While notifications arrive and the checks below pass, the
   timers run at a slower pace. A tunnel that breaks later costs you a delay and no work.

| What the factory asks for | Usual pace | While notifications arrive |
| --- | --- | --- |
| A repository's issues | Every minute | Every ten minutes |
| The checks of changes that are waiting | Every twenty seconds | Every two minutes |
| What runs after a merge, while it is watched | Every thirty seconds | Every five minutes |

Three checks say whether the address works. Each is one line in the Console:

1. **The address leads to this factory.** The factory calls its own public address and checks
   that the call came in at its own door. When it fails, the line names the fault: the name does
   not resolve, the certificate is not valid, a different server answered, a login page answered
   instead, it answered with an error, or it timed out.
2. **GitHub can get through.** A login wall in front of a tunnel may let your server in and keep
   GitHub out. So the factory reads GitHub's own record of its newest deliveries.
3. **Notifications are arriving.** When the last one arrived.

The factory runs the first two checks again every ten minutes.

## What you set up

- A tunnel or a reverse proxy with a public https address, passing the `/hooks/` path on to the
  factory and nothing else.
- The address, in the Console.
- On the GitHub App's settings page, the tick boxes GitHub's API cannot set.

[Set a public address](../guides/set-a-public-address.md) takes you through all three.

## What can go wrong

- **GitHub's API cannot switch an App's notifications on, or choose its events.** For an App made
  before you set an address, the second check says exactly what to tick on the App's settings
  page, and links to it.
- **GitHub has no test notification for an App.** The first real event shows in the list. You can
  also have GitHub send its newest delivery again.
- **Clearing the address does not tell GitHub.** GitHub goes on sending to the old address until
  you untick Active on the App's settings page. Nothing arrives.
- **Nothing limits how often the public path may be called.** A call without a good signature
  does nothing but be refused.
- **A notification larger than 5 MB is refused.** It is lost as a notification, and a timer finds
  the change.
- **A public address does not put the Console on https.** So it does not give you notifications
  pushed to a phone.
- **Do not make the Console public along with it.** Pass on the one path only.
- **What has been run for real.** None of this has been run against GitHub or over a real tunnel.
  It was written from GitHub's documentation and tested against stand-ins. Whether GitHub accepts
  an App described with events while its notifications are off is not known.
