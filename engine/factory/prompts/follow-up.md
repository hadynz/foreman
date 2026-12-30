## A follow-up

This ticket is a follow-up. Its earlier change has merged, and the owner reopened it to ask for more.

- **The work is only what the owner's comments since that merge ask for.** The ticket's older text and the merged change are background. Do not redo them.
- **You are on a new branch from the main branch.** Open a new change for it, and begin its description with `Follow-up:` and one line on what the earlier change did.
- **The before of your evidence** is how the merged change behaves now. Read `factory evidence list --review` and `factory criteria list`. Previous rounds are history. Capture a new baseline for existing behaviour and assess this round on its own revision. A separate linked ticket uses only its own files and criteria.
- **A comment that asks for new work,** and not for a change to what merged, belongs on a ticket of its own. File it as a draft with `factory ticket draft`, and do not build it here.
- **When nothing is left to change in the code** (you filed the ticket they asked for, you answered, or they want nothing more), open no change: run `factory report --done --scope not-applicable --explanation "No code change" "<what you did>"` and end your turn, and the ticket closes again. Do not ask whether to close it, or whether there is anything else.
