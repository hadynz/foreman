# Instructions for agents

How to set up a working copy and run the checks is in the [README](README.md#work-on-it) and
[CONTRIBUTING.md](CONTRIBUTING.md#which-tests-to-run-when). This file adds the steps of a commit and
a push that a change is most often sent back for.

## Before each commit: decide about the documentation

A written page under `docs/concepts/` or `docs/guides/` lists the code it describes in its `covers`.
When a commit changes covered code, the "Engine tests" check fails unless, in the same change, the
page changed too, or that commit's message says why no page had to change. The rule is in
[Every written page names the code it describes](docs/README.md#every-written-page-names-the-code-it-describes).

Decide while you write the commit, because once it is pushed you cannot change its message:

- **Update the page** when the change alters what an owner sees, sets or does, or makes a sentence
  of the page untrue. For example, a commit to `engine/factory/sessions.py` that changes when a turn is
  stopped also updates the list "Limits that end or hold a turn" in `docs/concepts/sessions.md`, in
  that commit or a later one of the same change.
- **Write a `Docs-unchanged:` line** only when nothing an owner sees or does changed, and say what
  changed instead. It goes in the message of the commit that changed the code, in a line of its
  own. For example:

  ```
  Read the queue in one query

  Docs-unchanged: the queue is read in one query now; nothing an owner sees changed
  ```

Never add the line by default, and never with a reason that is not true of that commit. A
`Docs-unchanged:` line in a later commit does not clear an earlier one. Once a commit without the
line is pushed, the only way to clear it is to update the page.

## Before each push: run the check the pipeline runs

From `engine/`, after `uv sync`:

```sh
git fetch origin main && uv run python -m factory.docs stale origin/main..HEAD
```

This is the command the pipeline runs on a pull request, over the same commits: those of your branch
that `main` does not have, without merges. It takes about a second. It prints each page that is
behind, the commits and files that made it so, and each `Docs-unchanged:` reason it accepted. It
exits 0 when no page is behind. When it names a page, read the page, then either update it or, for a
commit not yet pushed, add the reason to that commit's message. Fetch first: an old `origin/main`
puts commits of `main` in the range that the pipeline leaves out.
