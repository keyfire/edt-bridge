"""Parse, validate and load .cfe configuration extensions into a copy of a test infobase via ibcmd."""

from __future__ import annotations

import re
import stat
import subprocess
from pathlib import Path

#: Key/value line in `ibcmd extension list` output.
_LISTED_FIELD = re.compile(r"^\s*([a-z][a-z0-9-]*)\s*:\s*(.*?)\s*$")


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return value[1:-1]
    return value


def _parse_extension_list(text: str) -> list[dict[str, str]]:
    """Parse `ibcmd extension list` stanzas into dicts keyed by lower-case field name."""
    entries: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for line in (text or "").splitlines():
        match = _LISTED_FIELD.match(line)
        if not match:
            continue
        key, value = match.group(1), _unquote(match.group(2))
        if key == "name":
            current = {"name": value}
            entries.append(current)
        elif current is not None:
            current[key] = value
    return entries


def _is_unrestricted(state: dict[str, str] | None) -> bool:
    """True only when a listing explicitly confirms safe-mode=no, unsafe-action-protection=no and no profile."""
    if not state:
        return False
    return (
        state.get("safe-mode", "").casefold() == "no"
        and state.get("unsafe-action-protection", "").casefold() == "no"
        and not state.get("security-profile-name", "").strip()
    )


def _is_regular_file(path: Path) -> bool:
    try:
        return stat.S_ISREG(path.stat().st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return False


def extension_schema(description: str, *, required_non_empty: bool = False, example: str = "MyExtension") -> dict:
    """JSON Schema for the `extensions` MCP tool parameter."""
    schema = {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Absolute path of the built .cfe"},
                "name": {
                    "type": "string",
                    "description": f"Name of the extension in its project, e.g. {example}",
                },
            },
            "required": ["path", "name"],
            "additionalProperties": False,
        },
        "description": description,
    }
    if required_non_empty:
        schema["minItems"] = 1
    return schema


def parse_extension_specs(specs, *, error_cls, forbidden=(), is_regular_file=_is_regular_file):
    """Parse `--extension NAME=PATH` specs into `[(name, Path)]` in load order."""
    extensions, seen = [], set()
    for spec in specs or ():
        name, separator, path = spec.partition("=")
        if not separator or not name.isidentifier() or not path.strip():
            raise error_cls(
                "invalid_input",
                "Use NAME=PATH for an extension, with the name the extension has in "
                f"its project: {spec!r}.",
            )
        for bad_name, bad_message in forbidden:
            if name.casefold() == bad_name.casefold():
                raise error_cls("invalid_input", bad_message)
        if name.casefold() in seen:
            raise error_cls("invalid_input", f"The extension {name} is named twice.")
        seen.add(name.casefold())
        file = Path(path).resolve()
        if file.suffix.lower() != ".cfe" or not is_regular_file(file):
            raise error_cls("invalid_input", f"Select an existing .cfe file for the extension {name}: {path}.")
        extensions.append((name, file))
    return extensions


def parse_extension_arguments(extensions, *, required: bool = False, forbidden=(), is_regular_file=_is_regular_file):
    """Validate MCP `extensions` argument `[{path, name}]` and return `['NAME=PATH', ...]` specs."""
    if extensions is None:
        if required:
            raise ValueError("extensions must list at least one {path, name} of a built .cfe")
        return []
    if not isinstance(extensions, list) or (required and not extensions):
        if required:
            raise ValueError("extensions must list at least one {path, name} of a built .cfe")
        raise ValueError("extensions must be a list of {path, name} objects")
    specs, seen = [], set()
    for extension in extensions:
        if (not isinstance(extension, dict) or set(extension) != {"path", "name"}
                or not all(isinstance(extension.get(key), str) for key in ("path", "name"))):
            raise ValueError("each extension must be an object with string keys path and name")
        name, raw_path = extension["name"], extension["path"]
        if not name or not name.isidentifier():
            raise ValueError(f"extension name must be a valid 1C identifier: {name!r}")
        if not raw_path.strip():
            raise ValueError(f"path must name an existing .cfe file for extension {name}")
        for bad_name, bad_message in forbidden:
            if name.casefold() == bad_name.casefold():
                raise ValueError(bad_message)
        if name.casefold() in seen:
            raise ValueError(f"the extension {name} is named twice")
        seen.add(name.casefold())
        path = Path(raw_path)
        resolved = path.resolve()
        if resolved.suffix.lower() != ".cfe" or not is_regular_file(resolved):
            raise ValueError(f"path must name an existing .cfe file: {raw_path}")
        specs.append(f"{name}={path}")
    return specs


class Infobase:
    """ibcmd on a copy of the test infobase: every call has its own log, a refusal carries it."""

    def __init__(self, stack, ibcmd, env, root, copy, user, deadline, *,
                 spawn, log_reader, failure_status, remaining, error_cls, timeout_message):
        self.stack, self.ibcmd, self.env, self.root = stack, ibcmd, env, root
        self.copy, self.user, self.deadline = copy, user, deadline
        self._spawn = spawn
        self._log_reader = log_reader
        self._failure_status = failure_status
        self._remaining = remaining
        self._error_cls = error_cls
        self._timeout_message = timeout_message
        self.step = 0
        self._last_listing: dict[str, dict[str, str]] = {}

    def run(self, mode, command, *options, message, status="extension_load_failed"):
        self.step += 1
        log = self.root / f"ibcmd-{self.step}-{mode}-{command}.log"
        argv = [str(self.ibcmd), mode, "--data=" + str(self.root / "ibcmd-data"), "--db-path=" + str(self.copy),
                *(["--user=" + self.user] if self.user else []), command, *options]
        process = self._spawn(self.stack, argv, self.env, log)
        try:
            code = process.wait(timeout=self._remaining(self.deadline))
        except subprocess.TimeoutExpired as error:
            raise self._error_cls("timeout", self._timeout_message) from error
        text = self._log_reader(log)
        if code != 0:
            detail = " ".join(text.split())[:1500] or "ibcmd wrote nothing about the cause."
            raise self._error_cls(self._failure_status("", text) or status,
                                  f"{message} (exit code {code}): {detail}")
        return text

    def extensions(self):
        text = self.run("extension", "list", status="setup_failed",
                        message="Could not list the extensions of the test infobase")
        entries = _parse_extension_list(text)
        self._last_listing = {entry["name"].casefold(): entry for entry in entries}
        return [entry["name"] for entry in entries]

    def listed_state(self, name: str) -> dict[str, str] | None:
        return self._last_listing.get(name.casefold())


def _raise_name_mismatch(error_cls, file: Path, name: str, after: list[str], before: list[str] | None,
                         extensions, by_lower: dict[str, str]) -> None:
    matched_lower = {ext_name.casefold() for ext_name, _ in extensions if ext_name.casefold() in by_lower}
    known_lower = ({other.casefold() for other in before} if before is not None else set()) | matched_lower
    held = [other for other in after if other.casefold() not in known_lower]
    raise error_cls(
        "extension_name_mismatch",
        f"{file.name} holds the extension {', '.join(held) or 'of another name'}, not {name}. "
        "Pass the name the extension has in its project.",
    )


def load_extensions(infobase: Infobase, extensions, *, error_cls, extra_unrestricted=(), present=None):
    """Load and apply each extension into the copy and disable safe mode / unsafe action protection.

    Returns the resolved extension names as registered in the infobase, in the order given.
    """
    before = list(present) if present is not None else None
    for name, file in extensions:
        infobase.run("config", "load", "--extension=" + name, str(file),
                     message=f"Could not load {file.name} as the extension {name}")
        infobase.run("config", "apply", "--extension=" + name, "--force",
                     message=f"Could not apply the extension {name} to the test infobase")

    listed_state = getattr(infobase, "listed_state", lambda _name: None)
    for name in extra_unrestricted:
        if _is_unrestricted(listed_state(name)):
            continue
        infobase.run("extension", "update", "--name=" + name, "--safe-mode=no", "--unsafe-action-protection=no",
                     message=f"Could not turn off the safe mode of the extension {name}", status="setup_failed")

    after: list[str] | None = None
    by_lower: dict[str, str] = {}
    loaded: list[str] = []

    def ensure_listed() -> None:
        nonlocal after, by_lower
        if after is None:
            after = infobase.extensions()
            by_lower = {other.casefold(): other for other in after}

    for name, file in extensions:
        # On 1C 8.5+, `ibcmd extension update --name=<name>` matches the post-apply extension name
        # case-sensitively, so a successful update both clears safe mode and confirms the canonical
        # name without paying an extra `extension list` startup. Fall back to a single cached
        # listing only when update fails (case difference, name mismatch or another platform error).
        if after is None:
            try:
                infobase.run(
                    "extension", "update", "--name=" + name,
                    "--safe-mode=no", "--unsafe-action-protection=no",
                    message=f"Could not turn off the safe mode of the extension {name}",
                    status="setup_failed",
                )
                loaded.append(name)
                continue
            except error_cls as update_error:
                if getattr(update_error, "status", None) != "setup_failed":
                    raise
                ensure_listed()
                found = by_lower.get(name.casefold())
                if found is None:
                    _raise_name_mismatch(error_cls, file, name, after, before, extensions, by_lower)
                if found == name:
                    raise
                if not _is_unrestricted(listed_state(found)):
                    infobase.run(
                        "extension", "update", "--name=" + found,
                        "--safe-mode=no", "--unsafe-action-protection=no",
                        message=f"Could not turn off the safe mode of the extension {found}",
                        status="setup_failed",
                    )
                loaded.append(found)
        else:
            found = by_lower.get(name.casefold())
            if found is None:
                _raise_name_mismatch(error_cls, file, name, after, before, extensions, by_lower)
            if not _is_unrestricted(listed_state(found)):
                infobase.run(
                    "extension", "update", "--name=" + found,
                    "--safe-mode=no", "--unsafe-action-protection=no",
                    message=f"Could not turn off the safe mode of the extension {found}",
                    status="setup_failed",
                )
            loaded.append(found)
    return loaded
