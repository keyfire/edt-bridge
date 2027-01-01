"""OS-level file locking, process-tree termination, and TCP listener parsers."""

from __future__ import annotations

import contextlib
import os
import re
import signal
import subprocess
import time
from pathlib import Path

_SS_USER = re.compile(r'"([^"]+)",pid=(\d+)')
_SS_PID = re.compile(r"\bpid=(\d+)")


def lock_first_byte(handle) -> bool:
    """Lock the first byte of an open file without waiting; False when another process holds it.

    The operating system drops the lock with the process that holds it, however that ends.
    """
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.lockf(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB, 1, 0)
    except OSError:
        return False
    return True


def unlock_first_byte(handle) -> None:
    """Release the first-byte OS lock acquired by ``lock_first_byte``."""
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.lockf(handle.fileno(), fcntl.LOCK_UN, 1, 0)
    except OSError:
        pass


def lock_held(path: Path) -> bool:
    """Whether another process holds the first-byte lock on ``path`` (creates file if missing)."""
    try:
        with open(path, "a+b", buffering=0) as handle:
            if not lock_first_byte(handle):
                return True
            unlock_first_byte(handle)
    except OSError:
        pass
    return False


def existing_lock_held(path: Path) -> bool:
    """Probe an existing OS lock file (like Eclipse's ``.metadata/.lock``) without creating it."""
    try:
        with path.open("r+b", buffering=0) as handle:
            if not lock_first_byte(handle):
                return True
            unlock_first_byte(handle)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return False


def kill_process_tree(pid: int) -> None:
    """Terminate a process and all descendants spawned under its group/session."""
    if pid <= 0:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True, timeout=30, check=False, stdin=subprocess.DEVNULL,
            )
        except (OSError, subprocess.SubprocessError):
            pass
        return
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(pid, sig)
        except ProcessLookupError:
            return
        except OSError:
            with contextlib.suppress(OSError):
                os.kill(pid, sig)
            return
        if sig == signal.SIGTERM:
            time.sleep(0.5)


def parse_windows_netstat(text: str, port: int) -> int | None:
    """PID of the TCP listener on ``port`` from ``netstat -ano -p TCP`` output, preferring loopback."""
    suffix = f":{port}"
    fallback: int | None = None
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 5 or parts[0].upper() != "TCP":
            continue
        local, foreign, state, pid_text = parts[1], parts[2], parts[3], parts[-1]
        if not local.endswith(suffix) or not pid_text.isdigit():
            continue
        if state.upper() != "LISTENING" and foreign not in ("0.0.0.0:0", "[::]:0"):
            continue
        pid = int(pid_text)
        if pid <= 0:
            continue
        if local.startswith(("127.0.0.1:", "[::1]:")):
            return pid
        if fallback is None:
            fallback = pid
    return fallback


def parse_posix_ss(text: str, port: int) -> tuple[int, str | None] | None:
    """(pid, name) of the TCP listener on ``port`` from ``ss -tlnp`` output."""
    suffix = f":{port}"
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 5 or not any(part.endswith(suffix) for part in parts[:5]):
            continue
        match = _SS_USER.search(line)
        if match:
            return int(match.group(2)), match.group(1)
        pid_match = _SS_PID.search(line)
        if pid_match:
            return int(pid_match.group(1)), None
    return None


def parse_posix_lsof(text: str) -> tuple[int, str | None] | None:
    """(pid, name) from ``lsof -nP -iTCP:<port> -sTCP:LISTEN -F pc`` output."""
    pid: int | None = None
    name: str | None = None
    for line in text.splitlines():
        if line.startswith("p") and line[1:].isdigit():
            if pid is not None:
                return pid, name
            pid = int(line[1:])
        elif line.startswith("c") and pid is not None and name is None:
            name = line[1:].strip() or None
    return (pid, name) if pid is not None else None
