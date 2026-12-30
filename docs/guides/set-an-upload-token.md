---
title: Set an upload token
covers:
  - engine/factory/modules/github/connection.py
  - engine/factory/modules/github/uploads.py
  - engine/factory/connections.py
  - engine/factory/evidence.py
  - console/src/pages/connections.tsx
---

# Set an upload token

With an upload token, the pictures and recordings an agent attaches are shown in the pull request
itself. Without one they are still listed there with their captions, and you see them on the
ticket in the Console. This is optional. [Evidence](../concepts/evidence.md) explains how it works.

The token changes which files appear on GitHub. Capture details, comparison links, reuse
explanations, [evidence gaps and scope](../concepts/evidence.md#evidence-gaps),
criteria and [assessments](../concepts/evidence.md#assessments) stay private
either way. Linking an agreed design never uploads the prototype or its adjustments.
Explaining reuse never uploads a file again. Keep private information out of
files, names and captions. The same applies to the agent’s change description and
report words. A private assessment belongs in the Console even when uploads are off.

The token is needed because GitHub takes an upload from a person's token and refuses one from a
GitHub App, which is what the factory signs in as. Importing issues, assigning work and posting comments
use the App and work without an upload token. The App also reads failed check logs and
looks up who closed a pull request without merging it.

This is a GitHub credential. A [Console API token](../concepts/integrations.md) cannot upload
pictures to GitHub.

## Before you start

- GitHub is connected: [Connect a repository](connect-a-repository.md).
- You have a GitHub account that can push to the repositories the factory works on. GitHub's own
  page says so: [Attaching files with GitHub CLI](https://docs.github.com/en/github-cli/github-cli/attaching-files-with-github-cli).

## Steps

1. **Make a personal access token on GitHub**, on the account that can push to those
   repositories. GitHub's guide is
   [Managing your personal access tokens](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens).
   Give it an expiry date.

2. **Choose what the token may do.** GitHub documents only that the account needs push access.
   Which permission of a token the upload asks for is not in GitHub's documentation, and it was
   not established here. So start small and widen only if the upload is refused:
   - a fine-grained token, limited to the repositories the factory works on, with the repository
     permission Contents set to read and write, which is the permission that lets a token push.
     *Not tried.*
   - failing that, a classic token with the `repo` scope, which gives the token everything your
     account may do in your repositories. GitHub's own command-line program takes both kinds of
     token for this upload.

3. **Give the token to the GitHub connection.** In the Console, open Settings → Modules → GitHub. Under
   the GitHub connection, expand **Advanced** and find **Upload token**. Paste the token and press
   Enter or "Set". The field is there only while no token is set, and the token is never shown
   back.

4. **Read what was checked.** The row now says "Set", with a sentence under it. The factory asks
   GitHub whose the token is, and says the account's name. That shows that GitHub accepts the
   token. It does not show that the account may push to your repositories, nor that GitHub takes
   an upload from this token: the only way to find out is to upload a file, and an upload cannot
   be undone. A token GitHub does not accept is refused, and the row says why.

## Check that it worked

Have an agent attach a picture to a ticket whose pull request is open, or wait for the next one.

- The pull request shows the picture under the heading Evidence.
- The connection's "Upload token" row says that the last picture was uploaded with the upload
  token, and when.

Pull requests that were open and waiting for a token get their pictures within a few seconds of
the token being set.

## To remove it

Under **Settings → Modules → GitHub**, expand **Advanced**, select the trash icon beside **Upload token** and confirm.
Pictures already uploaded stay on GitHub. Then delete the token on GitHub as well.

## What can go wrong

- **The connection says GitHub refused the upload token, with "Not Found".** GitHub answers that
  to a token whose account may not push to the repository, and to a token that lacks the
  permission. Widen the token as in step 2, or use an account that can push.
- **GitHub did not accept the token when you set it.** It was mistyped, has expired, or was
  deleted. Make a new one.
- **The token expires.** Uploads are then refused, and the connection says so. Pull requests
  still open, and their pictures stay on the ticket. Remove the token from the connection, then
  set a new one.
- **The token is kept in the factory's store, unencrypted,** as the connection's other secrets
  are. The store's folder can be read only by the Engine's user. The token is never shown back,
  and no agent ever sees it.
- **A personal access token acts as you.** Whoever has the server's data has the token. Limit it
  to what the upload needs, and give it an expiry date.
- **What has been run for real.** Nothing here has been run against GitHub. The request was
  written from the source of GitHub's own command-line program and tested against a stand-in.
