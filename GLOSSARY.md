# Glossary

The words this project uses. Only terms, no implementation. Use them exactly; do not invent
others for the same thing.

**Factory**
: The whole product.

**Owner**
: A person who decides what gets built and judges the results. The owner never reviews code;
they review outcomes.

**Engine**
: The one long-running program. It decides what to work on, runs agent sessions, holds the
gates, and keeps the record.

**Console**
: The Engine's web page for the owner: setup, tickets, what needs the owner, health.

**Previews**
: The part that serves agent-made prototypes. It is reached under the Console's own address, and
keeps every prototype page shut away from the Console.

**Store**
: The Engine's own database: one file holding what the factory is doing.

**Project**
: What the factory works on: one or more repositories. A project is made when a repository is
added, and is named after it.

**Ticket**
: One unit of work, stating what done looks like. Tickets hold the intent.

**Acceptance criterion**
: One identifiable part of what the owner wants, tied to the words it came from. Each current item has one row in **Criteria**.

**Ticket source**
: A system tickets come from: GitHub Issues, Jira, or the Console itself.

**State label**
: The one label the factory puts on a ticket's issue to show where the ticket stands. The factory
writes it and never decides anything by it.

**Code host**
: Where a repository's code, changes and checks live: GitHub, Bitbucket.

**Connection**
: One ticket source or code host the factory has been connected to.

**Change**
: A pull request on a code host, whatever that host calls it.

**Checks**
: The automatic tests a repository's changes must pass before they can merge.

**Agent**
: A coding-agent program the factory can drive, such as Claude Code, Codex or Gemini CLI.

**Adapter**
: The part of the Engine that drives one agent program and reports what it does.

**Pick**
: An agent, a model and a reasoning level, chosen together. A ticket can request an exact pick
or use the model and reasoning mapped to a provider for its difficulty.

**Provider**
: The company an agent's model use is billed to.

**Account**
: One sign-in or API key with a provider. A provider can have many.

**Session**
: One agent working on one ticket, across as many turns as it takes. It works apart from every
other session, and holds nothing of the factory's but its own working copy and its account's
sign-in.

**Workbench**
: The image a session runs from unless its repository has an image of its own. It holds only what
the factory needs to run a session.

**Setup script**
: One file of a repository, chosen by the owner, that installs the tools its work needs. The
factory runs it once, as root, when it builds the repository's image, and never in a session.

**Repository image**
: The workbench with one repository's setup script run on top. That repository's sessions run
from it.

**Fingerprint**
: What names one repository image: its setup script as the main branch has it, the workbench it
is built on, and its rebuild count. When one changes, a new image is built.

**Trial build**
: A build of a setup script as a change would leave it, made so that the owner sees whether it
builds before approving. No session runs from its image.

**Rebuild**
: The owner asking for a repository image to be built again from nothing, for newer versions of
the same tools.

**Turn**
: One stretch of a session's work, from a message it is given to the point it stops.

**Slot**
: Permission for one session to be working right now. A session that is waiting holds none:
waiting on the owner, on its checks, or on a connected machine's turn.

**Working copy**
: A session's own copy of one repository's code, where it does its work. No other session can see
it.

**Guide**
: What every session is told about the `factory` command: each thing the factory offers an agent,
and when it is worth using.

**Push gate**
: The address a session pushes to. It lets through only the session's own branch and sends it
on to the code host.

**Connected machine**
: Another computer the server can run single steps on, such as a Mac or a Windows PC. An agent's
session never moves to one. It is open to the projects the owner chose for it, and to no other.

**Offer**
: One plain fact about a connected machine, as a short word: its operating system, or a tool on
it. An agent can ask for a machine by what it must offer, instead of by its name.

**Notes**
: The owner's own words about one connected machine, for the agents of the projects it is open
to: facts about that machine, such as where a program is installed. How a repository's code is
built or tested there is not a note: it belongs in that repository's instructions for agents.

**Job**
: A command run in a ticket's folder on a connected machine, optionally followed by diagnostics.
The command's exit code decides whether the job passed or failed.

**Plain job**
: A job run over SSH. It has no desktop.

**Desktop job**
: A job run inside the desktop session of the machine's signed-in user, for a step that needs a
screen. A machine runs one at a time, and what the job started ends with it.

**Jobs at once**
: How many jobs a connected machine runs at the same time. One, unless the owner chose more.

**Machine check**
: The owner asking whether a connected machine can be used, answered by doing each thing a job
needs of it, a line for each. Not the same as checks, the tests of a repository's changes.

**Answers**
: Said of a connected machine whose last check reached it over SSH and found the tools and the
folder a job needs.

**Desktop ready**
: Said of a connected machine whose last check found its user signed in to a desktop that is not
locked, and ran a tiny desktop job there.

**Build**
: One job, or one run of a repository's checks on one commit of a change. Builds are one list.

**Safety floor**
: The kinds of change that always need the owner's approval, whatever the ticket says.

**Approval**
: The owner's yes to one change, tied to the exact version they saw.

**Phase**
: A stage a ticket passes through, recorded when it happens: draft, up next, working, checks,
approval, done. The newest says where the ticket stands.

**After the merge**
: What ran on a repository's main branch for the commit a merged change made, and how it ended.
The factory watches it; it never starts, stops or repeats any of it.

**Usage**
: What a turn used, as its agent program reported it: tokens in, tokens out, tokens read from a
cache, and its cost in money when the program gives one.

**Evidence**
: What an agent shows to back its claim about its work: what it saw, what it ran, and what it
could not check. It is the agent's claim, not proof; the checks decide pass or fail.

**Evidence scope**
: The kind of work the agent declares for a particular ticket round and revision. It tells
the owner whether to expect pictures and a baseline.

**Evidence gap**
: Something the agent has yet to show for the revision under review. A gap can remain
even when every check passes.

**Assessment**
: The agent's account of one acceptance criterion for a particular version of the work,
with its supporting files, explanation and gaps. **Unassessed** means the current wording and revision have no such report.

**Baseline**
: The Before file an agent explicitly links to an After file for comparison. Several results
can share one baseline.

**Comparison**
: One After and its linked Before, shown together on the ticket. Each file keeps its own
caption and original link.

**Freshness**
: How the version an agent reports capturing relates to the revision under review in this
ticket round. A clean capture of that exact revision is a match. An explanation of reuse
applies to one target and leaves the original capture version visible.

**Evidence browser**
: A browser the factory starts beside a session, so that its agent can take a picture or a
recording of the web pages it is serving. It holds nothing of the factory's.

**Upload token**
: A token of the owner's own, given to a connection so that the factory can show evidence on a
change. It is used for nothing else.

**Follow-up**
: Work that follows a finished ticket. The owner can reopen it for a correction or create a
linked ticket for related work. The linked ticket gets a copy of the original request and discussion.

**Idea**
: Something the owner might pursue. It belongs to a project, or to the ideas repository. Either way
it is never one of a project's tickets, and exploring it carries no commitment to build.

**Idea of a project**
: An idea explored against a project's real code, in a copy of one of its repositories that starts
from the newest main branch at every round. It lives in the factory only, never as an issue.

**Ideas repository**
: The one repository ideas with no project belong to, apart from every project. Those ideas are
explored in a copy of it, its issues are ideas, and prototypes are saved in it.

**Plan now**
: Planning an idea of a project straight away, with no round of exploring. The planning agent is
told so, and interviews the owner on whatever is open.

**Make one ticket**
: Turning an explored idea of a project into one draft ticket in its repository, carrying the brief
and the owner's decisions. It starts nothing.

**Prototype**
: A small set of static pages an agent makes to show how something could look or feel.

**Agreed design**
: The prototype revision and adjustments the owner explicitly chose for the work.

**Adjustment**
: A named setting the owner changed while trying a prototype, sent back with their reply.

**Round**
: One turn of exploring an idea, ending in a finding or in one decision for the owner.

**Decision card**
: One choice for the owner, with its options, what each gains and loses, and a recommendation.

**Run review**
: An agent's look back over the factory's recent work for waste, ending in findings and suggested
tickets. It starts nothing.

**Suggested ticket**
: A draft ticket a run review filed. It stays a draft until the owner starts it.

**Hint**
: A short message from the Engine to an open page of the Console, naming what changed. It never
carries the change itself: the page loads that again.

**Notification**
: A message from the factory to the owner, which opens the page it is about.

**Incoming notification**
: A message from a ticket source or a code host to the factory, saying that something changed.
The factory takes it as a reason to look, never as the truth.

**Delivery**
: One incoming notification as its sender records it: what was sent, when, and what came back.

**Public address**
: An https address the owner brings and points at the one path of the factory where incoming
notifications arrive. Neither the Console nor a prototype is ever served there.

**Setup code**
: The one-time code a fresh install prints. Whoever enters it becomes the first owner.

**Readiness**
: What a fresh install still needs before it can ship a ticket, worked out from facts each time
it is asked.

**Cleanup**
: The factory removing what nothing needs any more: the working copies of sessions long over, and
images of its own that are no longer used. Once a day, and when the owner asks.

**Version**
: The factory's own code at one commit, named by the short form of that commit. A factory runs
one version at a time, and an update replaces it by a newer one.

**Published images**
: The factory's images as its pipeline publishes them for each version, for a server to pull
instead of building them from a clone.
