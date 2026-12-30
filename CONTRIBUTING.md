# Contributing to Foreman

## Report a problem or suggest a change

For a security problem, [report it privately](SECURITY.md). For other bugs, open
an issue with your Foreman version, how you installed it, the steps to reproduce
the problem, what you expected and what happened. Use sample data and remove
credentials, setup codes, private addresses and personal details from logs and screenshots.

For a feature request, describe the task you're trying to complete and where you
get stuck. For a large change, discussing the approach in an issue first can save
you work. Opening an issue doesn't automatically start an agent.

## Send a pull request

1. Fork the repository and create a branch from the latest `hadynz/foreman` `main`.
2. Keep the change focused. For a bug fix, add a test that reproduces the problem.
   If the change affects how someone uses Foreman, update the [documentation](docs/README.md).
3. Run the [checks for the area you changed](#which-tests-to-run-when).
4. Open a pull request against `hadynz/foreman` on `main`. Link the issue if there
   is one. Explain what changed, how you tested it and which checks you couldn't run.
   For a visible change, include a screenshot or recording using sample data.

A maintainer may need to approve a workflow run from a fork. Pull request checks
build images locally on GitHub's runners. They never publish them.

## Development tools

Install uv, Node 24, pnpm and Git. You also need
`ssh-keygen` (Debian's `openssh-client`) for the tests of connected machines. An agent's session
gets `ssh-keygen` from the repository's setup script, `.factory/setup.sh`. The script also installs the
system libraries and fonts that Playwright's Chromium needs for `pnpm test` in `console/`.

## The checks

In `engine/`, after `uv sync`:

```sh
uv run ruff check .                                     # lint
uv run pytest -m "not whole_factory"                    # the fast tests
uv run pytest -n auto                                   # every test, in several processes at once
uv run python -m factory.docs write                     # write the reference pages again from the code
uv run python -m factory.docs stale origin/main..HEAD   # the pages that fell behind their code
```

In `console/`:

```sh
pnpm install && pnpm build                              # the Console: its types, then its build
```

What the two docs commands look for is in
[the documentation's own page](docs/README.md#how-these-pages-stay-current).

## Checking modules

Each whole-factory test has a module mark. Select one area with
`uv run pytest -m "whole_factory and module(name='machines')"`. Other names are `browser`,
`ideas`, `reviews` and `core`. The core selection includes shipping with all four switches off.
The API and provider contract tests are fast tests. In the Console, run `pnpm test` after
building to exercise the owner journeys with a real development Engine and Playwright.

### Repeat the evidence review

After building the Console and installing Playwright's Chromium, run this from `engine/`
with a fresh output folder outside the repository.

```sh
export FACTORY_SHOTS="$(mktemp -d)"
echo "$FACTORY_SHOTS"
uv run pytest -v tests/test_evidence_journey.py
unset FACTORY_SHOTS
```

The second command prints the folder to open after the run.
Both runs use local git, a development Engine, a scripted agent and a stand-in code host.
They simulate refused uploads without a token and accepted uploads with one. The folder
holds the CLI transcripts, the generated change text in both cases, selected ticket fields,
phone and desktop pictures and a recording of the review through approval and reopening.
Only the upload case drives the Console through the owner decision. Without the variable
the Engine suite uses its usual stand-in media and drives both reviews over HTTP.
All samples are synthetic. Keep the output out of commits.

### Actions in Settings

Use `RowButton` from `console/src/components/ui/row-button.tsx` for repeated row actions.
Give each button an accessible name with its target, such as “Check kitchen”. The same
name appears on hover and keyboard focus unless a longer hint explains a consequence.

Use the pulse for checks, the pencil for edits and the cog for configuration. Use
`Remove` from `components/setup.tsx` for the trash icon and confirmation. Use `unlist`
(×) when removing an entry from an order leaves the underlying resource intact.
Keep primary actions, form buttons and operations that need explanation labelled.

Keep warnings, failures and actions visible. Secondary times can appear on hover
and keyboard focus if the row keeps its layout and shows them on touch screens.

### Saying that an action worked

An action that changes something says so, on the page, in words: "Comment sent.", "Ticket closed." Do not leave
the person to infer it from the state changing. Pass the words as the second argument of `run` from
`useRequest` (`send.run(work, "Comment sent.")`), or as `done` of a `Confirm` dialog. They show in the one green
box, `ConfirmationSlot` in `console/src/components/confirmation.tsx`, until the person dismisses it, does
something else, or leaves the page. The page frame and Settings have a slot at the top. A page puts a
`<ConfirmationSlot />` of its own beside its main actions, and the frame's then stands down. A setting that saves
itself keeps its "Saved" mark in the row. A refusal is not a confirmation: it stays an error `Alert`.

### Showing usage for another agent

The provider account list and Agents page share `ProviderAccountRow`. An agent adapter
supplies data, never a custom row. Register a logo once in `console/src/components/provider-icon.tsx`
to use it there, in model labels and in the picker. Without a logo the Console shows the
provider name and a generic icon.

For a subscription, return readings from `read_allowance(account, place)`, `AccountCheck.allowance`
or the `AllowanceRead` turn event. Use `factory.agents.allowance.window` to normalize the used
percentage and UTC reset time. Omit missing readings. Idle checks must send no model prompt.
The default window IDs are `five_hour` and `seven_day`. For a different plan, declare the
windows in display order on the adapter. A daily allowance could use the following declaration.

```python
allowance_windows = {"day": "Daily requests"}
```

Report `day` as the window ID. The Engine accepts only declared IDs and supplies the labels.
The Console applies the same meter, reset time, warnings and unavailable state to every row.
Routing uses saved order when the window sets differ from the standard pair.
See `engine/tests/test_allowance.py` and `console/scripts/picker.test.mjs` for examples.

### Adding or removing a built-in

Start with Run Review in `engine/factory/modules/reviews/`. A package declares one
`MODULE` in its initializer. Keep imports there light because settings and the read-only
installer use the catalog too. The Engine calls the registered work in the foreground or
beside its loop. A package with routes provides `routes.mount` and lists its route prefixes.
Use the supplied owner dependency for Console calls and the supplied session lookup for
agent commands. The core owns authentication, approval, the push gate and store migrations.

The matching `console/src/modules/<name>/index.tsx` exports the built-in screens and actions.
Only code shipped in the checkout is discovered. A server cannot give the Console code to run.
Keep shared data readable if a package is left out. A store can outlive the current build.

Run `python -m pytest tests/test_module_removal.py` in `engine/` to exercise reduced distributions.
Each case makes its own copy, omits the named packages, starts a server and ships a ticket.
In `console/`, `node --test scripts/module-build.test.mjs` checks the reduced Console builds
and opens one in Chromium. CI runs this test with the production build.

## Which tests to run when

Most tests are fast: together they take about a minute, or half that in several processes at
once. A test marked `whole_factory` starts a whole factory: a real server, real git and a fake
agent's session. Those take seconds each, and most of the time. Every test that uses the `live` fixture gets the mark by itself.

- **While you work:** the fast tests, and every test of the area you are changing. A test file is
  named after the code it tests. For `engine/factory/delivery.py`:

  ```sh
  uv run pytest -m "not whole_factory"
  uv run pytest tests/test_delivery.py
  ```

- **After changing only pages under `docs/`:** the docs tests are enough.

  ```sh
  uv run pytest tests/test_docs.py
  ```

- **Once, when you are done:** lint, and every test, in several processes at once.

  ```sh
  uv run ruff check . && uv run pytest -n auto
  ```

- **A test that passes alone and fails among the others** shares something with another test: a
  port, a file, a clock, a value kept in a module. Find it and take it away. Do not run the test
  again and hope. A test waits for the state it needs (`live.wait`); it never sleeps and assumes.

- **A new test uses the lightest fixture that does the job.** `client` and `owner_client` call
  the Console's routes with nothing behind them. `desk` is a factory in development mode with
  nothing running. `live` is the whole factory: only for a test about a session, the Engine's
  loop or a real server.

- **A new test that needs a store takes it from the `store` fixture**, or from `migrated_store` in
  `tests/conftest.py`: a copy of one store migrated once in each test process. Applying every
  migration again takes a tenth of a second, and there are hundreds of tests. The stores of a test
  process never wait for the disk (`_store_writes_stay_in_memory`): with several processes at once,
  that wait made the tests queue for the disk and run slower than one at a time.

When the pipeline runs the Engine tests, it uses several processes and lists the
15 slowest tests in its log. Three tests need a Docker daemon and the factory's
images. They are skipped when those are unavailable.

### Which checks run in Actions

Console and docs changes still run the Console build, Engine lint, docs check and
secret scan. They can skip Engine pytest. PRs always build the main image.
Changes confined to those two trees and `engine/` can skip the browser image
and the workbench image, except that the workbench copies `engine/factory/cli.py`.
Update `.github/scripts/checks_scope.py` when Docker inputs or test dependencies
change. Other paths run all checks. Publishing is off by default. When enabled, a push to main builds and publishes
all three images after checks pass. See [Publish the images](docs/guides/publish-the-images.md).
