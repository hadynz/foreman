---
title: Publish the images
terms:
  - Published images
covers:
  - deploy/publish.sh
  - .github/workflows/checks.yml
---

# Publish the images

This page is for whoever keeps the factory's repository, not for someone who only installs it.

The **published images** are the factory's three images as its pipeline publishes them for each
version: the Engine's, the workbench's and the browser's. A server can pull them instead of
building them from a clone, and a factory installed from them can see that a newer version
exists and update itself from the Console.

## What the pipeline does

Publishing is off by default. Check that the package names below are yours to use
and that no other workflow writes to them. To enable publishing, set the repository
Actions variable `PUBLISH_IMAGES` to `true`. The next push to `main` publishes
after the checks pass. Pull requests cannot trigger this publishing job.

The workflow uses the lower-case GitHub owner and repository name. For example,
`hadynz/foreman` publishes its Engine to `ghcr.io/hadynz/foreman` when enabled.

```
ghcr.io/<owner>/<repository>
ghcr.io/<owner>/<repository>-workbench
ghcr.io/<owner>/<repository>-browser
```

- Each is pushed under two tags: the commit, in full, and `main`, which moves with every push.
- The workbench and the browser are pushed first and the Engine last. So when the Engine's
  `main` moves, the two that belong to it are already there under its commit. An install pulls
  those two by that commit, never by `main`.
- The Engine's image carries the label `foreman.changes`: the last 50 commits, newest first,
  each as its short form and its subject. That is how an install with no access to the
  repository learns what changed. It also carries the commit in full and when it was made.
- They are built for linux/amd64 only. A server of another kind builds its images from a clone:
  [Install on a Linux server](install.md).
- Before publishing, the Console checks build copies with Run review removed and with all
  optional screens removed. The published images include the full set of built-ins.
- The Engine tests ship development tickets with built-ins omitted. Changes confined
  to the Console and documentation skip these tests and still run lint and docs checks.
- A pull request publishes nothing. It always builds the main image. Changes confined
  to the Console, docs and Engine skip the browser and workbench images, except that
  changing `engine/factory/cli.py` also builds the workbench that copies it.

The workflow signs in to the registry with the token GitHub gives each run, which may write
packages and nothing else. No secret has to be set.

## Taking over existing packages

If another repository already publishes these packages, disable its publisher first.
Keep the existing packages and rollback versions. Under **Package settings → Manage
Actions access**, grant the new repository write access to each package. Confirm the
new repository has its final name and the intended workflow before enabling publishing.
Verify that all three images for the same commit are readable without signing in
before updating any installation.

## Make each package public, once

A package published from a private repository starts private. An install pulls without signing
in, and the Engine looks for a newer version without signing in, so each of the three packages
has to be made public. This is done once for each, by hand, after the first push to `main` has
published them:

Before making a package public, review its contents and metadata. The Engine image
includes the Engine source, the built Console and the last 50 commit subjects. Anyone
who can pull the package can read those even if the repository is private.

1. On GitHub, open the profile of the account or organisation that owns the repository, and
   then its **Packages** tab.
2. Open the package named after your repository.
3. Choose **Package settings**, at the side of the page.
4. At the bottom, under **Danger Zone**, choose **Change visibility**, then **Public**, and type
   the package's name to confirm.
5. Do the same for the packages ending in `-workbench` and `-browser`.

The repository can stay private. GitHub does not let a public package be made private
again. [GitHub's page on a package's access and visibility](https://docs.github.com/en/packages/learn-github-packages/configuring-a-packages-access-control-and-visibility)
says more.

Until all three are public, an install from published images fails to pull, and a factory that
looks for a newer version says that the published images cannot be read without signing in.

## What an install does with them

- `FACTORY_PUBLISHED=1 deploy/install.sh` pulls the three and builds nothing.
- Every 15 minutes the Engine checks the registry for a newer image at `main`. The Console
  shows what changed under **Settings → About**.
- `deploy/update.sh`, or the button in the Console, pulls the new Engine image and replaces the
  running one. [Update and back up](update-and-back-up.md) says how, and how it goes back.

A copy with publishing enabled under another owner publishes to that owner's registry, and its Engine
image looks there for a newer version. An install names that place with `FACTORY_REGISTRY`.

## What can go wrong

- **The first run fails to push.** The workflow needs leave to write packages, which its job
  asks for. An organisation's own settings for Actions and for packages may forbid it.
- **Two pushes close together.** The second cancels the run of the first, also while it is
  publishing. The workbench and browser images of the first commit may then be there without
  its Engine image. Nothing uses them: an install follows the Engine's image.
