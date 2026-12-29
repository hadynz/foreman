---
title: Set a public address
covers:
  - engine/factory/modules/github/hooks.py
  - engine/factory/hooks.py
  - console/src/pages/public-address.tsx
---

# Set a public address

By default the factory asks GitHub what changed, on a timer. With a public address, GitHub tells
the factory at once. This is optional: without it you lose nothing but a little time.
[The public address](../concepts/public-address.md) explains how it works.

Only one path of the factory becomes public: `/hooks/`. The Console stays private.

## Before you start

- GitHub is connected: [Connect a repository](connect-a-repository.md).
- You can set up a tunnel or a reverse proxy that gives you a public https address with a valid
  certificate. The factory makes no tunnel.

## Steps

1. **Point a public https address at the factory's `/hooks/` path.** In your tunnel or reverse
   proxy, pass requests for `/hooks/` and everything under it on to the factory's port, 8080
   unless you changed it. Pass on nothing else. Put no login page in front of that path: it needs
   no sign-in, because every notification's signature is checked.

2. **Tell the factory the address.** In the Console, open Settings, Public address. Enter the base
   address, such as `https://factory.example.com`, and press Enter or leave the field: that saves
   it. It must start with `https://`, and hold no user name, password, query or fragment.

3. **Read the first check: the address leads to this factory.** If it fails, the line names the
   fault. Fix the tunnel or the proxy, and the factory tries again within ten minutes.

4. **Tick what GitHub's API cannot set.** For a GitHub App that was made before you set an
   address, the second check says what is missing and links to the App's settings page. There:
   - under Webhook, tick **Active**;
   - under Permissions & events, subscribe to the events the check names: Issues, Issue comment,
     Pull request, Check run, Check suite, Workflow run and Push.

   GitHub's own guide is
   [Using webhooks with GitHub Apps](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/using-webhooks-with-github-apps).

5. **Cause one real event.** GitHub has no test notification for an App. Comment on an issue of
   a repository you added, or use "Send the newest again" in the Console.

## Check that it worked

In **Settings → Public address**, select the pulse icon beside **Checks** to run the checks
again. Look for all three results below.

1. The address leads to this factory.
2. GitHub can get through. The list of recent deliveries shows the newest one as delivered.
3. Notifications are arriving, with the time the last one arrived.

The connection then says that it is notifying, and its timers run at the slower pace.

## To turn it off

1. Clear the address in the Console. The factory goes back to asking on a timer.
2. On the GitHub App's settings page, untick **Active**. Clearing the address does not tell
   GitHub, which otherwise keeps sending to the old address.

## What can go wrong

- **"A login page answered instead."** Something in front of the path asks for a sign-in. Take
  it away for `/hooks/` only.
- **The first check passes and the second fails.** Your server can reach the address and GitHub
  cannot. A login wall or a firewall rule lets one in and keeps the other out.
- **The second check says events are missing.** Tick them, as in step 4.
- **Nothing has been sent yet.** The checks pass only once a real event arrived after the address
  was set. Cause one, as in step 5.
- **The tunnel breaks later.** The factory notices within ten minutes and its timers go back to
  their usual pace. You lose a delay, and no work.
- **You made the whole factory public by mistake.** Pass on `/hooks/` only. The Console is served
  over plain http behind your proxy and must stay on a private network.
- **It does not give you notifications on a phone.** Those need the Console itself on https,
  which this does not do.
- **What has been run for real.** None of this has been run against GitHub or over a real
  tunnel. It was written from GitHub's documentation and tested against stand-ins. A GitHub App
  that the factory creates while an address is already set is described with its events chosen
  and its notifications on, and that description has never been sent to GitHub.
