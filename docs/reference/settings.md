<!-- Written from the code by `python -m factory.docs write`, run in `engine/`. Do not edit this page: change the code, then run that command. -->

# Settings

The factory has two kinds of setting. You change the first kind in the Console, while the factory runs. You give the second kind to the install script, when you install the factory.

## Settings in the Console

A change takes effect at once, unless the setting says otherwise. Every change is kept in a history: what the setting was, what it became, and who changed it. Open Settings → Settings history to see the changes.

| Setting | What it does | Default | What it takes | Where you change it |
| --- | --- | --- | --- | --- |
| `paused` | Pauses the queue. While on, no new work starts. Sessions already going carry on. Every Console page shows an amber bar with a Resume button. | off | True or false | Settings, General |
| `slots` | How many agent sessions may be working at the same time. A session that is waiting on you, on its checks or on a connected machine holds no slot. | `1` | A whole number from 1 to 20 | Settings, General |
| `turn_minutes` | How long one turn may run before it is stopped. | `120` | A whole number of minutes from 5 to 1440 | Settings, Limits |
| `model_routing` | Choose saved order or most allowance left, models and reasoning for each difficulty. | First checked provider for ordinary work | Provider order, mappings and an optional mode of `order` (default) or `allowance` per difficulty | Model routing |
| `classify_tickets` | Assess Automatic implementation tickets once at start using an eligible Simple provider. This sends ticket text and can use provider allowance. | on | True or false | Model routing |
| `muted_kinds` | The kinds of notification that are not pushed to your devices. A kind that is turned off is still listed in the Console. | none | A list of kinds from after_merge, approval, choice, image, limit, merged, question, review, stopped, update, verification | Settings → Notifications |
| `after_merge_minutes` | How long after a merge the factory watches what runs on the main branch. Anything still running then is left to run, and the ticket says that the factory stopped watching. | `60` | A whole number of minutes from 5 to 1440 | Settings, Limits |
| `public_address` | The public address for incoming notifications. With none, the factory asks for changes on a timer. | none | An https address with nothing after its path, such as https://factory.example.com. Leave it empty to have none | Settings, Public address |
| `session_memory_mb` | The most memory a session's container may use, in megabytes, with no swap beyond it. A limit set too low makes real builds fail. | `0` | 0 for no limit, or a whole number of megabytes from 256 | Settings, Limits |
| `session_cpus` | The most processors a session's container may use. It may be a fraction. | `0` | 0 for no limit, or a number of processors from 0.1, such as 2 or 1.5 | Settings, Limits |
| `session_processes` | The most processes and threads a session's container may have at once. | `4096` | A whole number from 64 | Settings, Limits |
| `version_check` | Whether the factory checks the registry every 15 minutes for a newer version. It sends nothing about your install. Turned off, it asks only when you tell it to. | on | True or false | Settings → About |
| `version_auto_update` | Install new published versions when no sessions are working. Requires automatic checks. Off by default, including after an upgrade. | off | True or false | Settings → About |
| `image_build_minutes` | How long one build of a repository's image may take before it is stopped. A setup script that installs a great deal may need more. | `20` | A whole number of minutes from 1 to 240 | Settings, Limits |
| `cleanup_on` | Whether the cleanup runs by itself once a day. Turned off, it runs only when you start it. | on | True or false | Settings, Storage |
| `cleanup_hour` | The hour of the day the daily cleanup runs, on the factory's clock. | `4` | A whole number from 0 to 23, the hour of the day on the factory's clock | Settings, Storage |
| `cleanup_days` | How many days after a session ended the cleanup may remove its working copy. The ticket must be done or closed, and every commit of the working copy must be on the code host. | `7` | A whole number of days from 1 to 365 | Settings, Storage |
| `time_zone` | The time zone the factory's days and the hours of its daily work are counted in, by name, such as `Pacific/Auckland`. Empty: the server's own clock. Changing it keeps the daily work at the same moment and says its hours again on the new clock. | none | The name of a time zone this server knows, such as Pacific/Auckland or Europe/London, or empty for the server's own clock | Settings, General |
| `browser_memory_mb` | The most memory a session's evidence browser may use, in megabytes, with no swap beyond it. A browser that runs out fails one picture, and the agent's turn carries on. | `1024` | 0 for no limit, or a whole number of megabytes from 256 | Settings, Limits |
| `job_minutes` | How long one job on a connected machine may run before it is stopped. | `60` | A whole number of minutes from 1 to 1440 | Settings, Limits |
| `review_on` | Whether a run review starts by itself once a day. It is off unless you turn it on, because it spends tokens. | off | True or false | Run review |
| `review_hour` | The hour of the day the daily run review starts, on the factory's clock. | `6` | A whole number from 0 to 23, the hour of the day on the factory's clock | Run review |
| `review_pick` | An exact pick for Run Review. Leave it empty to use Hard. | none | A pick: an agent, with or without a model and a reasoning level. Or none | Run review |

The three limits on a session's container take effect at that session's next turn.

### Kinds of notification

`muted_kinds` takes these kinds.

| Kind | Sent when |
| --- | --- |
| `question` | An agent asks you something |
| `choice` | An agent left you a choice |
| `approval` | A change waits for your approval |
| `verification` | Verification is on hold in Checks |
| `stopped` | A session stopped and needs you |
| `merged` | A change merged |
| `limit` | An account hit its usage limit |
| `after_merge` | Something failed after a merge |
| `review` | A run review finished |
| `image` | A repository's image could not be built |
| `update` | Foreman updated |

## Install settings

You give these to `deploy/install.sh` as environment variables, when you install the factory. All are optional. [Install on a Linux server](../guides/install.md) shows how. An update with `deploy/update.sh` reads them back from the running factory, so none is given again: [Update and back up](../guides/update-and-back-up.md).

| Setting | What it is |
| --- | --- |
| `FACTORY_PORT` | The port on this server (default 8080) |
| `FACTORY_NAME` | The Engine's container's name (default factory). The containers and networks of sessions are named after it: factory-s12 |
| `FACTORY_VOLUME` | The volume that holds the factory's data (default factory-data), or the full path of a folder on this server to keep it in instead |
| `FACTORY_IMAGE` | The Engine image's name (default foreman:local) |
| `FACTORY_WORKBENCH_IMAGE` | The workbench image's name (default foreman-workbench:local) |
| `FACTORY_BROWSER_IMAGE` | The browser image's name (default foreman-browser:local). A session's evidence browser is started from it, to take pictures of web pages |
| `FACTORY_PUBLISHED` | Set to 1 to pull the published images and build nothing. The Engine's is taken at the tag main, and the other two as they were published from the same commit. The three image names above then default to those. For linux/amd64 only |
| `FACTORY_REGISTRY` | Where the published Engine image is kept (default ghcr.io/hadynz/foreman). The other two are named after it, with -workbench and -browser. It is also where the Engine looks for a newer version |
| `FACTORY_DOCKER_SOCKET` | The Docker socket the Engine is given (default /var/run/docker.sock). Set it to `none` to give it none: then no real agent's session can run, and only development mode's fake agent works |
| `FACTORY_DEV` | Set to 1 for development mode: a fake agent and repositories kept on this server, to try the factory with no accounts |

## What the Engine reads when it starts

The install script and the Engine's image set these for you. You need them only if you start the Engine another way.

| Setting | What it is | When not set |
| --- | --- | --- |
| `FACTORY_STATIC` | The folder of the built Console. Where there is none, the Engine serves no Console. | `/app/static` |
| `FACTORY_DATA` | The folder that holds all of the factory's data. | `/data` |
| `FACTORY_HOST` | The address the Engine listens on. | `0.0.0.0` |
| `FACTORY_PORT` | The port the Engine listens on. | `8080` |
| `FACTORY_DEV` | Development mode, when set to anything but `0`. | not set |
| `FACTORY_AGENT_USER` | Only where sessions do not run in containers: the user that agent programs run as. Not set, they run as the Engine's own user. | not set |
| `FACTORY_WORKBENCH_IMAGE` | The workbench image each session's container is started from. Not set, no session runs in a container. | not set |
| `FACTORY_DATA_VOLUME` | What the data folder is to Docker: the name of a volume, or the full path of a folder on the server. | not set |
| `FACTORY_CONTAINER` | The name of the Engine's own container. | not set |
| `FACTORY_BROWSER_IMAGE` | The image a session's evidence browser is started from. Not set, no picture of a web page can be taken. | not set |
| `FACTORY_BUILD` | The version the Engine is: the short form of the commit its image was built from. | `dev` |
| `FACTORY_BUILT_AT` | When that commit was made. | not set |
| `FACTORY_PUBLISHED` | Set in a published image, and not in one built from a clone. Only a factory installed from published images can be updated from the Console. | not set |
| `FACTORY_REGISTRY` | Where the published Engine image is kept, which is where the Engine looks for a newer version. Not set, it looks nowhere. | not set |
