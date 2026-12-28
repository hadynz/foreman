<!-- Written from the code by `python -m factory.docs write`, run in `engine/`. Do not edit this page: change the code, then run that command. -->

# Labels on issues

Where the factory takes tickets from a repository's issues, it makes these labels on that repository. You choose them from GitHub's list and never type one. [Tickets and their states](../concepts/tickets.md) says how they are used.

## Your labels

The factory reads these. It writes one only when you set the same thing in the Console.

| Label | What it says |
| --- | --- |
| `difficulty:simple` | Use the simple route, optionally restricted by an agent label. |
| `difficulty:normal` | Use the normal route, optionally restricted by an agent label. |
| `difficulty:hard` | Use the hard route, optionally restricted by an agent label. |
| `difficulty:premium` | Use the premium route, optionally restricted by an agent label. |
| `foreman` | Include this issue in Foreman, even while it is a draft. |
| `ready` | Import and queue for the sole assignee when an owner adds it. |
| `approval` | I approve this change myself before it merges. |
| `priority` | Ahead of everything else in the queue. |
| `prototype` | Show me a prototype and wait for my answer before any code. |
| `agent:<name>` | The agent this ticket's sessions use. |
| `model:<id>` | The model this ticket's sessions use. |
| `level:<level>` | The reasoning level this ticket's sessions use. |

### What a pick's labels can name

A label's name holds at most 50 characters. Available reasoning levels depend on the model. The table lists built-in choices. The Console also shows models and reasoning levels from checked accounts.

| Agent | Its label | Models | Reasoning levels |
| --- | --- | --- | --- |
| Claude Code | `agent:claude` | `model:fable`, `model:opus`, `model:sonnet`, `model:haiku`, `model:claude-opus-5-5`, `model:claude-sonnet-5-5`, `model:claude-fable-5-2`, `model:claude-haiku-5-5`, `model:claude-opus-4-6`, `model:claude-sonnet-4-6`, `model:claude-haiku-4-5` | `level:low`, `level:medium`, `level:high`, `level:xhigh`, `level:max` |
| Codex | `agent:codex` | `model:gpt-6.3-astra`, `model:gpt-6.2-sol`, `model:gpt-6.1-terra`, `model:gpt-6-luna`, `model:gpt-6.2-astra`, `model:gpt-6.1-sol`, `model:gpt-6-astra`, `model:gpt-6-sol`, `model:gpt-5.5`, or a custom `model:<id>` | `level:minimal`, `level:low`, `level:medium`, `level:high`, `level:xhigh`, `level:max`, `level:ultra` |

An owner can choose one difficulty and optionally restrict it to one provider with `agent:`. Use model and level labels only for an exact pick. Foreman writes only explicit choices to issues. Conflicting or unverified routing changes leave the previous choice in place.

With a difficulty, an unknown agent blocks the change so a misspelled restriction cannot widen the route. Without a difficulty, a label that starts with `agent:` and names no installed agent, or starts with `level:` and names no recognised level, is not a pick label. The factory takes it for another system's: it does not read it, does not take it off the issue and says nothing about it. A `model:` label is always read as a pick label. When it names a model its agent does not offer, the ticket explains why it cannot use that model.

## The factory's labels

The factory writes exactly one of these on an issue, to show where the ticket stands. It never reads it back. A draft and a closed ticket show none.

| Label | What it says |
| --- | --- |
| `state:up-next` | Queued. It starts when a slot is free. |
| `state:working` | An agent is working on this. |
| `state:needs-owner` | Waiting for the owner. See the newest comment. |
| `state:checks` | A change is open and its checks are running. |
| `state:approval` | A change is waiting for the owner's approval. |
| `state:done` | Done. |
| `state:shelved` | This idea is shelved until the owner resumes it. |
