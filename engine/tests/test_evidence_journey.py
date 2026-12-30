"""A shipping session, its repair and the owner's review. Set FACTORY_SHOTS to include Chromium."""

import asyncio
import base64
import json
import os
import shlex
import subprocess
import threading
from pathlib import Path

import pytest

from factory import delivery, guide
from factory.agents.base import Message
from factory.agents.fake import steps
from factory.connectors.base import Change
from factory.modules.github import connection
from factory.modules.github.uploads import Uploads
from factory.store import now

CONSOLE = Path(__file__).resolve().parents[2] / "console"
CRITERIA = ["Show revision 2 on phones", "Keep the same book order", "Keep titles readable with large text"]
REASON = "Only test setup changed. Refresh uses the same code and book data."
BOOKS = ["The Paper Sea", "Orchard Lane", "A Quiet Sky"]
BODY = """Show reading progress on the phone.

## Evidence

Partly

The original list lacked progress. The new pictures show it on each book.
The refresh recording keeps all three titles in order. Large text still needs a device check."""
PUSH = "git push -q origin HEAD"
CLEAN = '--size phone --clean "$(git rev-parse HEAD)"'
URL = "http://reading.test/"  # served from this turn's files by the test browser


def reading_list(progress):
    rows = "".join(f"<li><strong>{book}</strong><span>{value}</span></li>"
                   for book, value in zip(BOOKS, progress, strict=True))
    return f"""<!doctype html><meta name="viewport" content="width=device-width">
<style>
body {{ margin: 30px 20px; background: #faf8f1; color: #173e38; font: 16px sans-serif }}
h1 {{ font: bold 34px Georgia, serif }} ol {{ padding:0 }}
li {{ display:flex; align-items:center; border-top:1px solid #dcdcd2; padding:18px 0; gap:13px }}
li:before {{ content:""; width:46px; height:66px; background:#365b54; border-radius:3px;
  box-shadow:inset 5px 0 #0002, inset 7px 0 #fff4 }}
li:nth-child(2):before {{ background:#af5438 }} li:last-child:before {{ background:#3d5379 }}
span {{ margin-left:auto }} button {{ padding:10px 16px; color:white; background:#365b54; border:0; border-radius:8px }}
</style><h1>Reading list</h1><ol>{rows}</ol>
<button onclick="this.textContent='Refreshing…';setTimeout(()=>location.reload(),450)">Refresh</button>"""


class StandIn:
    """Keep real local git, delivery and upload bookkeeping. No remote requests."""

    def __init__(self, live, project, upload):
        self.texts, self.sent, self.merges = [], [], []
        self.repo = live.host_repo(project)
        host = live.engine.local_host
        host.open_change, host.update_change = self.open, self.update
        host.merge_if_at, host.merges = self.merge, True
        host.uploads = lambda engine, cid, repo: Uploads(engine, cid, repo, self)
        if upload:
            with live.store.write() as conn:
                repo_id = project["repos"][0]["id"]
                cid = conn.execute("SELECT connection_id FROM repos WHERE id=?", (repo_id,)).fetchone()
                connection.save_token(conn, cid[0], "stand-in", "Local only")

    async def open(self, repo, branch, base, title, body):
        self.texts.append(body.text)
        return Change(str(len(self.texts)), "")

    async def update(self, repo, change, title, body):
        self.texts.append(body.text)

    async def merge(self, repo, change, commit):
        subprocess.run(["git", "update-ref", "refs/heads/main", commit], cwd=self.repo, check=True)
        self.merges.append(commit)
        return commit

    async def attach(self, repo, name, media_type, data, token, app_first):
        if not token:
            raise ValueError("The stand-in refused the app.")
        self.sent.append((name, data))
        return f"https://uploads.invalid/{len(self.sent)}", "token"


class Browser:
    """Use the Console's Playwright installation in place of the grey development browser."""

    def __init__(self, live):
        self.live = live

    async def ask(self, request, within):
        root = self.live.fake.turns[-1].workdir
        data = await asyncio.to_thread(console, "capture", root, json.dumps(request))
        return {"ok": True, "data": base64.b64encode(data).decode()}


def console(*args):
    return subprocess.run(["node", "scripts/evidence-review.mjs", *args], cwd=CONSOLE,
                          check=True, stdout=subprocess.PIPE, timeout=180).stdout


@pytest.mark.module(name="ideas")
@pytest.mark.parametrize("upload", [False, True], ids=["no-token", "uploads"])
def test_shipping_review(live, upload, monkeypatch):
    project = live.project("Books")
    host = StandIn(live, project, upload)
    local = live.engine.local_host
    output = Path(os.environ["FACTORY_SHOTS"]).resolve() if os.getenv("FACTORY_SHOTS") else None
    log, versions, files = [], {}, {}
    agreed = threading.Event()
    if output:
        output.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(live.engine.agents, "browser", lambda *_: Browser(live))

    def save(name, data):
        if output:
            (output / name).write_text(data if isinstance(data, str) else json.dumps(data, indent=2))

    def inspect(stage):
        ticket = live.view(key)
        # Never export session data, preview paths, owner messages or access links.
        selected = {k: ticket[k] for k in ("round", "state", "criteria_review", "evidence_summary", "designs")}
        selected["files"] = [{k: v for k, v in f.items() if k != "url"} for f in ticket["evidence"]]
        selected["agent_report"] = ticket["last_word"]["body"]
        selected["change"] = {k: ticket["change"][k] for k in ("head_commit", "checks", "can_approve", "merged_at")}
        if upload:
            save(stage + ".txt", selected)
        return ticket

    async def agent(turn, sh):
        async def run(command):
            log.append("$ " + command)
            result = (await sh(command)).out.strip()
            if result:
                log.append(result)
            return result

        async def shot(name):
            await run("git diff --exit-code HEAD")
            await run(f"factory screenshot {URL}index.html {CLEAN} --to .git/{name}.png --capture .git/{name}.json")

        async def add(name, caption, role, extra="", suffix="png"):
            result = await run(f"factory evidence add .git/{name}.{suffix} --capture .git/{name}.json --role {role} "
                               f"--scenario Phone --caption '{caption}' {extra}")
            files[name] = int(result.split("Evidence ID: ")[1])

        async def push(label, path):
            await run(f"git add {path} && git commit -qm {label} && {PUSH}")
            versions[label] = await run("git rev-parse HEAD")

        async def publish(rev, title, html):
            folder = turn.workdir / ".git" / f"v{rev}"
            folder.mkdir()
            (folder / "index.html").write_text(html)
            await run(f"factory screenshot {URL}v{rev}/index.html --size phone --to .git/v{rev}/thumbnail.png")
            await run(f"factory preview publish .git/v{rev} --title '{title}'")

        async def assess(label):
            listed = json.loads(await run("factory criteria list --json"))
            assert listed["target_commit"] == versions[label] and listed["ticket_round"] == 2
            items = listed["criteria"]
            assert [item["wording"] for item in items] == CRITERIA
            await run("factory evidence list --review")
            picture = files[label]
            record = files["refresh"]
            extra = f" --file {files['order']}" if label == "B" else ""
            claims = [
                ("demonstrated", "Progress shows as a percentage.", f"--file {picture}"),
                ("demonstrated", "All three positions match.", f"--file {record}" + extra),
                ("unverified", "No device available.", "--gaps 'Check titles at large text sizes.'"),
            ]
            for item, (result, why, support) in zip(items, claims, strict=True):
                await run(f"factory criteria report --id {item['id']} --version {item['version']} "
                          f"--round {listed['ticket_round']} --target {listed['target_commit']} "
                          f"--result {result} --explanation '{why}' {support}")
            await run("factory report --done --scope existing-visual 'Progress is visible. Order held on refresh. "
                      "Large text still needs checking.'")

        yield Message("Reading the list.")
        page = turn.workdir / "index.html"
        n = len(live.fake.turns)
        if n == 1:
            # A real earlier round supplies main and one historical attachment.
            page.write_text(reading_list(["", "", ""]))
            await publish(1, "Titles only", page.read_text())
            await push("main", "index.html")
            await shot("prior")
            await add("prior", "Titles in the original list.", "after")
            await run("factory change open --title 'List books' --body 'List books.\n\n## Evidence\n\nDone'")
            await run("factory report --done --scope new-visual 'The list is ready.'")
        elif n == 2:
            await publish(2, "Reading progress", reading_list(["p. 204", "p. 84", "p. 30"]))
            await run("factory ask --preview 2 'Use this progress layout?'")
        elif n == 3:
            assert await asyncio.to_thread(agreed.wait, 20)
            assert turn.agent_session_id and "Prototype revision 2" in turn.message
            log.append("Resumed after the owner's reply about revision 2")
            assert guide.SHIP_REVIEW in await run("factory help | grep 'When shipping'")
            assert "Percentages" in await run("factory evidence list --review")
            await run("factory criteria list")
            assert await run("git rev-parse HEAD") == versions["main"]
            await shot("main")
            await add("main", "No reading progress.", "before")
            page.write_text(reading_list(["68%", "42%", "15%"]))
            await push("A", "index.html")
            await shot("A")
            await run(f"factory record --step 'open {URL}index.html' --step 'wait 1' --step 'click button' "
                      f"--step 'wait 1.5' {CLEAN} --to .git/refresh.webm --capture .git/refresh.json")
            await add("A", "Progress on each book.", "after", f"--before {files['main']}")
            await add("refresh", "Refresh preserves book order.", "after", suffix="webm")
            await run(f"factory evidence design {files['A']} --preview 2")
            await run(f"factory change open --title 'Show reading progress' --body {shlex.quote(BODY)}")
            await assess("A")
        elif n == 4:
            log.append("Repair instructions received on A\n" + turn.message)
            assert guide.SHIP_REVIEW in turn.message and "Layout: failure" in turn.message
            await run("factory evidence list --review")
            await run("echo phone > layout.fixture")
            await push("B", "layout.fixture")
            assert await run("git diff --name-only HEAD^ HEAD") == "layout.fixture"
            assert '"status": "different"' in await run("factory evidence list --review")
            stale = await asyncio.to_thread(inspect, "stale")
            assert "different" in [g["reason"] for g in stale["evidence_summary"]["gaps"]]
            if output and upload:
                await asyncio.to_thread(console, "stale", live.base, str(key), output)
            await shot("B")
            await add("B", "Progress after fixing the test setup.", "after", f"--before {files['main']}")
            await run(f"factory evidence design {files['B']} --preview 2")
            await run(f"factory evidence reuse {files['refresh']} --target {versions['B']} --reason '{REASON}'")
            stamp = now()
            order = await run("grep -o '<strong>[^<]*' index.html | cut -c9- | tee .git/order.txt")
            assert order.splitlines() == BOOKS
            result = await run("factory evidence add .git/order.txt --role verification --source external "
                               f"--external 'Local list check' --captured-at {stamp} --state clean "
                               f"--commit {versions['B']} --caption 'Three titles in the expected order.'")
            files["order"] = int(result.split("Evidence ID: ")[1])
            body = BODY + "\nThe order check printed the same three titles."
            await run(f"factory change open --title 'Show reading progress' --body {shlex.quote(body)}")
            await assess("B")
        else:
            assert n == 5
            await run("factory criteria list")
            await run("factory evidence list --review")
            await run("factory ask 'Which device should we try?'")

    def checks(label, passed):
        log.append(f"Stand-in code host checks on {label}")
        for name in ("Build", "Order", "Layout"):
            state = "passed" if passed or name != "Layout" else "failed"
            detail = "Missing phone fixture" if state == "failed" else ""
            run = local.report_run(project["repos"][0]["host_ref"], versions[label], name, state, detail)
            log.append(f"{name}: {run['conclusion']}")
        asyncio.run(delivery.watch(live.engine, force=True))

    def wait_for(state):
        ticket = live.wait(key, state, "needs_owner", timeout=120)
        assert ticket["state"] == state, log[-4:]
        return ticket

    live.fake.script = agent
    asked = dict(project_id=project["id"], title="Reading list", wanted="Show reading progress on phones.",
                 done_when="\n".join(CRITERIA), start=True, approval=True)
    key = live.http.post("/api/tickets", json=asked).raise_for_status().json()["ticket"]["id"]
    path = f"/api/tickets/{key}/"

    def owner(action, **body):
        return live.http.post(path + action, json=body).raise_for_status().json()

    wait_for("checks")
    checks("main", True)
    owner("approve", commit=versions["main"])
    owner("design", preview_id=1, expected=None, adjustments={})
    owner("follow-up", body="Add progress to the list.")
    wait_for("needs_owner")
    for wording in CRITERIA:
        owner("criteria", wording=wording, source_ref="done_when", source_words=wording)
    reply = owner("comments", body="Use the second layout.", preview_id=2)["ticket"]
    assert reply["designs"][0]["rev"] == 1
    owner("design", preview_id=2, expected=reply["designs"][0]["id"], adjustments={"Progress": "Percentages"})
    agreed.set()
    wait_for("checks")
    checks("A", False)
    wait_for("checks")
    checks("B", True)
    ticket = inspect("review")
    assert ticket["state"] == "approval" and ticket["change"]["can_approve"]
    assert [r["conclusion"] for r in ticket["change"]["checks"]] == ["success"] * 3
    assert len(live.fake.turns) == 4 and host.merges == [versions["main"]]
    assert [g["reason"] for g in ticket["evidence_summary"]["gaps"]] == ["unverified"]
    rows = ticket["criteria_review"]["criteria"]
    assert [r["assessment"]["file_ids"] for r in rows] == [[files["B"]], [files["refresh"], files["order"]], []]
    prior, before, a, movie, b, order = ticket["evidence"]
    assert a["review"]["before_id"] == b["review"]["before_id"] == before["id"]
    assert b["design"]["decision_id"] == ticket["designs"][0]["id"] and b["design"]["rev"] == 2
    assert movie["freshness"] == dict(source=versions["A"], target=versions["B"], status="reused", reason=REASON)
    assert len(movie["reuse"]) == 1 and len({f["id"] for f in ticket["evidence"]}) == 6
    assert [f["freshness"]["status"] for f in (prior, a, movie, b, order)] == [
        "earlier_round", "different", "reused", "match", "match"]
    assert len(host.sent) == (5 if upload else 0)
    assert [name for name, _ in host.sent] == ([f["name"] for f in ticket["evidence"][:-1]] if upload else [])
    for name, data in host.sent:
        assert data == live.http.get(next(f["url"] for f in ticket["evidence"] if f["name"] == name)).content
    private = [*CRITERIA, REASON, "Percentages", "reading.test", "/api/", "/previews/", "thumbnail", "layout.fixture"]
    for row in rows:
        private.extend([row["assessment"]["explanation"], row["assessment"]["gaps"]])
    for text in host.texts:
        assert all(word not in text for word in private if word)
    final = host.texts[-1]
    assert final.count("## Evidence") == final.count("### Attached to the ticket") == 1
    assert all(final.count(f"`{f['name']}`**") == 1 for f in ticket["evidence"])
    assert final.count("https://uploads.invalid/") == len(host.sent)
    assert ("What is not shown here" if upload else "These are not shown here") in final
    if upload and output:
        console("review", live.base, str(key), output)
    else:
        owner("approve", commit=versions["B"])
        owner("follow-up", body="Try large text on a device.")
    wait_for("needs_owner")
    reopened = inspect("reopened")["criteria_review"]
    assert host.merges == [versions["main"], versions["B"]] and len(live.fake.turns) == 5
    assert reopened["target_commit"] is None and len(reopened["history"]) == 6
    assert {r["target_commit"] for r in reopened["history"]} == {versions["A"], versions["B"]}
    assert all(row["assessment"] is None for row in reopened["criteria"])
    mode = "uploads" if upload else "no-token"
    save(mode + ".txt", final)
    log += [f"Successful uploads: {len(host.sent)}. Files: {len(files)}. Turns: {len(live.fake.turns)}.",
            f"Owner approved main and B: {host.merges}. Reopened with six earlier reports and no current credit."]
    save(mode + "-cli.txt", "\n".join(log))


def test_legacy_output_and_text_only_change(live):
    """An old client's plain commands still work. A text correction can explain its exception."""
    project = live.project("Books")
    commit = ("echo 'Reading list' > title.txt && git add title.txt && git commit -qm Title", PUSH)
    live.fake.script = steps(
        *commit,
        "factory evidence add title.txt --caption 'The title printed by the command.'",
        "factory change open --title Title --body 'Title.\n\n## Evidence\n\nDone'",
        "factory report --done 'Printed the title.'")
    old = live.wait(live.ticket(project["id"], title="Print the title")["id"], "done")
    [file] = old["evidence"]
    assert not file["review"].get("role") and "freshness" not in file
    assert live.http.get(file["url"]).text == "Reading list\n"
    assert old["evidence_summary"] == dict(scope="unknown", explanation="", gaps=[], reused=[])
    live.fake.script = steps(
        "echo 'Reading list' > glossary.md && git add glossary.md && git commit -qm Glossary", PUSH,
        "factory change open --title Glossary --body 'Glossary.\n\n## Evidence\n\nNot applicable: spelling only.'",
        "factory report --scope not-applicable --explanation 'Spelling only.' --done 'Corrected the glossary.'")
    text = live.wait(live.ticket(project["id"], title="Glossary")["id"], "done")
    assert not text["evidence"]
    assert text["evidence_summary"] == dict(scope="not-applicable", explanation="Spelling only.", gaps=[], reused=[])
    if folder := os.getenv("FACTORY_SHOTS"):
        path = Path(folder)
        path.mkdir(parents=True, exist_ok=True)
        samples = [{k: ticket[k] for k in ("title", "state", "evidence_summary", "evidence")} for ticket in (old, text)]
        for sample in samples:
            for attachment in sample["evidence"]:
                attachment.pop("url")
        (path / "compatibility.txt").write_text(json.dumps(samples, indent=2))
