---
title: Update and back up
terms:
  - Version
  - Cleanup
covers:
  - console/src/pages/storage.tsx
  - console/src/pages/about.tsx
  - console/src/components/version.tsx
  - console/src/lib/version.ts
  - engine/factory/cleanup.py
  - deploy/update.sh
  - deploy/install.sh
  - deploy/lib.sh
  - engine/factory/update.py
  - engine/factory/version.py
  - engine/factory/store/
---

# Update and back up

Everything the factory knows is in one place: its data volume, or the folder you chose with
`FACTORY_VOLUME`. An update replaces the Engine's container and keeps that data. A backup is a
copy of it.

The Console shows the running **version** and the short commit SHA of the build, for example
`v0.1.0 · 336ad9c`, in the sidebar or in the menu on a phone. When a newer build is available,
**Update available** appears above the version. Select either link to open **Settings → About**.
Select **Foreman** to see how this version was installed and when it was built.

An update keeps the history of check decisions. Earlier approvals do not carry over to a
different commit, including one the factory made to bring a branch up to date.

When a manual or automatic update succeeds, Foreman sends a push notification with the
running version and build to your registered devices. Tap it to open **Settings → About**.
Under **Settings → Notifications**, turn **Foreman updated** off or on. It starts on.
Finding an available update, rolling back or restarting does not send this notification.

The commands below use the default names: the container `factory` and the volume `factory-data`.

When updating a factory with existing projects, issue sync keeps accepting the same
authors as before. For public projects, review [who can create tickets from issues](connect-a-repository.md#choose-who-can-create-tickets-from-issues)
after updating.

## See whether a newer version exists

Every 15 minutes the Engine checks for a newer build in the registry that holds the
[published images](publish-the-images.md). **Settings → About** shows the last check and the
newer build. Expand **What’s new** to see up to ten commit subjects. The Engine reads at most 50 commits and says
when more changes are available.

- The Engine asks without signing in, and sends nothing about your install: not its version, not
  its address, nothing but a general client name.
- Select the pulse icon beside the update status to check for updates immediately, even after a failed check.
- Turn off **Check for updates** (`version_check`) to check only when you choose.
- A factory built from a clone looks too. It learns that a newer version exists, and is updated
  on the server.

**On the server**, from the clone:

```sh
deploy/update.sh check
```

It prints the version that runs and the commits that are newer, and changes nothing. For a
factory built from a clone it asks the clone's own repository (`git fetch`). For one installed
from published images it asks the registry, as the Engine does.

## Install automatically

**Install automatically** (`version_auto_update`) starts off on every factory, including after
an upgrade. You can turn it on in **Settings → About** if you installed from published images
and the Engine can use Docker. Keep **Check for updates** on. To stop automatic checks,
turn off automatic installs first.

When a scheduled or manual check finds an update, Foreman waits until no sessions are working.
Then it holds queued turns while it updates and restarts. If an update is already available
when you switch this on, it can start right away. Turn it off while waiting to cancel the wait.
You can still choose **Update now** to interrupt active turns after confirming.

A failed check never triggers an automatic install. If installation fails, Foreman shows the
error in **About** and leaves that build for you to retry manually. The next new build is
eligible for automatic installation.

## Update with one command

On the server, from the clone:

```sh
deploy/update.sh
```

There are no settings to give again. The script reads everything back from the running
container: the port, the volume or folder, the Docker socket, development mode and the images'
names. Only a container that is not called `factory` has to be named:

```sh
FACTORY_NAME=my-factory deploy/update.sh
```

Where the newer version comes from depends on how the factory was installed:

- **Built from a clone:** the script runs `git pull --ff-only` in the clone and builds the three
  images again, under the names they have.
- **From published images:** the script pulls the Engine image again. The workbench and browser
  images that were published from the same commit are pulled with it.

Both ways skip the browser image when the [Evidence browser module](../concepts/modules.md)
is off. Your module choices, event signing keys and token hashes are part of the store. Protect
the backup like a credential. Restoring an older copy also restores the tokens valid at that time.

When nothing is newer, the script says so and stops. Otherwise it does the update, prints each
step, and ends with one of two lines:

```
update: The factory is updated. A session that was waiting carries on; a turn that was working is picked up again, once.
update: The factory was not updated: it runs the version it had, 336ad9c. What the update said is above.
```

After the second line the script exits with 1. The factory is running again as it was.

## Update from the Console

When a new build is available, open **Settings → About** and select **Update**. If Foreman
is waiting to install automatically, the button says **Update now**. Review the warning about
working sessions and confirm with **Update now**. The Console is away for about a minute
and reloads when the new version answers.

While an update runs the page shows its progress. If an update is available but the button
is disabled, the page explains why. Factories built from a clone or without access to Docker
need `deploy/update.sh` on the server. An unfinished update may also leave a container behind.
See “What can go wrong” below.

No agent can look for a version or start an update. There is no `factory` command for either.

## What an update does

The Engine updates the store automatically on startup. Older turns retain their requested
reasoning level. Their reported level stays unknown because earlier versions did not save it.
Runs of checks recorded before the factory told apart checks that never started stay as they were
recorded: the run report shows them as failed, not as checks that could not run.

You can [follow up](../concepts/tickets.md#after-a-ticket-is-done) on tickets that were already
done before the update. Foreman saves the original context in the store when you create a
linked ticket. Existing drafts and earlier follow-ups keep their own text unchanged.

The run report can estimate older unpriced turns from their recorded model and tokens.
Past names, missing logs, unobserved check details and cache writes that were never saved
cannot be recovered by the update.

When upgrading to assignment-based issue sync, Foreman scans older open issues once and
keeps its place in the feed of recent changes. Issues marked `ready` need one assignee.
If the GitHub connection has multiple trusted owners, choose **My GitHub login** under
**Settings → Modules → GitHub → Advanced**. See [sharing a backlog](../concepts/tickets.md#sharing-a-backlog).

Manual and automatic updates use the same steps in a short-lived helper container started from the new Engine
image, called `factory-update`:

1. It reads the running container: its ports, its volume or folder, the socket, its restart
   policy, and the settings it was started with.
2. It stops the Engine, and keeps its container whole under the name `factory-previous`.
3. It copies the store into the data, in a dated folder under `updates`, such as
   `updates/store-2026-12-21T020000Z-336ad9c`. The newest three copies are kept.
4. It starts the new version under the old name, as the old one was started.
5. It waits up to a minute for the new version to answer.
6. **It answers:** `factory-previous` is removed.
   **It does not:** the new container is removed, the store's copy is put back, and
   `factory-previous` gets its name back and is started. The factory is as it was.
7. It writes down how it went. The Console shows that under **Settings → About**, whichever version
   came up: when, from which version, to which, and on a failure the last lines of the new
   version's log.

The store brings itself up to date when a new version starts. That is why its copy is put back
when the factory goes back: an older version refuses a store that a newer one has changed.

When upgrading from a single default model, check **Model routing**.
The previous choice fills Simple, Normal and Hard independently. Any agent becomes an ordered
list of checked providers. Premium stays empty. Existing tickets keep their exact choices,
and earlier turns still show the model information available when they ran.

**Assess ticket difficulty** is on by default after an upgrade. Existing conversations
continue without a new assessment. For new work, [Automatic](../concepts/sessions.md#automatic-difficulty)
can send ticket text to a provider in your Simple order and use its allowance. To keep the
previous rules, turn this off under **Model routing**.

What happens to work that was going:

- A session that was **working** has its turn cut off. It is picked up again, once, and told to
  check what took effect before repeating a step.
- A session that was **waiting**, on you or on its checks, keeps its container and carries on in
  it.

## Update by hand

If the script cannot be used, three commands do an update with no way back. Take a backup first.

1. In the clone on the server, get the newer version:

   ```sh
   git pull
   ```

2. Remove the Engine's container. The data stays:

   ```sh
   docker rm -f factory
   ```

3. Run the install script again, with the settings you gave it the first time:

   ```sh
   deploy/install.sh
   ```

   If the data is in a folder, name the same folder again. Without it the script starts a
   factory with new, empty data:

   ```sh
   FACTORY_VOLUME=/srv/factory-data deploy/install.sh
   ```

   If the factory was installed from published images, say so again:

   ```sh
   FACTORY_PUBLISHED=1 deploy/install.sh
   ```

## Update an install from before sessions had containers

Use the three commands of "Update by hand". The install script builds the workbench image and
the browser image, gives the Engine the Docker socket, and hands the working copies and account
folders in the data to the Engine's user, once. Nothing is moved. Your data, accounts and
sign-ins are kept.

Check Docker's version first:

```sh
docker version
```

On a Docker Engine older than 26.0 the script stops before it changes anything, unless the data
is in a folder. [Install on a Linux server](install.md) says what to do then.

What happens to images:

- **Every repository's image is built again, once.** A repository that has a setup script has an
  image of its own, built on the workbench image. A new workbench image makes each of them out
  of date. The new version builds them one after another when it starts, beside its other work.
  A session that starts before its repository's turn waits for the build.
- **The images of the version before stay on the server** until the next cleanup removes them.

## Clean up

The **cleanup** removes what nothing needs any more. It runs once a day, at four in the morning
on the factory's clock unless you change that (the clock is the time zone chosen under Settings,
General, or the server's own until you choose one), and whenever you press **Clean up now** in the
Console, under Settings, Storage. That page also shows what the last cleanup did, and how much room
each thing takes.

**Working copies.** A session's working copy is removed when all of these hold:

- the session ended more than seven days ago. The setting `cleanup_days` changes that;
- its ticket is done or closed. A ticket that needs you, or that you took up again as a
  follow-up, keeps every working copy it has;
- every commit in the working copy is on the code host. Work that was committed and never
  pushed is never removed. The report names such a working copy and says why it was kept.

Files in a working copy that were never committed go with it. Nothing else needs a working copy
once its session is over: a follow-up gets a new one, a session that ended is never picked up
again, and evidence is kept apart. So are the pictures you paste into text boxes: they are kept
with the ticket in the data folder (`owner-pictures`) and are part of a backup.

**Images.** The cleanup removes only images the factory can prove are its own:

- an image it built for a repository, when it is neither that repository's current image nor
  the last one that built. It knows such an image by two things together: the factory's labels
  on it, and the exact name the factory gives it;
- every trial image that was left behind;
- the Engine, workbench and browser images of earlier versions. It knows those because the
  Engine writes down the exact images it runs with each time it starts.

An image that a container uses is kept. So is one that is being built, and one that somebody
gave another name. While an update is running, or left a container behind, no image of an
earlier version is removed: the way back may need it. The factory removes each image by its own
name, without force, so Docker refuses one that is still used. It never runs a command that
prunes.

**Docker's build cache** is shared with everything else on the server. The page shows its size.
The factory never clears it. To clear it yourself, see
[Docker's documentation](https://docs.docker.com/reference/cli/docker/builder/prune/).

**The store's copies** that updates make are shown with their size. The update itself keeps the
newest three.

To turn the daily cleanup off, use the setting `cleanup_on`. Clean up now still works.

## Back up

Stop the factory first, so the store is copied whole.

```sh
docker stop factory
docker run --rm -v factory-data:/data -v "$PWD":/backup alpine tar czf /backup/factory-data.tgz -C /data .
docker start factory
```

If the data is in a folder, put the folder's full path where the command says `factory-data`.

The archive `factory-data.tgz` is written to the folder you ran the commands in. It holds the
store, the credentials you gave the factory, its SSH key, and the working copies.
It also keeps the evidence files and their capture details. Updates preserve the original IDs
and links. Files attached before capture details were introduced stay unclassified.
The store keeps [evidence scope and explanations](../concepts/evidence.md#evidence-gaps)
with each report’s ticket round and revision. Updates leave earlier reports without
a declared scope. You do not need to add pictures to old tickets.
The store keeps [agreed designs](../concepts/ideas-and-prototypes.md#choose-the-agreed-design),
their adjustments and the links to implementation pictures. An update leaves older
prototype selections as preferences. Only an explicit confirmation records an agreement.

**The archive holds credentials**, including the values of
[project environment variables](project-variables.md). Keep it as carefully as you would
keep those credentials. Restoring an older backup can bring back a replaced or removed value.

## What can go wrong

- **A manual update ends a running turn.** Wait for work to finish or pause the queue first
  under **Settings → General**. Automatic installs wait for working sessions to finish.
- **After an update from published images, a waiting session's container is made afresh at its
  next turn.** Each version publishes a new workbench image, and a session's container follows
  the workbench image. What the agent had installed in its home folder goes with the old
  container. The working copy stays.
- **The copy an update makes is not a backup.** It is the store only, and it is kept in the same
  data as the store. It holds what the store holds, credentials included. Back up before an
  update you are unsure of.
- **A new version fails to start.** The factory goes back by itself, as above. The script prints
  the new version's last log lines; the Console shows them under **Settings → About**.
- **An update stops half-way,** because the server restarted or the helper was stopped. Then
  `docker ps -a` shows a container called `factory-previous`, and perhaps one called
  `factory-update`. The Console, if it runs, says so and updates no further, and
  `deploy/update.sh` stops with the same message. Nothing removes either container by itself.
  `factory-previous` is the factory as it was before that update.

  If the factory runs well on the new version, remove what was left:

  ```sh
  docker rm factory-previous factory-update
  ```

  To go back to the old version instead:

  ```sh
  docker rm -f factory factory-update
  docker rename factory-previous factory
  docker start factory
  ```

  If the old version then stops and says the store is from a newer version, put the store's
  copy back first. With the container stopped, copy the files of the newest folder under
  `updates` in the data over those in `store`, and remove a `factory.db-wal` or `factory.db-shm`
  in `store` that the copy does not have. This has not been tried.
- **The registry refused anonymous access (401 or 403).** Check the exact Engine image named in
  the message. Its package has its own visibility, separate from the workbench and browser.
  Verify the configured registry and the [published packages](publish-the-images.md), then select
  the pulse icon to check again. A failed check keeps the last successful result and shows its date.
- **Image not found (404).** Check the image name and whether the publisher pushed the `main` tag.
- **The registry cannot be reached.** The page says so, keeps what it learned last, and the
  Engine asks again within a day.
- **A factory built from a clone on a commit that was never published** may be told "more than
  50 changes" by the Console. `deploy/update.sh check` compares with the clone's own repository
  and is right.
- **Restoring a backup has not been tried.** It is the reverse of backing up: with the factory's
  container removed, unpack the archive into an empty volume of the same name, then run the
  install script.

  ```sh
  docker run --rm -v factory-data:/data -v "$PWD":/backup alpine tar xzf /backup/factory-data.tgz -C /data
  deploy/install.sh
  ```

- **The backup is large.** It holds every working copy that the cleanup has not removed yet.
- **The cleanup does not know images from before it existed.** It removes an image of an earlier
  version only when the Engine wrote that image down at a start, which it does from this version
  on. Older images of the factory stay until you remove them by hand, by name:
  `docker image ls` lists them.
- **Two factories on one server share images.** When both were installed from the same images,
  the cleanup of the one that was updated can remove an image the other still starts sessions
  from, if no container of the other was made from it at that moment. Turn the daily cleanup
  off on a server that runs two.
- **The sizes are Docker's own.** Images share layers, so the room that removing one frees can
  be less than its size. An image built for a repository is counted for what it adds to the
  workbench.
- **What has been run for real.** The cleanup's look at images has been run once against real
  Docker, on small stand-in images made for it: it removed a stale image and a trial image, and
  left alone the current one and an image that was not the factory's. It has never run on a
  server that holds real work, and removing working copies has run only in tests. The update by
  hand has been run with a session waiting. The
  rest is new and has not: `deploy/update.sh` has never been run on a server; the helper's
  steps have run only in tests, against a stand-in for Docker; the look for a newer version has
  run only against a stand-in for the registry. An update that cuts off a real
  agent's turn has never been run.
