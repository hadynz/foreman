---
title: Set a project’s environment variables
covers:
  - console/src/components/project-variables.tsx
  - console/src/pages/projects.tsx
  - engine/factory/api/console.py
  - engine/factory/variables.py
  - engine/factory/sessions.py
  - engine/factory/procs.py
---

# Set a project’s environment variables

Use a project variable when an agent needs a value such as a test account sign-in.
**Every agent working on the project can read it.** Use a test account with limited access.
Keep production credentials out of the factory.

## Add a variable

1. In **Settings → Projects**, open the project and find **Environment variables**.
2. Select **Add variable**. Enter a name such as `TEST_API_KEY`. Use letters A–Z or a–z,
   digits and underscores. Start with a letter or underscore.
3. Type or paste the value as it is, including any spaces, quotes, dollar signs, equals
   signs and line breaks. **Show** lets you check your entry before you save.
4. Select **Add variable**. Check the name and change time in the list. The Console and
   its API never show a saved value.

In a ticket, give the agent the name alone. For example, “Use `TEST_API_KEY` to check
the test account. Report whether it worked without printing the key.”

## Replace or remove it

Select the pencil beside the name, enter the new value and select **Replace value**.
The field always starts empty. To delete the variable, select the trash can and confirm
with **Yes, remove**. Removing a project also deletes its variables.

Changes reach [sessions](../concepts/sessions.md#project-environment-variables) on their
next turn, across all repositories in the project. A running turn keeps what it started
with. **Retry verification** in Checks starts no agent turn, so it cannot test a change
to an agent’s variables. If a credential was exposed, revoke it at its source too.

## If a name is refused

Choose a different name if Foreman, Docker or an agent program needs it. For example,
`PATH`, `HOME`, names beginning with `FACTORY_`, `GIT_` or `DOCKER_`, and agent sign-in
names are reserved. If the name already exists, use the pencil to replace its value.
