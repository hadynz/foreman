---
title: Outbound events and API tokens
covers:
  - engine/factory/api/addresses.py
  - engine/factory/outbound.py
  - engine/factory/tokens.py
  - engine/factory/api/__init__.py
  - engine/factory/outbox.py
---

# Outbound events and API tokens

## What it is

An event tells a receiver you choose that something happened. An API token lets a script read
the factory's record or work on tickets. You can use either on its own.

## Why it exists

A chat room can hear when a change needs approval without a sign-in. A dashboard can read the
ticket list without permission to change it. Give a script that files tickets its own token so
you can see when it last ran and revoke access separately.

## How it works

Each address gets its own signing key. The Engine saves a copy of the event when it records
the change. Delivery runs separately from the work queue. Muting a notification on your phone
has no effect on event delivery. A ticket changing state is also an event. Outbound delivery works even in a build without
Web push. In that build, notifications waiting for push stay in the store.

The [event reference](../reference/events.md) shows the fields. A sentence describes the kind
of event. The receiver gets ticket titles and project and repository names. Keep secrets out
of those names and titles. The Engine leaves out session output, credentials and its Console
address. A path such as `/tickets/42` is relative to your Console.
The **Verification is on hold in Checks** event opens the ticket. A hold keeps the
ticket in Checks until an owner retries or the change moves on the host. API tokens
cannot retry verification or approve a merge.

The **Foreman updated** event opens **Settings → About** and has no ticket, project or repository.

A read token can read tickets, projects, the overview, activity, cost and after-merge results.
Read and write tickets adds filing, editing, commenting, answering questions, starting and
closing tickets. These edits sync to GitHub Issues when issue sync is enabled for the
repository. Starting work can spend money. The usual rules for automatic merges still
apply. Neither token can approve or merge a change, change settings or manage the factory.
Scripts receive the original attachment list without the private [evidence](evidence.md)
capture details or comparison links, including when a write returns the ticket.
Ticket activity can include owner replies and model selections for earlier turns. Give read
access only to people or services that may see that history.
Only a hash of the API token is stored. The Engine must keep the signing key to sign deliveries.

## What you set up

Use **Settings → Integrations → Outgoing webhooks** to choose an address and preview the events.
Use **Settings → Integrations → API tokens** to give a script access. [Try a receiver and a script](../guides/receive-events.md).

## What can go wrong

A delivery that times out may have reached the receiver. Make repeated deliveries harmless.
The Engine retries with longer waits and gives up after about an hour. Check the last attempt
and time beside the address. Removing it stops future deliveries and retries. An attempt already
under way can still arrive.

If a key or token is lost or exposed, remove the entry and make another. Removing a token
blocks the next request. Work it already started continues.
