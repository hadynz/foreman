"""Read a subscription's usage through an idle CLI. Never start a model turn."""

import asyncio
import json
from contextlib import suppress
from datetime import UTC, datetime

from factory.procs import Place

# Display order and labels for the standard subscription. Adapters can declare a different set.
WINDOWS = {"five_hour": "Current session", "seven_day": "Weekly limits"}
STOP_TIMEOUT = 2
MAX_BYTES = 512 * 1024  # initialization can include a model catalogue and command descriptions


def window(name: str, used: object, reset: object, *, fraction: bool = False) -> dict | None:
    """Normalize a reading. The Engine accepts only the adapter’s declared windows."""
    if not name or type(used) not in (int, float) or not 0 <= used <= (1 if fraction else 100):
        return None
    try:
        if isinstance(reset, str):
            when = datetime.fromisoformat(reset)
            if when.tzinfo is None:
                return None
            when = when.astimezone(UTC)
        elif type(reset) is int:
            when = datetime.fromtimestamp(reset, UTC)
        else:
            return None
    except (ValueError, OverflowError, OSError):
        return None
    remaining = 100 - (100 * used if fraction else used)
    return {"window": name, "remaining": round(remaining, 10), "resets_at": when.strftime("%Y-%m-%dT%H:%M:%SZ")}


async def query(place: Place, argv: list[str], env: dict[str, str], requests: list[dict]) -> dict | None:
    """Wait for each reply before sending the next request. Ignore unrelated notifications.

    Closing stdin before the last reply can stop Codex before it answers. The Engine bounds
    the entire account probe, including startup, and cancellation must also stop a container.
    """
    command, env, cwd = place.command(argv, place.env() | env, place.scratch)
    try:
        proc = await asyncio.create_subprocess_exec(
            *command,
            cwd=cwd,
            env=env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            limit=MAX_BYTES,
        )
    except OSError:
        return None
    try:
        size = 0
        result = None
        for request in requests:
            proc.stdin.write((json.dumps(request) + "\n").encode())
            await proc.stdin.drain()
            if "request_id" not in request and "id" not in request:
                continue  # Codex's initialized notification has no reply
            while line := await proc.stdout.readline():
                size += len(line)
                if size > MAX_BYTES:
                    return None
                item = json.loads(line)
                if not isinstance(item, dict):
                    return None
                if "request_id" in request:  # Claude Code control protocol
                    reply = item.get("response")
                    if item.get("type") != "control_response" or not isinstance(reply, dict):
                        continue
                    if reply.get("request_id") != request["request_id"]:
                        continue
                    result = reply.get("response") if reply.get("subtype") == "success" else None
                else:  # Codex app-server JSON-RPC
                    if item.get("id") != request["id"]:
                        continue
                    result = item.get("result") if "error" not in item else None
                if not isinstance(result, dict):
                    return None
                break
            else:
                return None
        proc.stdin.close()
        while chunk := await proc.stdout.read(65536):
            size += len(chunk)
            if size > MAX_BYTES:
                return None
        return result if await proc.wait() == 0 else None
    except (OSError, ValueError, RecursionError):
        return None
    finally:
        if proc.returncode is None:
            with suppress(ProcessLookupError, PermissionError):
                proc.kill()
            with suppress(TimeoutError):
                async with asyncio.timeout(STOP_TIMEOUT):
                    await asyncio.gather(place.stop(), proc.wait(), return_exceptions=True)
