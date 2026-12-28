Prepare this repository for the factory's sessions: write its setup script, and say in its agents file how to set it up and how to check it.

**Why.** A session starts with git, Node and Python, and nothing else. A repository whose setup, tests or checks need other tools gets them from one setup script. The factory runs that script once, as root, when it builds this repository's image, and every later session of this repository starts with what the script installed.

**What to do**

1. **Read the repository:** its agents file (`AGENTS.md` or `CLAUDE.md`), its README, its pipelines, its package and build files. Work out which commands set it up, test it and check it, and which tools those commands need beyond what your session already has. Try the commands: one that fails because a program is not there names a tool.
2. **Write `.factory/setup.sh`,** a shell script that installs those tools and nothing else.
   - **It stands alone.** When it runs it sees no file of the repository, only itself. It must not read, copy or run anything else of the repository.
   - **It runs as root, once, with a network,** on the Debian system a session runs on. It is asked nothing, so every command must run without a question: `apt-get update` first, then `apt-get install -y --no-install-recommends`.
   - **It installs tools for every user, on the standard path:** system packages, or programs put in `/usr/local/bin`. Nothing goes in a home folder: a session runs as another user, with only the standard folders on its path.
   - **It installs tools only.** The repository's own packages, which its package installer brings, stay with each session, which installs them in its working copy.
   - **It holds no secret and needs none.**
   - **It stops at the first failure** (`set -eu`), and names a version for each tool it downloads, so that the same script installs the same tools next month.
   - If the repository needs no tool beyond git, Node and Python, write no script, and say so in your report.
3. **In the agents file, say how to set up a fresh working copy and how to run the checks,** command by command, for a session that already has the script's tools. Where there is no agents file, make `AGENTS.md`.
4. **You cannot run the script yourself:** you are not root, and must not try to be. The factory builds it once your change is open, and puts the result on this ticket for the owner. Say in your evidence which commands you could run, which you could not, and which tool each of those lacked.

Both files are on the safety floor, so the change waits for the owner's approval. When it merges, `.factory/setup.sh` becomes this repository's setup script.
