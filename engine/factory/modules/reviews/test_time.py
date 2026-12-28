"""Wall time of local test commands, measured between matching tool events within a turn."""

import json

from factory.agents.test_commands import runner
from factory.store import seconds


def measured(conn, session_id: int) -> tuple[int, list[str]]:
    events = conn.execute(
        "SELECT turn_id, at, data FROM session_events WHERE session_id = ? AND type = 'tool' ORDER BY id",
        (session_id,),
    )
    pending = {}
    intervals = []
    commands = []
    for row in events:
        event = json.loads(row["data"])
        key = row["turn_id"], event.get("tool_id")
        if not key[1]:
            continue
        if event.get("status") == "started":
            label = event.get("name", "")
            name = event.get("test_command")
            if not name and label.startswith(("Shell: ", "Bash: ")):
                name = runner(label.split(": ", 1)[1])  # older turns have only the short label
            if name:
                pending.setdefault(key, (row["at"], name))
        elif key in pending:
            start, name = pending.pop(key)
            intervals.append((start, row["at"]))
            commands.append(f"{name} {seconds(start, row['at'])}s")
    # Simultaneous commands have separate durations, but occupy the session only once.
    total, until = 0, ""
    for start, end in sorted(intervals):
        total += seconds(max(start, until), end)
        until = max(end, until)
    commands.extend(f"{name} (no end recorded)" for _, name in pending.values())
    return total, commands
