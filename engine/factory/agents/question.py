"""One bounded JSON reply from a classifier in the account's place, outside any session."""

import asyncio
import json
from contextlib import suppress

from factory.agents.base import TurnSpec


async def ask(turn: TurnSpec, command: list[str], question: str) -> tuple[bool, dict]:
    """Keep ticket text off the command line and diagnostics out of all returned events.

    Even a failed command may report usage. Cancellation must stop the program inside a
    container as well as the client that started it.
    """
    argv, env, cwd = turn.place.command(command, turn.env, turn.workdir)
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            cwd=cwd,
            env=env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except OSError:
        return False, {}
    try:
        proc.stdin.write(question.encode())
        proc.stdin.close()
        out = bytearray()
        while chunk := await proc.stdout.read(65536):
            out.extend(chunk)
            if len(out) > 65536:
                return False, {}
        code = await proc.wait()
    finally:
        if proc.returncode is None:
            with suppress(ProcessLookupError, PermissionError):
                proc.kill()
            await turn.place.stop()
            await proc.wait()
    try:
        result = json.loads(out)
    except (ValueError, RecursionError):
        return False, {}
    return (code == 0, result) if isinstance(result, dict) else (False, {})
