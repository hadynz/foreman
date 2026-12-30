<!-- Written from the code by `python -m factory.docs write`, run in `engine/`. Do not edit this page: change the code, then run that command. -->

# Outbound events

The examples below are the previews shown in Settings. Each delivery is one JSON object.
Times are UTC. A field with no value is null. Paths are relative to your Console.
See [Receive events](../guides/receive-events.md) for how to check the signature.

## An agent asks you something

```json
{
  "kind": "question",
  "at": "2026-12-21T14:30:00Z",
  "key": "T-42",
  "title": "Show the next watering day",
  "project": "Garden",
  "repository": "garden/calendar",
  "state": "needs_owner",
  "sentence": "An agent asks you something",
  "path": "/tickets/42"
}
```

## An agent left you a choice

```json
{
  "kind": "choice",
  "at": "2026-12-21T14:30:00Z",
  "key": "T-42",
  "title": "Show the next watering day",
  "project": "Garden",
  "repository": "garden/calendar",
  "state": "working",
  "sentence": "An agent left you a choice",
  "path": "/tickets/42"
}
```

## A change waits for your approval

```json
{
  "kind": "approval",
  "at": "2026-12-21T14:30:00Z",
  "key": "T-42",
  "title": "Show the next watering day",
  "project": "Garden",
  "repository": "garden/calendar",
  "state": "approval",
  "sentence": "A change waits for your approval",
  "path": "/tickets/42"
}
```

## Verification is on hold in Checks

```json
{
  "kind": "verification",
  "at": "2026-12-21T14:30:00Z",
  "key": "T-42",
  "title": "Show the next watering day",
  "project": "Garden",
  "repository": "garden/calendar",
  "state": "checks",
  "sentence": "Verification is on hold in Checks",
  "path": "/tickets/42"
}
```

## A session stopped and needs you

```json
{
  "kind": "stopped",
  "at": "2026-12-21T14:30:00Z",
  "key": "T-42",
  "title": "Show the next watering day",
  "project": "Garden",
  "repository": "garden/calendar",
  "state": "needs_owner",
  "sentence": "A session stopped and needs you",
  "path": "/tickets/42"
}
```

## A change merged

```json
{
  "kind": "merged",
  "at": "2026-12-21T14:30:00Z",
  "key": "T-42",
  "title": "Show the next watering day",
  "project": "Garden",
  "repository": "garden/calendar",
  "state": "done",
  "sentence": "A change merged",
  "path": "/tickets/42"
}
```

## An account hit its usage limit

```json
{
  "kind": "limit",
  "at": "2026-12-21T14:30:00Z",
  "key": "T-42",
  "title": "Show the next watering day",
  "project": "Garden",
  "repository": "garden/calendar",
  "state": "working",
  "sentence": "An account hit its usage limit",
  "path": "/tickets/42"
}
```

## Something failed after a merge

```json
{
  "kind": "after_merge",
  "at": "2026-12-21T14:30:00Z",
  "key": "T-42",
  "title": "Show the next watering day",
  "project": "Garden",
  "repository": "garden/calendar",
  "state": "done",
  "sentence": "Something failed after a merge",
  "path": "/tickets/42"
}
```

## A run review finished

```json
{
  "kind": "review",
  "at": "2026-12-21T14:30:00Z",
  "key": "R-42",
  "title": "Run review, 2026-12-21",
  "project": "Garden",
  "repository": "garden/calendar",
  "state": "done",
  "sentence": "A run review finished",
  "path": "/tickets/42"
}
```

## A repository's image could not be built

```json
{
  "kind": "image",
  "at": "2026-12-21T14:30:00Z",
  "key": null,
  "title": null,
  "project": "Garden",
  "repository": "garden/calendar",
  "state": null,
  "sentence": "A repository's image could not be built",
  "path": "/setup/projects/3"
}
```

## Foreman updated

```json
{
  "kind": "update",
  "at": "2026-12-21T14:30:00Z",
  "key": null,
  "title": null,
  "project": null,
  "repository": null,
  "state": null,
  "sentence": "Foreman updated",
  "path": "/setup/about"
}
```

## A ticket changed state

```json
{
  "kind": "ticket_state",
  "at": "2026-12-21T14:30:00Z",
  "key": "T-42",
  "title": "Show the next watering day",
  "project": "Garden",
  "repository": "garden/calendar",
  "state": "working",
  "sentence": "A ticket changed state",
  "path": "/tickets/42"
}
```
