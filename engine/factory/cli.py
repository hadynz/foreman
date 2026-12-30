"""The `factory` command: how an agent session asks and tells the factory things.

It holds no logic and no credential beyond the session's own key. Each call is one request to the
Engine on the same server; the Engine does the work. A refusal is printed as the Engine wrote it:
it says what was wrong and what would pass.

This file is the one list of the commands. `factory help` and the tests read it through `parser()`
(`factory.guide`), so a command added here reaches the agents: give each a `help` line that says
what it is for. The file is copied into the workbench alone and must need only Python's own library.

Exit codes: 0 done, 1 refused, 2 the command was used wrongly. For a job on a connected machine
(`factory run`, `factory job wait`): 3 the job failed or was cancelled, 75 the job is not over yet.

`factory screenshot` is a picture of a web page the session is serving, taken by its evidence browser.
A picture of a connected machine's desktop is another command, `factory desktop screenshot`.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import re
import shlex
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterable
from datetime import UTC, datetime

JOB_FAILED, NOT_OVER = 3, 75  # exit codes of a job that failed, and of one that is not over yet
WAIT = 110  # seconds `factory run` waits unless told otherwise: under the two minutes many agent programs allow a call
OVER = ("done", "failed", "cancelled")


class Refusal(Exception):
    """The Engine refused, or did not answer. The message is what to print."""


def _open(method: str, path: str, body: dict | Iterable[bytes] | None = None, size: int = 0, timeout: float = 120):
    """One request to the Engine, carrying the session's key. Returns the open answer."""
    url, key = os.environ.get("FACTORY_URL"), os.environ.get("FACTORY_SESSION_KEY")
    if not url or not key:
        sys.exit("factory: this command works only inside a factory session.")
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    data = body
    if isinstance(body, dict):
        data = json.dumps(body).encode()
    elif body is not None:  # sent as it is read, never held whole
        headers |= {"Content-Type": "application/octet-stream", "Content-Length": str(size)}
    request = urllib.request.Request(url + path, data=data, method=method, headers=headers)
    try:
        return urllib.request.urlopen(request, timeout=timeout)
    except urllib.error.HTTPError as refused:
        try:
            message = json.load(refused)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            message = f"the factory answered {refused.code}"
        raise Refusal(message) from None
    except (urllib.error.URLError, OSError) as problem:
        why = getattr(problem, "reason", problem)
        raise Refusal(f"the factory did not answer ({why}). Try again in a moment.") from None


def _call(method: str, path: str, body: dict | Iterable[bytes] | None = None, size: int = 0, timeout: float = 120):
    try:
        with _open(method, path, body, size, timeout) as response:
            return json.load(response)
    except Refusal as refusal:
        sys.exit(f"factory: {refusal}")


def _session_help(_: argparse.Namespace) -> None:
    print(_call("GET", "/session-api/help")["text"])


def _ticket_show(_: argparse.Namespace) -> None:
    ticket = _call("GET", "/session-api/ticket")["ticket"]
    print(f"{ticket['key']}  {ticket['title']}")
    if ticket.get("explores_project"):  # an idea of a project: its code is read, and nothing is pushed
        print(f"An idea of the project {ticket['project']}, explored in its repository {ticket['repo']}. "
              "You read the code; nothing is pushed.\n")
    elif ticket["project"]:
        print(f"Project: {ticket['project']}    Repository: {ticket['repo']}    Your branch: {ticket['branch']}\n")
    elif ticket.get("kind") == "review":  # a run review belongs to no project either
        print("A run review: it belongs to no project, and changes no code.\n")
    else:  # an idea belongs to no project, and has nothing to push
        print("An idea: it belongs to no project yet.\n")
    if ticket.get("prototype_first"):
        print("This ticket asks for a prototype, and the owner's answer, before any code.\n")
    if context := ticket.get("follow_up_context"):
        _follow_up_context(context)
    print(f"What is wanted:\n{ticket['wanted']}\n")
    _pictures(ticket.get("pictures"), "The owner pasted these pictures with the ticket")
    print(f"What done looks like:\n{ticket['done_when'] or '(not stated)'}\n")
    if ticket.get("open_tickets"):
        print("Other open tickets of this project, newest first:")
        for other in ticket["open_tickets"]:
            print(f"- {other['key']} ({other['state'].replace('_', ' ')}): {other['title']}")
        print()
    if ticket.get("kind") == "idea":
        _settled(ticket)
    if not ticket["comments"]:
        print("Comments: none yet.")
        return
    print("Comments, oldest first:")
    for comment in ticket["comments"]:
        revision = ""
        if comment.get("preview_id") is not None:
            revision = f"Prototype revision {comment['preview_rev']} (ID {comment['preview_id']})\n"
        print(f"\n[{comment['created_at']}] {comment['who']} ({comment['author']}):\n{revision}{comment['body']}")
        _pictures(comment.get("pictures"), "The owner pasted these pictures with it")


def _follow_up_context(context: dict) -> None:
    """Keep the earlier thread visibly separate from the new request and its own comments."""
    print(f"Background from {context['key']} (completed ticket, for reference only):")
    lines = [context["title"], "Original request: " + context["wanted"]]
    if context["done_when"]:
        lines.append("Done when: " + context["done_when"])
    comments = context["comments"]
    last = next((c for c in reversed(comments) if c["who"] == "agent"), None)
    for comment in comments:
        label = "Final report" if comment is last else comment["who"]
        lines.append(f"{label}: {comment['body']}")
    for line in "\n".join(lines).splitlines():
        print(f"> {line}")
    print("\nCurrent ticket:")


def _pictures(pictures: list[dict] | None, intro: str) -> None:
    """The pictures the owner pasted, each with the number that `factory ticket picture` takes."""
    if not pictures:
        return
    print(f"{intro}. Save one to look at with `factory ticket picture <number> --to <file>`:")
    for picture in pictures:
        print(f"- {picture['id']}: {picture['name']} ({picture['media_type']}, {picture['size'] // 1024} KB)")
    print()


def _ticket_picture(args: argparse.Namespace) -> None:
    found = _call("GET", f"/session-api/picture/{args.number}")
    try:
        with open(args.to, "wb") as file:
            file.write(base64.b64decode(found["data"]))
    except OSError as problem:
        sys.exit(f"factory: could not write {args.to}: {problem.strerror}. Give a path in your working copy.")
    print(f"Saved {found['name']} to {args.to}. Do not commit it.")


def _settled(idea: dict) -> None:
    """What an idea's exploring settled: the newest brief, and each decision with the owner's answer."""
    if not idea.get("rounds"):
        print("Rounds: none yet. This idea has not been explored.\n")
        return
    print(f"Rounds so far: {idea['rounds']}. The newest brief:\n{idea.get('brief') or '(none written yet)'}\n")
    if not idea.get("decisions"):
        print("Decisions the owner answered: none yet.\n")
        return
    print("Decisions the owner answered, oldest first:")
    for decision in idea["decisions"]:
        answer = decision["answer"] or "in their own words"
        words = f" They said: {decision['words']}" if decision["words"] else ""
        print(f"- Round {decision['round']}: {decision['question']} → {answer}.{words}")
        for name, value in (decision.get("adjustments") or {}).items():
            print(f"  - Setting changed in the prototype: {name}: {value}")
    print()


def _ask(args: argparse.Namespace) -> None:
    if args.not_blocking:
        if args.preview is not None:
            sys.exit("factory: --preview goes with a blocking question.")
        choice = {"question": args.question, "options": args.option or []}
        print(_call("POST", "/session-api/choice", choice)["message"])
        return
    if args.option:
        sys.exit("factory: --option goes with --not-blocking. A blocking question takes the owner's own words.")
    body = {"question": args.question, "preview_id": args.preview}
    print(_call("POST", "/session-api/ask", body)["message"])


def _read(path: str, what: str) -> str:
    try:
        with open(path, encoding="utf-8") as file:
            return file.read()
    except OSError as problem:
        sys.exit(f"factory: could not read {path}: {problem.strerror}. Give the path of {what}.")


def _round_publish(args: argparse.Namespace) -> None:
    try:
        round_ = json.loads(_read(args.file, "the JSON file you wrote"))
    except ValueError as problem:
        sys.exit(f"factory: {args.file} is not JSON ({problem}). Write the round as one JSON object.")
    print(_call("POST", "/session-api/round", {"round": round_})["message"])


def _ticket_draft(args: argparse.Namespace) -> None:
    body = {
        "title": args.title,
        "wanted": _read(args.wanted_file, "a file saying what is wanted"),
        "done_when": _read(args.done_when_file, "a file saying what done looks like") if args.done_when_file else "",
        "depends_on": args.depends_on or [],
        "project": args.project,
        "repo": args.repo,
    }
    if args.measures_file:
        try:
            body["measures"] = json.loads(_read(args.measures_file, "the private measures for this suggestion"))
        except ValueError:
            sys.exit("factory: write the measures as a JSON list, one object per fix.")
        if not isinstance(body["measures"], list):
            sys.exit("factory: --measures-file takes a JSON list, one object per fix.")
    print(_call("POST", "/session-api/draft", body)["message"])


def _preview_publish(args: argparse.Namespace) -> None:
    if not os.path.isfile(os.path.join(args.folder, "index.html")):
        sys.exit(f"factory: {args.folder} needs an index.html at its top. Publish the folder that holds it.")
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w:gz") as tar:
        tar.add(args.folder, arcname=".")
    body = {"title": args.title, "archive": base64.b64encode(packed.getvalue()).decode()}
    print(_call("POST", "/session-api/preview", body)["message"])


def _save_capture(args: argparse.Namespace, data: bytes, source: str, machine: str | None = None) -> None:
    """An optional local record, explicitly supplied again on add. Never guess from a filename."""
    path = args.capture
    if not path:
        return
    record = {
        "source": source, "captured_at": datetime.now(UTC).isoformat(), "sha256": hashlib.sha256(data).hexdigest(),
    }
    if args.clean is not None:
        record.update(state="clean", commit_id=args.clean)
    if args.changed is not None:
        record.update(state="changed")
        if args.changed:
            record["base_commit"] = args.changed
    if machine:
        record["machine"] = machine
    try:
        with open(path, "x", encoding="utf-8") as file:
            json.dump(record, file)
    except OSError as problem:
        sys.exit(f"factory: saved the evidence but could not create {path}: {problem.strerror}. Use a new file.")


def _evidence_add(args: argparse.Namespace) -> None:
    try:
        with open(args.file, "rb") as file:
            data = file.read()
    except OSError as problem:
        sys.exit(f"factory: could not read {args.file}: {problem.strerror}. Give the path of a file you made.")
    body = {"name": os.path.basename(args.file), "caption": args.caption, "data": base64.b64encode(data).decode()}
    for key in ("role", "scenario", "source", "machine", "external", "state", "commit_id", "base_commit",
                "captured_at", "preview_id", "before_id"):
        if (value := getattr(args, key)) is not None:
            body[key] = value
    if args.capture:
        try:
            record = json.loads(_read(args.capture, "the capture record"))
        except ValueError:
            sys.exit("factory: give a JSON capture record.")
        if not isinstance(record, dict) or record.pop("sha256", None) != hashlib.sha256(data).hexdigest():
            sys.exit("factory: the capture record does not match this file.")
        for key, value in record.items():
            if key not in ("source", "machine", "external", "state", "commit_id", "base_commit", "captured_at"):
                sys.exit("factory: unexpected field in the capture record.")
            if key in body and body[key] != value:
                sys.exit(f"factory: {key} conflicts with the capture record.")
            body[key] = value
    answer = _call("POST", "/session-api/evidence", body)
    print(answer["message"])
    if "id" in answer:
        print(f"Evidence ID: {answer['id']}")


def _evidence_list(args: argparse.Namespace) -> None:
    answer = _call("GET", "/session-api/evidence" + ("?review=true" if args.review else ""))
    print(f"Current ticket round: {answer['ticket_round']}")
    for ref in answer.get("references", []):
        label = "Agreed design" if ref.get("id") else "Prototype only"
        print(f"{label}: " + json.dumps(ref, ensure_ascii=False))
    if not answer["evidence"]:
        print("No evidence attached.")
    for item in answer["evidence"]:
        print(f"ID {item['id']}  {item['name']}  {item['caption']}".rstrip())
        if review := item.get("review"):
            print("  " + json.dumps(review, ensure_ascii=False))
        if design := item.get("design"):
            print("  Design reference: " + json.dumps(design, ensure_ascii=False))
        if freshness := item.get("freshness"):
            print("  Freshness: " + json.dumps(freshness, ensure_ascii=False))
        for reuse in item.get("reuse", []):
            print("  Reuse: " + json.dumps(reuse, ensure_ascii=False))


def _evidence_design(args: argparse.Namespace) -> None:
    body = {"evidence_id": args.id, "preview_id": args.preview}
    print(_call("POST", "/session-api/evidence/design", body)["message"])


def _evidence_reuse(args: argparse.Namespace) -> None:
    body = {"evidence_id": args.id, "target_commit": args.target, "reason": args.reason}
    print(_call("POST", "/session-api/evidence/reuse", body)["message"])


def _criteria_list(args: argparse.Namespace) -> None:
    view = _call("GET", "/session-api/criteria")
    if args.json:
        print(json.dumps(view, ensure_ascii=False, indent=2))
        return
    print(f"Round {view['ticket_round']}  Target: {view['target_commit'] or 'none'}")
    print("What done looks like:", view["done_when"] or "(not stated)")
    if not view["criteria"]:
        print("No criteria listed.")
    captures = {f["id"]: f.get("review", {}) for f in view["files"]}
    for item in view["criteria"]:
        print(f"ID {item['id']} v{item['version']} ({item['authority']})  {item['wording']}")
        print(f"  {item['source_ref']}: {item['source_words']}")
        report = item["assessment"]
        if not report:
            print("  Unassessed for this version.")
            continue
        print(f"  {report['result']}: {report['explanation']}")
        for file_id in report["file_ids"]:
            capture = captures[file_id]
            source = capture.get("commit_id") or capture.get("state", "unknown")
            print(f"  Evidence ID {file_id}  Captured on: {source}")
        if report["gaps"]:
            print("  Gaps:", report["gaps"])
        if report["not_applicable_reason"]:
            print("  Evidence does not apply:", report["not_applicable_reason"])
    for report in view["history"]:
        print(f"Earlier report for ID {report['criterion_id']} v{report['version']}, round {report['ticket_round']}, "
              f"target {report['target_commit'] or 'none'}: {report['result']} ({report['reason']})")
    print("Use --json for source references and full history. See factory evidence list for capture versions.")


def _criteria_write(args: argparse.Namespace) -> None:
    body = {"ticket_round": args.round, "target_commit": None if args.target == "none" else args.target}
    if args.criteria_command == "propose":
        body.update(wording=args.wording, source_ref=args.source, source_words=args.quote)
        item = _call("POST", "/session-api/criteria/propose", body)
        print(f"Criterion ID {item['id']} v{item['version']}")
    else:
        body.update(criterion_id=args.id, version=args.version, result=args.result, explanation=args.explanation,
                    gaps=args.gaps, not_applicable_reason=args.not_applicable, file_ids=args.file)
        report = _call("POST", "/session-api/criteria/report", body)
        print(f"Assessment ID {report['id']}")


def _report(args: argparse.Namespace) -> None:
    body = {"words": args.words, "done": args.done}
    if args.scope:
        body["scope"] = args.scope
    if args.explanation:
        body["explanation"] = args.explanation
    print(_call("POST", "/session-api/report", body)["message"])


def _change_open(args: argparse.Namespace) -> None:
    if args.body_file:
        try:
            with open(args.body_file, encoding="utf-8") as file:
                body = file.read()
        except OSError as problem:
            why = problem.strerror
            sys.exit(f"factory: could not read {args.body_file}: {why}. Give the path of a file you wrote.")
    else:
        body = args.body
    print(_call("POST", "/session-api/change", {"title": args.title, "body": body})["message"])


# --- steps on a connected machine ---------------------------------------------------------------


def _say(words: str) -> None:
    """Something the factory says about a job. A job's own output goes to standard output; this does not."""
    print(f"factory: {words}", file=sys.stderr, flush=True)


def _top() -> str:
    """The top of the working copy this was run in."""
    found = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if found.returncode != 0:
        sys.exit("factory: run this from inside your working copy.")
    return found.stdout.strip()


def _pack(top: str):
    """The working copy as a tar archive in a temporary file: the files git knows and the new ones
    it does not ignore. Nothing of `.git`, and nothing git ignores."""
    listed = subprocess.run(
        ["git", "-C", top, "ls-files", "-z", "--cached", "--others", "--exclude-standard"], capture_output=True
    )
    if listed.returncode != 0:
        sys.exit(f"factory: git could not list the working copy: {listed.stderr.decode(errors='replace').strip()}")
    packed = tempfile.TemporaryFile()
    with tarfile.open(fileobj=packed, mode="w") as tar:
        for name in listed.stdout.split(b"\0"):
            path = os.path.join(top, os.fsdecode(name))
            if name and os.path.lexists(path):  # a file deleted but not yet committed is left out
                tar.add(path, arcname=os.fsdecode(name), recursive=False)
    return packed


def _where(job: dict) -> str:
    key, machine, state = job["key"], job["machine"], job["state"]
    if state == "waiting":
        words = f"{key} is waiting its turn on {machine}"
        if job["holding"]:
            held = ", ".join(f"{h['key']} of {h['ticket']}" for h in job["holding"])
            words += f". Running there now: {held}. Ahead of it in the queue: {job['ahead']}"
        return words + "."
    if state == "running":
        return f"{key} is running on {machine}."
    if state == "done":
        return f"{key} is done."
    return f"{key} {'was cancelled' if state == 'cancelled' else 'failed'}. {job['reason']}".rstrip()


def _diagnostics(job: dict) -> str:
    if job.get("diagnostics_exit_code") is not None:
        return f"Diagnostics exited {job['diagnostics_exit_code']}."
    if job.get("diagnostics_error"):
        return f"Diagnostics stopped. {job['diagnostics_error']}"
    if job.get("diagnostics") and job["state"] == "running" and job["exit_code"] is not None:
        return f"The command exited {job['exit_code']}. Diagnostics are running."
    return ""


def _fetch(key: str, paths: list[str]) -> None:
    """Bring result files back from the ticket's folder on the job's machine, into the working copy."""
    top = _top()
    with _open("POST", f"/session-api/jobs/{key}/files", {"paths": paths}, timeout=700) as answer:
        names = []
        try:
            with tarfile.open(fileobj=answer, mode="r|") as tar:
                for member in tar:
                    tar.extract(member, top, filter="data")  # plain files and folders inside the working copy only
                    if not member.isdir():
                        names.append(member.name)
        except (tarfile.TarError, OSError) as problem:
            raise Refusal(f"the files could not be unpacked: {problem}") from None
    _say(f"Brought back from {key}: {', '.join(names) or 'nothing'}.")


def _follow(key: str, after: int, wait: float) -> None:
    """Print a job's output as it arrives, for at most `wait` seconds, then exit with how it stands."""
    until, seen = time.monotonic() + wait, ""
    while True:
        left = max(0.0, until - time.monotonic())
        query = urllib.parse.urlencode({"after": after, "seen": seen, "wait": f"{left:.1f}"})
        answer = _call("GET", f"/session-api/jobs/{key}/follow?{query}", timeout=left + 60)
        job, after = answer["job"], answer["next"]
        if answer["output"]:
            sys.stdout.write(answer["output"])
            sys.stdout.flush()
        if answer["more"]:
            continue
        if job["state"] != seen:
            seen = job["state"]
            _say(_where(job))
        if job["state"] in OVER:
            break
        if time.monotonic() >= until:
            _say(
                f"{key} is still {job['state']} after {wait:.0f} seconds. It carries on without you. "
                f"Wait for it with: factory job wait {key}"
            )
            sys.exit(NOT_OVER)
    if result := _diagnostics(job):
        _say(result)
    if job["gets"] and job["state"] != "cancelled":
        try:
            _fetch(key, [])
        except Refusal as refusal:
            _say(str(refusal))
            if job["state"] == "done":
                sys.exit(1)
    sys.exit(0 if job["state"] == "done" else JOB_FAILED)


def _run(args: argparse.Namespace) -> None:
    command = args.command[0] if len(args.command) == 1 else shlex.join(args.command)
    needs = [word.strip() for word in (args.needs or "").split(",") if word.strip()]
    job = {"on": args.on, "needs": needs or None, "get": args.get or [], "command": command, "desktop": args.desktop}
    if args.diagnostics is not None:
        job["diagnostics"] = args.diagnostics
    agreed = _call("POST", "/session-api/jobs/check", job)  # refused here, before anything is packed
    if agreed.get("note"):
        _say(agreed["note"])
    with _pack(_top()) as packed:
        size = packed.tell()
        if size > agreed["largest_copy"]:
            most = agreed["largest_copy"] // 1024**3
            sys.exit(f"factory: the working copy is {size // 1024**2} MB packed; a job takes at most {most} GB.")
        packed.seek(0)
        head = json.dumps(job).encode() + b"\n"

        def body():
            yield head
            while piece := packed.read(1024 * 1024):
                yield piece

        made = _call("POST", "/session-api/jobs", body(), len(head) + size, timeout=3600)["job"]
    _follow(made["key"], 0, args.wait)


def _job_wait(args: argparse.Namespace) -> None:
    job = _call("GET", f"/session-api/jobs/{args.key}")["job"]
    _follow(job["key"], job["log_size"], args.wait)  # from here on: what came before was already printed


def _job_show(args: argparse.Namespace) -> None:
    job = _call("GET", f"/session-api/jobs/{args.key}")["job"]
    print(_where(job))
    print(f"Command: {job['command']}")
    print(f"Queued {job['queued_at']}, started {job['started_at'] or '-'}, ended {job['ended_at'] or '-'}")
    if job["exit_code"] is not None:
        print(f"Exit code: {job['exit_code']}")
    if job.get("diagnostics"):
        print(f"Diagnostics: {job['diagnostics']}")
        if result := _diagnostics(job):
            print(result)
    if job["gets"]:
        print(f"Files to bring back: {', '.join(job['gets'])}")
    if job["tail"]:
        cut = " (the middle of the log was cut: it was too long)" if job["log_cut"] else ""
        print(f"\nThe end of its output{cut}:\n{job['tail']}")


def _job_get(args: argparse.Namespace) -> None:
    try:
        _fetch(_call("GET", f"/session-api/jobs/{args.key}")["job"]["key"], args.path)
    except Refusal as refusal:
        sys.exit(f"factory: {refusal}")


def _job_cancel(args: argparse.Namespace) -> None:
    print(_call("POST", f"/session-api/jobs/{args.key}/cancel")["message"])


def _desktop_screenshot(args: argparse.Namespace) -> None:
    needs = [word.strip() for word in (args.needs or "").split(",") if word.strip()]
    try:
        with _open("POST", "/session-api/desktop/screenshot", {"on": args.on, "needs": needs or None}) as answer:
            machine, note = answer.headers.get("X-Factory-Machine"), answer.headers.get("X-Factory-Note")
            picture = answer.read()
    except Refusal as refusal:
        sys.exit(f"factory: {refusal}")
    path = args.to or f"desktop-{machine}.png"
    try:
        with open(path, "wb") as file:
            file.write(picture)
    except OSError as problem:
        sys.exit(f"factory: could not write {path}: {problem.strerror}. Give --to a path inside your working copy.")
    _save_capture(args, picture, "machine", machine)
    print(f"Saved a picture of the desktop of {machine} as {path}. {note or ''}".rstrip())


# --- the evidence browser: a picture or a recording of the web pages a session is serving ----------


def _keep(path: str, data: str, what: str, args: argparse.Namespace) -> None:
    """Write what the Engine took out of the browser where the agent said."""
    try:
        with open(path, "wb") as file:
            contents = base64.b64decode(data)
            file.write(contents)
        _save_capture(args, contents, "browser")
    except OSError as problem:
        sys.exit(f"factory: could not write {path}: {problem.strerror}. Give --to a path inside your working copy.")
    except ValueError:
        sys.exit(f"factory: the {what} did not arrive whole. Run the command again.")


def _screenshot(args: argparse.Namespace) -> None:
    asked = {"address": args.address, "size": args.size, "full_page": args.full_page}
    asked |= {"wait_until": args.wait_until, "wait_for": args.wait_for}
    taken = _call("POST", "/session-api/browser/screenshot", asked)
    path = args.to or "screenshot.png"
    _keep(path, taken["data"], "picture", args)
    print(f"Saved a picture of {taken['address']} ({taken['size']}) as {path}. {taken['note']}".rstrip())


def _record(args: argparse.Namespace) -> None:
    steps = list(args.step or [])
    if args.steps_file:
        lines = _read(args.steps_file, "a file with one step on each line").splitlines()
        steps += [line for line in lines if line.strip() and not line.lstrip().startswith("#")]
    if not steps:
        example = '--step "open http://localhost:3000" --step "click #save"'
        sys.exit(f"factory: a recording needs steps: {example}, or --steps-file.")
    taken = _call("POST", "/session-api/browser/record", {"steps": steps, "size": args.size})
    path = args.to or "recording.webm"
    _keep(path, taken["data"], "recording", args)
    if taken["failed"]:
        sys.exit(f"factory: {taken['failed']} What was recorded up to there is saved as {path}.")
    print(f"Saved a recording of {len(steps)} steps ({taken['size']}) as {path}. {taken['note']}".rstrip())


def _browser(_: argparse.Namespace) -> None:
    there = _call("POST", "/session-api/browser/address")
    print(there["address"])
    _say(
        f"A browser ({there['browser']}) takes connections there, from this session only, over the DevTools "
        "protocol that Chromium speaks (CDP). It is removed after 15 minutes with nothing asked of it through "
        "`factory`: run this again before each use."
    )


def _desk(desktop: dict) -> str:
    """Whether desktop jobs can run on a machine, in a few words."""
    if not desktop["supported"]:
        return "no desktop jobs"
    if desktop["ok"] is None:
        return "desktop jobs not checked yet"
    return "desktop jobs ready" if desktop["ok"] else f"desktop jobs not ready: {desktop['message']}"


def _machines(_: argparse.Namespace) -> None:
    answer = _call("GET", "/session-api/machines")
    if not answer["machines"]:
        print("No connected machine is open to this project. The owner chooses which projects may use one.")
    for machine in answer["machines"]:
        offers = f"; offers {', '.join(machine['offers'])}" if machine["offers"] else ""
        if machine["ok"] is None:
            health = "not checked yet"
        else:
            health = "answers" if machine["ok"] else f"cannot be reached: {machine['message']}"
        queue = f"{len(machine['running'])} running, {machine['waiting']} waiting"
        at_once = f"{machine['jobs_at_once']} job{'' if machine['jobs_at_once'] == 1 else 's'} at once"
        print(f"{machine['name']} ({machine['os']}{offers}): {health}; {_desk(machine['desktop'])}; {at_once}; {queue}")
        for line in machine["notes"].splitlines():
            print(f"    {line}")


def parser() -> argparse.ArgumentParser:
    """Every command, with its flags and what it is for."""
    about = "Ask and tell the factory things, from inside a session. `factory help` says what this session can use."
    parser = argparse.ArgumentParser(prog="factory", description=about)
    commands = parser.add_subparsers(dest="command", required=True, metavar="<command>")

    help_ = commands.add_parser(
        "help", help="what this session has, as it is now: its ticket, its commands, and the machines open to it"
    )
    help_.set_defaults(run=_session_help)

    ticket = commands.add_parser("ticket", help="read the ticket you are working on")
    ticket_commands = ticket.add_subparsers(dest="ticket_command", required=True, metavar="show|picture|draft")
    ticket_commands.add_parser("show", help="print the ticket and every comment on it").set_defaults(run=_ticket_show)
    picture = ticket_commands.add_parser(
        "picture", help="save one picture the owner pasted on the ticket, to look at: the numbers are in `ticket show`"
    )
    picture.add_argument("number", type=int, help="the picture's number, as `factory ticket show` lists it")
    picture.add_argument("--to", required=True, metavar="FILE", help="where to save it, in your working copy")
    picture.set_defaults(run=_ticket_picture)
    draft = ticket_commands.add_parser(
        "draft", help="file one piece of work, other than this ticket's own, as a draft ticket the owner can start"
    )
    draft.add_argument("--title", required=True, metavar="WORDS", help="what the ticket delivers")
    draft.add_argument("--wanted-file", required=True, metavar="FILE", help="a file saying what is wanted")
    draft.add_argument("--done-when-file", metavar="FILE", help="a file saying what done looks like")
    draft.add_argument(
        "--depends-on", action="append", metavar="KEY", help="the key of an earlier draft this one builds on"
    )
    draft.add_argument("--project", metavar="NAME", help="in a run review: the name of the project the ticket is for")
    draft.add_argument(
        "--repo",
        metavar="NAME",
        help="the repository of the project that the ticket works in, when the project has several",
    )
    draft.add_argument(
        "--measures-file", metavar="FILE", help="in a run review: a private JSON list of measures, one per fix"
    )
    draft.set_defaults(run=_ticket_draft)

    round_ = commands.add_parser("round", help="when exploring an idea: publish a finding or a decision")
    round_commands = round_.add_subparsers(dest="round_command", required=True, metavar="publish")
    publish = round_commands.add_parser(
        "publish", help="when exploring an idea: publish the round written in a JSON file"
    )
    publish.add_argument("--file", required=True, metavar="FILE", help="the round, as one JSON object")
    publish.set_defaults(run=_round_publish)

    preview = commands.add_parser("preview", help="show the owner a prototype: a folder of static files")
    preview_commands = preview.add_subparsers(dest="preview_command", required=True, metavar="publish")
    show = preview_commands.add_parser(
        "publish", help="show the owner a prototype: publish a folder that has an index.html at its top"
    )
    show.add_argument("folder", help="the folder to publish")
    show.add_argument("--title", default="", metavar="WORDS", help="what the prototype shows")
    show.set_defaults(run=_preview_publish)

    ask = commands.add_parser("ask", help="ask the owner a question, then end your turn")
    ask.add_argument("question", help="the question, in quotes")
    ask.add_argument("--preview", type=int, help="the prototype ID returned by preview publish")
    ask.add_argument(
        "--not-blocking",
        action="store_true",
        help="leave the owner a choice without waiting for it: carry on and finish your work",
    )
    ask.add_argument(
        "--option", action="append", metavar="WORDS", help="with --not-blocking: one option to pick (repeat for each)"
    )
    ask.set_defaults(run=_ask)

    criteria = commands.add_parser("criteria", help="review this ticket's private acceptance criteria")
    actions = criteria.add_subparsers(dest="criteria_command", required=True, metavar="list|propose|report")
    read = actions.add_parser("list", help="read the criteria, assessments, round and target revision")
    read.add_argument("--json", action="store_true", help="include source references and complete history as JSON")
    read.set_defaults(run=_criteria_list)
    propose = actions.add_parser("propose", help="propose one item quoting the ticket or an owner comment")
    propose.add_argument("--wording", required=True, help="the proposed criterion")
    propose.add_argument("--source", required=True,
                         help="use wanted, done_when or comment:ID from criteria list --json")
    propose.add_argument("--quote", required=True, help="exact words from that source")
    assess = actions.add_parser("report", help="assess one wording version privately for the listed round and target")
    assess.add_argument("--id", type=int, required=True, help="criterion ID")
    assess.add_argument("--version", type=int, required=True, help="wording version")
    assess.add_argument("--result", required=True, choices=("demonstrated", "partly_demonstrated", "unverified"),
                        help="what was demonstrated for this version")
    assess.add_argument("--explanation", required=True, help="what the agent saw or could not verify")
    assess.add_argument("--gaps", default="", help="what remains to check")
    assess.add_argument("--file", action="append", type=int, default=[], metavar="ID", help="evidence ID, repeatable")
    assess.add_argument("--not-applicable", metavar="REASON", help="why evidence does not apply")
    for action in (propose, assess):
        action.add_argument("--round", type=int, required=True, help="ticket round from criteria list")
        action.add_argument("--target", required=True, help="full target commit from criteria list, or none")
        action.set_defaults(run=_criteria_write)

    evidence = commands.add_parser("evidence", help="attach what backs your claim: a screenshot, a recording, output")
    evidence_commands = evidence.add_subparsers(dest="evidence_command", required=True, metavar="add|list|reuse|design")
    add = evidence_commands.add_parser(
        "add", help="attach one file to the ticket and return its evidence ID",
        description="Record the source, time and version when taking the file. Supply those facts here even if "
        "you have pushed since. Omit unknown facts. Only the name, caption and usual uploads go to the code host.",
    )
    add.add_argument("file", help="an image, a recording, or a text file of output")
    add.add_argument(
        "--caption", default="", metavar="WORDS", help="one sentence: what it shows and what you conclude from it"
    )
    add.add_argument("--capture", metavar="FILE", help="use the matching JSON record saved at capture time")
    add.add_argument("--role", choices=("prototype", "before", "after", "verification", "unspecified"),
                     help="what this shows (verification means command or check output)")
    add.add_argument("--scenario", help="name the same scenario on both sides of a comparison")
    add.add_argument("--source", choices=("browser", "machine", "external", "unknown"),
                     help="where the file came from (browser means the evidence browser)")
    add.add_argument("--machine", help="name of the connected machine, required for source machine")
    add.add_argument("--external", help="describe the run, required for source external")
    add.add_argument("--state", choices=("clean", "changed", "unknown"), help="working copy at capture")
    add.add_argument("--commit", dest="commit_id", metavar="SHA", help="full commit ID, required for clean only")
    add.add_argument("--base", dest="base_commit", metavar="SHA", help="optional full base ID for changed only")
    add.add_argument("--captured-at", metavar="TIME", help="capture time in ISO 8601 with a time zone")
    add.add_argument("--preview", dest="preview_id", type=int, metavar="ID", help="available prototype ID")
    add.add_argument("--before", dest="before_id", type=int, metavar="ID", help="baseline evidence ID for an after")
    add.set_defaults(run=_evidence_add)
    listing = evidence_commands.add_parser("list", help="read this ticket's evidence IDs, capture facts and links")
    listing.add_argument("--review", action="store_true",
                         help="check versions and reuse after a push, plus available designs and adjustments")
    listing.set_defaults(run=_evidence_list)
    reuse = evidence_commands.add_parser(
        "reuse", help="explain why a clean result still applies to this exact target after a push")
    reuse.add_argument("id", type=int, metavar="ID", help="an after or verification file in this ticket round")
    reuse.add_argument("--target", required=True, metavar="SHA", help="full current change commit ID")
    reuse.add_argument("--reason", required=True, help="why the earlier capture still applies, kept private")
    reuse.set_defaults(run=_evidence_reuse)
    design = evidence_commands.add_parser("design", help="pair an After picture with a private prototype snapshot")
    design.add_argument("id", type=int, metavar="FILE", help="After evidence ID in this round")
    design.add_argument("--preview", type=int, required=True, metavar="PREVIEW", help="ID from evidence list --review")
    design.set_defaults(run=_evidence_design)

    report = commands.add_parser(
        "report", help="tell the owner about progress or completion and optionally declare private evidence scope"
    )
    report.add_argument("words", help="words for the owner in quotes, safe to publish without private review details")
    report.add_argument(
        "--done",
        action="store_true",
        help="the work is finished: its change is open, or it is a follow-up that needs none",
    )
    report.add_argument("--scope", choices=("existing-visual", "new-visual", "non-visual", "not-applicable", "unknown"),
                        help="private evidence scope for the current revision (default: unknown)")
    report.add_argument("--explanation", help="private reason for this scope, required for not-applicable")
    report.set_defaults(run=_report)

    change = commands.add_parser("change", help="open the change for your branch")
    change_commands = change.add_subparsers(dest="change_command", required=True, metavar="open")
    open_ = change_commands.add_parser(
        "open", help="open the change for your branch, or update it if it is already open"
    )
    open_.add_argument("--title", required=True, metavar="WORDS", help="what changed, in a few words")
    body = open_.add_mutually_exclusive_group(required=True)
    body.add_argument(
        "--body-file", metavar="FILE", help="a file holding the change's description, with its Evidence section"
    )
    body.add_argument("--body", metavar="WORDS", help="the description itself, for a short one")
    open_.set_defaults(run=_change_open)

    wait_help = "seconds to wait for the job before leaving it to carry on"
    run = commands.add_parser(
        "run",
        help="run a command on a connected machine, in this ticket's own folder there",
        description="Copy your working copy to a connected machine, run a command there, and bring back files. "
        "Unix scripts stop on unhandled failures, including failed pipelines. Windows runs PowerShell. "
        "The script finds the ticket's key and the project's name in FACTORY_TICKET and FACTORY_PROJECT. "
        f"Exit codes: 0 the command exited 0; {JOB_FAILED} it failed or was cancelled; {NOT_OVER} it is not over "
        "yet (wait for it with `factory job wait <key>`); 1 refused.",
    )
    run.add_argument("--on", metavar="MACHINE", help="the machine's name (`factory machines` lists them)")
    run.add_argument("--needs", metavar="OFFERS", help="or: any machine that offers all of these, such as macos,xcode")
    run.add_argument(
        "--get", action="append", metavar="PATH", help="a file or folder to bring back afterwards (repeat for each)"
    )
    run.add_argument(
        "--diagnostics",
        metavar="SCRIPT",
        help="collect files after the command exits, even if it failed. Its separate exit code leaves the "
        "command's result unchanged. Use --get to bring files back.",
    )
    run.add_argument(
        "--desktop",
        action="store_true",
        help="run it inside the desktop session of the machine's signed-in user, for a step that needs a screen; "
        "the script may then call `desktop_screenshot <path>` to save a picture of the desktop",
    )
    run.add_argument("--wait", type=float, default=WAIT, metavar="SECONDS", help=f"{wait_help} (default {WAIT})")
    run.add_argument("command", nargs="+", help="after `--`: the script, as one quoted line or as separate words")
    run.set_defaults(run=_run)

    job = commands.add_parser("job", help="a job started with `factory run`: wait for it, look at it, cancel it")
    job_commands = job.add_subparsers(dest="job_command", required=True, metavar="wait|show|get|cancel")
    wait = job_commands.add_parser("wait", help="carry on waiting for a job, printing its output as it arrives")
    wait.add_argument("key", help="the job's key, such as J-12")
    wait.add_argument("--wait", type=float, default=WAIT, metavar="SECONDS", help=f"{wait_help} (default {WAIT})")
    wait.set_defaults(run=_job_wait)
    look = job_commands.add_parser("show", help="where a job stands, what holds its machine, and the end of its log")
    look.add_argument("key", help="the job's key")
    look.set_defaults(run=_job_show)
    get = job_commands.add_parser("get", help="bring files back from this ticket's folder on the job's machine")
    get.add_argument("key", help="the job's key")
    get.add_argument("path", nargs="*", help="files or folders, by their path inside the ticket's folder")
    get.set_defaults(run=_job_get)
    stop = job_commands.add_parser("cancel", help="cancel a job that is waiting or running")
    stop.add_argument("key", help="the job's key")
    stop.set_defaults(run=_job_cancel)

    listing = commands.add_parser("machines", help="the connected machines open to this project, and what each offers")
    listing.set_defaults(run=_machines)

    desk = commands.add_parser("desktop", help="the desktop of a connected machine: take a picture of it")
    desk_commands = desk.add_subparsers(dest="desktop_command", required=True, metavar="screenshot")
    shot = desk_commands.add_parser(
        "screenshot", help="save a picture of a connected machine's desktop, as it is now, into your working copy"
    )
    shot.add_argument("--on", metavar="MACHINE", help="the machine's name (`factory machines` lists them)")
    shot.add_argument("--needs", metavar="OFFERS", help="or: any machine that offers all of these")
    shot.add_argument("--to", metavar="FILE", help="where to save it (default: desktop-<machine>.png, where you are)")
    shot.set_defaults(run=_desktop_screenshot)

    size_help = "phone, tablet or desktop, or a width and height such as 1280x720 (default desktop)"
    picture = commands.add_parser(
        "screenshot",
        help="save a picture of a web page you are serving, into your working copy",
        description="Open one address in the session's evidence browser and save a picture of it as a PNG. The "
        "browser shares your session's network, so `localhost` is the server you started. The sizes: phone is "
        "390x844, tablet 820x1180, desktop 1440x900.",
    )
    picture.add_argument("address", help="the page, such as http://localhost:3000/settings")
    picture.add_argument("--size", default="desktop", metavar="SIZE", help=size_help)
    picture.add_argument("--full-page", action="store_true", help="the whole page, not only what fits the size")
    picture.add_argument(
        "--wait-until",
        default="load",
        choices=("load", "domcontentloaded", "networkidle", "commit"),
        help="when the page counts as open (default load)",
    )
    picture.add_argument("--wait-for", metavar="SELECTOR", help="then wait until something matching this is shown")
    picture.add_argument("--to", metavar="FILE", help="where to save it (default: screenshot.png, where you are)")
    picture.set_defaults(run=_screenshot)

    flow = commands.add_parser(
        "record",
        help="save a recording of a short flow through the web pages you are serving, into your working copy",
        description="Run a few steps in the session's evidence browser and save a recording of them as a WebM. "
        "The steps, in order: `open <address>`, `click <selector>`, `type <selector> <text>`, `press <key>`, "
        "`hover <selector>`, `wait <seconds>`, `wait-for <selector>`. The first is `open`. Put quotes round a "
        "selector or a text that holds a space. At most 40 steps and 80 seconds; a step has 10 seconds, an "
        "`open` 30. When a step fails the command exits 1 and says which, and what was recorded up to there is "
        "still saved.",
    )
    flow.add_argument("--step", action="append", metavar="STEP", help="one step, in quotes (repeat for each, in order)")
    flow.add_argument("--steps-file", metavar="FILE", help="or: a file with one step on each line")
    flow.add_argument("--size", default="desktop", metavar="SIZE", help=size_help)
    flow.add_argument("--to", metavar="FILE", help="where to save it (default: recording.webm, where you are)")
    flow.set_defaults(run=_record)
    for capture in (picture, flow, shot):
        capture.add_argument(
            "--capture", metavar="FILE",
            help="save the source, time and file digest in a new JSON file for factory evidence add --capture",
        )

        version = capture.add_mutually_exclusive_group()
        version.add_argument("--clean", metavar="SHA", help="record a clean commit in --capture (full ID)")
        version.add_argument("--changed", nargs="?", const="", metavar="BASE",
                              help="record a changed copy in --capture, optionally with its full base ID")

    own = commands.add_parser(
        "browser",
        help="print the address of a browser your own test script can connect to, started if it is not there",
        description="Start a browser beside this session, if none is there, and print the one address it takes "
        "connections on, over the DevTools protocol that Chromium speaks (CDP). Your script needs a library that "
        "can connect to a running browser that way, and no browser of its own.",
    )
    own.set_defaults(run=_browser)

    return parser


def main(argv: list[str] | None = None) -> None:
    args = parser().parse_args(argv)
    if hasattr(args, "clean") and (args.clean is not None or args.changed is not None):
        if not args.capture:
            sys.exit("factory: give --capture FILE to save the version with the capture.")
        commit = args.clean if args.clean is not None else args.changed
        if commit or args.clean is not None:
            if not re.fullmatch(r"[0-9a-fA-F]{40}(?:[0-9a-fA-F]{24})?", commit) or not commit.strip("0"):
                sys.exit("factory: give a full Git commit ID (40 or 64 hexadecimal digits).")
    args.run(args)


if __name__ == "__main__":
    main()
