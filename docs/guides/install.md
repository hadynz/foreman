---
title: Install on a Linux server
covers:
  - deploy/install.sh
  - deploy/lib.sh
  - deploy/Dockerfile
  - deploy/workbench.Dockerfile
  - deploy/browser.Dockerfile
  - engine/factory/config.py
---

# Install on a Linux server

One command installs the factory. It builds three images, or pulls them, starts the Engine, and
prints an address and a one-time setup code. The rest happens in the Console.

The standard build includes the evidence browser. The installer skips its image if you turned
it off under [Settings → Modules](../concepts/modules.md) or built the Engine without it.

## Before you start

The server needs:

- Linux.
- Docker Engine 26.0 or newer. An older Docker Engine works too, when the data is kept in a
  folder of the server: see step 2. `docker version` prints the version, under Server. See
  [Docker's install pages](https://docs.docker.com/engine/install/).
- git.
- A way out to the internet: to GitHub and to the model providers. Nothing has to reach the
  server from outside.
- Disk for the three images, about 3 GB together; for one working copy of a repository for each
  session; and for one image for each repository that has a setup script, which is the workbench
  plus what the script installs. The factory removes working copies and images that nothing
  needs any more, once a day: [Update and back up](update-and-back-up.md#clean-up).

Two things to know first:

- **The factory is given the server's Docker socket.** Each agent session runs in a container of
  its own, and the Engine starts it. Whoever holds that socket can do anything on the server that
  root can. Treat the factory as you would treat root on that server. No agent gets the socket.
- **Keep the server on a private network.** The Console is served over plain http, and its only
  guard against guessing a password is small: a name waits 60 seconds after five wrong passwords.
  Reach it over your own network or a private one such as a VPN. Do not put it on the open
  internet.

## Steps

1. Clone this repository onto the server:

   ```sh
   git clone https://github.com/hadynz/foreman.git && cd foreman
   ```

2. In the clone, run the install script:

   ```sh
   deploy/install.sh
   ```

   On a Docker Engine older than 26.0, keep the data in a folder of the server instead of a
   Docker volume. Give the folder's full path; the script makes the folder:

   ```sh
   FACTORY_VOLUME=/srv/factory-data deploy/install.sh
   ```

   The first run takes a few minutes: it builds the Engine's image, the workbench image and the
   browser image, which downloads a browser. The browser image is close to 1 GB.

   To pull the [published images](publish-the-images.md) and build nothing:

   ```sh
   FACTORY_PUBLISHED=1 deploy/install.sh
   ```

   The published images are built for linux/amd64 only. On any other server, such as an arm64
   one, leave the setting out: the script then builds the images there, from the clone. They are
   pulled from `ghcr.io/hadynz/foreman`, unless `FACTORY_REGISTRY` names another place. A factory
   installed this way can be updated from the Console.

3. Read the last lines it prints:

   ```
   install: The factory is running and has no owner yet.
   install: Open:        http://<the server's address>:8080
   install: Setup code:  XXXX-XXXX-XXXX
   ```

4. Open that address in a browser on the same network. Then follow
   [Set it up for the first time](first-setup.md).

## What gets installed

Three images, and three kinds of container:

- **The Engine's container**, one, called `factory`. It holds the Engine, the Console, git and
  Docker's command-line client. It keeps the store, the credentials you give the factory, and
  the push gate. No agent program is in it, and no agent ever runs in it.
- **A session's container**, one for each agent session, started from the workbench image, or
  from its repository's own image where the repository has a setup script, and
  called after the Engine's: `factory-s12`. It holds the agent programs, the `factory` command,
  git, Node 24 and Python 3.12, that session's working copy, and the folder of the one account it
  runs on. It is removed when its session ends. [Sessions](../concepts/sessions.md) says more.
- **A session's browser**, started from the browser image the first time that session's agent
  asks for a picture of a web page, and called after the session's container: `factory-s12-browser`.
  It holds a browser and nothing of the factory's data. It is removed with the session's
  container, and when nothing has asked for it for 15 minutes. [Evidence](../concepts/evidence.md)
  says more.

All of the factory's data is in one Docker volume, `factory-data`, or in the folder you gave
with `FACTORY_VOLUME`.

**What the workbench image is for.** It holds only what the factory needs to run a session: git,
the agent programs, the `factory` command, and Node and Python, because those run on them. It
holds nothing for any project, and it is not a development environment. Tools that come with
Node or Python are there as a side effect, not a promise. A repository whose tests need other
tools gets them from a setup script of its own. The factory builds that repository's own image
from the workbench image and the script, on this server, and starts the repository's sessions
from it. Such an image is called after the factory and the repository, such as
`factory-repository-3`. [Prepare a repository](prepare-a-repository.md) says how.
[Sessions](../concepts/sessions.md#what-the-workbench-holds-and-what-it-does-not) says more.

## Settings for the install script

Every setting is optional. Give one as an environment variable on the same line:

```sh
FACTORY_PORT=9000 deploy/install.sh
```

[Settings](../reference/settings.md#install-settings) lists them all: the port, the container's
name, where the data is kept, the images' names, published images and where they are kept, the
Docker socket, and development mode.

An update needs none of them again: `deploy/update.sh` reads them back from the running
container. [Update and back up](update-and-back-up.md) says how. Only when you run the install
script itself again, after removing the container by hand, give it the same settings. An install
that keeps its data in a folder then needs `FACTORY_VOLUME` with the same path: without it the
script starts a factory with new, empty data in the volume `factory-data`.

## Try it with no accounts

```sh
FACTORY_DEV=1 deploy/install.sh
```

Development mode adds a fake agent that calls no model, and lets you add repositories that are
kept on the server itself. Name one that is not there yet, in lower-case letters, digits and
dashes, and it is made. Its sessions run in containers like any other. Where the Engine has no
Docker socket, they run in the Engine's own container instead. It also makes a stand-in ideas
repository there.

In the Console, add a repository, write a ticket and press Start. The fake agent adds one line to
a file, pushes it and opens a change. Put the word "question" in the ticket and it asks you one
first.

A repository kept on the server cannot merge a change, so there the ticket is done when its
change is open. On a done ticket you can then say that a stand-in run is running, has passed or
has failed, and see what the ticket shows [after a merge](../concepts/overview.md#after-the-merge).

## Everyday commands

These use the default container name, `factory`, and the default volume, `factory-data`.

Read the factory's log:

```sh
docker logs -f factory
```

Stop and remove the Engine's container, and keep the data:

```sh
docker rm -f factory
```

List the containers of sessions that are left:

```sh
docker ps -a --filter label=foreman.factory=factory
```

Remove each of those with `docker rm -f` and the network of the same name with
`docker network rm`. Then, to delete all of the factory's data for good:

```sh
docker volume rm factory-data
```

## What can go wrong

- **"Docker Engine … is too old."** A session's container is given one folder of the data volume,
  which needs Docker Engine 26.0. The script stops before it changes anything. Update Docker, or
  keep the data in a folder of the server, which works on any version:

  ```sh
  FACTORY_VOLUME=/srv/factory-data deploy/install.sh
  ```

- **"A container named factory already exists."** The factory is already installed. To update it,
  or to replace it and keep its data, see [Update and back up](update-and-back-up.md).
- **"The published images are built for linux/amd64 only."** The server is of another kind. Run
  the script without `FACTORY_PUBLISHED`, which builds the images there.
- **A published image cannot be pulled.** If the registry asks for a sign-in, the images are not
  public yet. Run the script without `FACTORY_PUBLISHED`, or ask whoever publishes them:
  [Publish the images](publish-the-images.md).
- **"Agent sessions cannot run yet."** The script prints why. The Engine has no Docker socket, or
  may not use the one it was given. Until that is fixed, only development mode's fake agent
  works.
- **The setup code is lost before it is used.** Make a new one and read it from the log:

  ```sh
  docker restart factory
  docker logs factory
  ```

- **Docker Desktop, on a Mac or on Windows.** The script expects a Linux server, where the
  socket belongs to a group that may use it. On Docker Desktop only root may. So the script
  opens the socket to that group there, for containers that are handed it. Docker Desktop closes
  it again each time it restarts. The Engine then says that it may not use the socket, and runs
  no real agent's session until you run, from the clone:

  ```sh
  deploy/install.sh socket
  ```

  Leave the factory running while you do. The Engine looks again within a minute, and nothing
  needs restarting.

  Keep the data in a folder there, with `FACTORY_VOLUME`, under a path Docker Desktop shares,
  such as your home folder.
- **More than about thirty sessions alive at once.** See [Sessions](../concepts/sessions.md).
- **What has been run for real.** The script has been run on a development machine with Docker
  Desktop. It has not been run to its end on a fresh Linux server with the Docker socket. The
  default way of keeping the data, in a Docker volume, has never been run with a session's
  container: every container so far was given a folder. If the default install fails on your
  server, use `FACTORY_VOLUME` with a folder, as above. For an install from published images, check
  [access to all three packages](publish-the-images.md#make-each-package-public-once) first.
