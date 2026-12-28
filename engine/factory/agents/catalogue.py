"""Model suggestions from checked accounts. Treat the agent's local cache as untrusted input."""

from __future__ import annotations

import json
import os
import re
import stat
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path

# A CLI cache can contain prompts, account metadata and tool definitions. Keep only picker fields.
MAX_BYTES = 4 * 1024 * 1024
MAX_MODELS = 100
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}")
EFFORT = re.compile(r"[a-z][a-z0-9_-]{0,19}")


def _model(name, label, levels, default) -> dict | None:
    if not isinstance(name, str) or not ID.fullmatch(name):
        return None
    if not isinstance(label, str) or not label.strip() or len(label) > 100 or not label.isprintable():
        label = name
    if not any(c.isdigit() for c in label) and any(c.isdigit() for c in name):
        label = name
    model = {"id": name, "label": label}
    if levels is not None:
        model["levels"] = list(dict.fromkeys(v for v in levels if isinstance(v, str) and EFFORT.fullmatch(v)))
        if default in model["levels"]:
            model["default_level"] = default
    return model


def codex(data: dict) -> list[dict]:
    models = []
    for entry in data.get("models", [])[:MAX_MODELS]:
        if not isinstance(entry, dict) or entry.get("visibility") != "list":
            continue
        options = entry.get("supported_reasoning_levels")
        levels = [v.get("effort") for v in options if isinstance(v, dict)] if isinstance(options, list) else None
        model = _model(entry.get("slug"), entry.get("display_name"), levels, entry.get("default_reasoning_level"))
        if model:
            models.append(model)
    return models


def claude(data: dict) -> list[dict]:
    catalog = data.get("catalog", {})
    if catalog.get("surface") != "cc":
        return []
    models = []
    for entry in catalog["config"]["models"][:MAX_MODELS]:
        if not isinstance(entry, dict) or not str(entry.get("id")).startswith("claude-"):
            continue
        thinking = entry.get("thinking") or {}
        options = [v for v in thinking.get("effort_options", []) if isinstance(v, dict)]
        levels = [v.get("id") for v in options] if "thinking" in entry else None
        default = next((v.get("id") for v in options if v.get("admin_default") is True), None)
        model = _model(entry.get("id"), entry.get("name"), levels, default)
        if model:
            models.append(model)
    return models


class Catalogue:
    """One per adapter instance. Only reparse files that changed and forget removed accounts."""

    def __init__(self, parse: Callable[[dict], list[dict]], folders: tuple[str, ...] = ()) -> None:
        self.parse = parse
        self.folders = folders
        self._cache: dict[int, tuple[tuple, list[dict]]] = {}
        self.models: list[dict] = []

    def _read(self, root: Path, account: int) -> tuple[tuple, list[dict]]:
        # Open relative to directory descriptors so a session cannot redirect a read outside
        # its account folder, even by replacing a directory between a check and the open.
        with ExitStack() as stack:
            directory = None
            for part in (root, str(account), *self.folders):
                directory = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
                stack.callback(os.close, directory)
            if self.parse is claude:
                files = [f for f in os.listdir(directory) if f.endswith("-cc.json")]
                if not files:
                    return (), []
                filename = max(files, key=lambda f: os.stat(f, dir_fd=directory, follow_symlinks=False).st_mtime_ns)
            else:
                filename = "models_cache.json"
            fd = os.open(filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            stack.callback(os.close, fd)
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
                return (), []
            key = (info.st_ino, info.st_mtime_ns, info.st_size)
            previous = self._cache.get(account)
            if previous and previous[0] == key:
                return previous
            raw = os.read(fd, MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                return (), []
            return key, self.parse(json.loads(raw))

    def refresh(self, root: Path, accounts: list[int], bundled: list[dict]) -> None:
        restrictions = {m["id"]: m["levels"] for m in bundled if "levels" in m}
        by_id = {}
        cache = {}
        for account in accounts:
            try:
                cache[account] = self._read(root, account)
            except (OSError, ValueError, TypeError, AttributeError, KeyError, RecursionError):
                continue  # unavailable, being rewritten or an unknown CLI schema
            for model in cache[account][1]:
                # An omitted list of levels says nothing. An explicit empty list means
                # this model accepts no reasoning choice, even if the bundled list differs.
                if model["id"] in restrictions and "levels" not in model:
                    model["levels"] = restrictions[model["id"]]
                # Merge picker choices without mutating the account-specific routing data.
                previous = by_id.get(model["id"])
                if previous is None:
                    by_id[model["id"]] = dict(model)
                    continue
                if "levels" in model:
                    previous["levels"] = list(dict.fromkeys([*previous.get("levels", []), *model["levels"]]))
                if previous.get("default_level") != model.get("default_level"):
                    previous.pop("default_level", None)
        self._cache = cache
        self.models = list(by_id.values())

    def known(self, account: int) -> bool:
        """An absent or empty catalogue gives no evidence against a saved model."""
        return bool(self._cache.get(account, ((), []))[1])

    def includes(self, account: int, model: str | None, level: str | None) -> bool:
        return any(
            m["id"] == model and (not level or "levels" not in m or level in m["levels"])
            for m in self._cache.get(account, ((), []))[1]
        )
